"""
Alíquota do ISS e situação do convênio da cidade, para o usuário não precisar saber esses números.

Fontes, nesta ordem:
1. API de Parâmetros Municipais do Portal Nacional (ADN), com o certificado da empresa;
2. tabela oficial de alíquotas publicada pelo Portal Nacional e guardada no Drux (não traz todas as cidades).

Nada aqui trava a emissão: sem resposta, o usuário é avisado e pode digitar a alíquota.
"""
from __future__ import annotations

import datetime as dt
import gzip
import json
import time
from dataclasses import dataclass
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Optional

import requests
from sqlalchemy.orm import Session

from . import emissao as E
from . import models as m
from .motor import dps as D

ARQUIVO = Path(__file__).parent / "motor" / "aliquotas_iss.json.gz"
VALIDADE_S = 12 * 3600          # resposta do portal vale por meio dia
VALIDADE_FALHA_S = 5 * 60       # portal sem resposta: não insiste a cada clique
_memoria: dict[tuple, tuple[float, object]] = {}


@dataclass
class ParametroIss:
    cod_municipio: Optional[str]
    aliquota: Optional[Decimal] = None
    fonte: Optional[str] = None             # portal | tabela
    publicado: Optional[str] = None         # data da tabela
    convenio_ativo: Optional[bool] = None   # None: não foi possível saber
    incide: Optional[bool] = None


# ------------------------------------------------------------------ tabela oficial
@lru_cache(maxsize=1)
def _tabela() -> dict:
    return json.loads(gzip.decompress(ARQUIVO.read_bytes()))


def na_tabela(cod_municipio: str, cod_trib_nac: str, dia: dt.date) -> Optional[Decimal]:
    t = _tabela()
    cidade = t["cidades"].get(cod_municipio)
    if not cidade or cod_trib_nac not in t["codigos"]:
        return None
    vigencias, marcas = cidade
    n = ord(marcas[t["codigos"].index(cod_trib_nac)]) - ord("0")
    if not n:
        return None
    aliquota, inicio, fim = vigencias[n - 1]
    if dia.isoformat() < inicio or (fim and dia.isoformat() > fim):
        return None
    return Decimal(aliquota)


# ------------------------------------------------------------------ portal
def _do_portal(db: Session, e: m.Empresa, consultas: dict[str, tuple]) -> dict[str, object]:
    """consultas: {nome: (método, *argumentos)}. Devolve só as que o portal respondeu (None = não cadastrado)."""
    saida, faltam = {}, {}
    for nome, args in consultas.items():
        guardado = _memoria.get((e.ambiente, *args))
        if guardado and guardado[0] > time.monotonic():
            saida[nome] = guardado[1]
        else:
            faltam[nome] = args
    fora = ("fora", e.id, e.ambiente)
    if not faltam or _memoria.get(fora, (0,))[0] > time.monotonic():
        return saida
    try:
        with E.abrir_certificado(db, e) as cert:
            cliente = E.criar_parametros(e.ambiente, cert)
            for nome, (metodo, *args) in faltam.items():
                saida[nome] = getattr(cliente, metodo)(*args)
                if len(_memoria) > 5000:
                    _memoria.clear()
                _memoria[(e.ambiente, metodo, *args)] = (time.monotonic() + VALIDADE_S, saida[nome])
    except E.ErroEmissao:
        pass                    # sem certificado (ou vencido): fica com a tabela
    except (requests.RequestException, RuntimeError, ValueError):
        _memoria[fora] = (time.monotonic() + VALIDADE_FALHA_S, None)
    return saida


def consultar(db: Session, e: m.Empresa, cod_municipio: Optional[str], cod_trib_nac: str,
              dia: dt.date | None = None) -> ParametroIss:
    p = ParametroIss(cod_municipio)
    if not cod_municipio or len(cod_municipio) != 7:
        return p
    dia = dia or dt.date.today()
    r = _do_portal(db, e, {"convenio": ("convenio_ativo", cod_municipio),
                           "aliquota": ("aliquota", cod_municipio, cod_trib_nac, dia.isoformat())})
    p.convenio_ativo = r.get("convenio")
    if r.get("aliquota"):
        p.aliquota, p.incide = r["aliquota"]
        p.fonte = "portal"
    if p.aliquota is None and p.incide is not False:
        p.aliquota = na_tabela(cod_municipio, cod_trib_nac, dia)
        p.fonte, p.publicado = ("tabela", _tabela()["publicado"]) if p.aliquota is not None else (None, None)
    return p


# ------------------------------------------------------------------ uso na nota
def usa_aliquota_da_cidade(prest: D.Prestador, trib_issqn: int) -> bool:
    """Quem paga o ISS pela alíquota da cidade: fora do Simples, ou ME/EPP que apura o ISS por fora."""
    if trib_issqn != 1 or prest.reg_esp_trib:
        return False
    return D.iss_pela_cidade(prest)


def aplicar(db: Session, e: m.Empresa, dados: D.DadosDPS, da_nota: bool = False):
    """Completa a nota com a alíquota da cidade de incidência e a situação do convênio (da_nota: digitada nela)."""
    sv = dados.servico
    if not usa_aliquota_da_cidade(dados.prestador, sv.trib_issqn):
        return
    cidade = D.municipio_incidencia(dados.prestador.cod_municipio, sv, dados.tomador.cod_municipio)
    if cidade != dados.prestador.cod_municipio and not da_nota:
        sv.aliquota_iss = None      # a do cadastro é da cidade da empresa e não serve para outra
    p = consultar(db, e, cidade, sv.cod_trib_nac, dados.competencia)
    sv.convenio_iss_ativo = p.convenio_ativo
    # com convênio ativo quem calcula é o portal, pela alíquota dele: a do Drux tem de ser a mesma
    oficial = p.fonte == "portal" and p.convenio_ativo
    if p.aliquota is not None and (sv.aliquota_iss is None or oficial):
        sv.aliquota_iss = p.aliquota


def aprender(e: m.Empresa, dados: D.DadosDPS, codigos: set[str]):
    """A recusa do portal diz se a cidade está ativa: vale para o reenvio, mesmo que a consulta esteja fora do ar."""
    ativo = True if codigos & {"E0617", "E0635"} else False if codigos & {"E0619", "E0640"} else None
    if ativo is not None:
        cidade = D.municipio_incidencia(dados.prestador.cod_municipio, dados.servico, dados.tomador.cod_municipio)
        _memoria[(e.ambiente, "convenio_ativo", cidade)] = (time.monotonic() + VALIDADE_S, ativo)


def _data(iso: str) -> str:
    return "/".join(reversed(iso.split("-")))


def explicar(db: Session, e: m.Empresa, servico: D.Servico, cod_municipio_tomador: Optional[str],
             dia: dt.date | None = None) -> dict:
    """O que a tela mostra sobre a alíquota do ISS (e se ela pode ser preenchida sozinha)."""
    prest = E._prestador(e)
    retido = servico.tp_ret_issqn != D.NAO_RETIDO
    r = {"aplicavel": True, "cod_municipio": None, "aliquota": None, "fonte": None, "convenio_ativo": None,
         "automatica": False, "na_cidade_da_empresa": False, "editavel": retido, "atencao": False, "textos": []}
    if servico.trib_issqn != 1:
        return {**r, "aplicavel": False, "editavel": False,
                "textos": ["Serviço com imunidade, exportação ou não incidência: a nota não leva alíquota de ISS."]}
    if prest.op_simples == D.MEI:
        return {**r, "aplicavel": False, "textos": ["MEI paga o ISS em valor fixo no DAS: a nota não leva alíquota."]}
    cidade = D.municipio_incidencia(prest.cod_municipio, servico, cod_municipio_tomador)
    if not cidade:
        return {**r, "editavel": True, "atencao": True,
                "textos": ["Não foi possível definir sozinho em que cidade o ISS deste serviço é devido. "
                           "Confirme com seu contador e informe a alíquota se for preciso."]}
    p = consultar(db, e, cidade, servico.cod_trib_nac, dia)
    r.update(cod_municipio=cidade, na_cidade_da_empresa=cidade == prest.cod_municipio, aliquota=str(p.aliquota) if p.aliquota is not None else None, fonte=p.fonte,
             convenio_ativo=p.convenio_ativo)
    textos = r["textos"]
    if p.incide is False:
        r["atencao"] = True
        textos.append("A prefeitura cadastrou este serviço como não sujeito ao ISS. Nesse caso o portal exige a opção "
                      "\"Não incidência\" no cadastro do serviço (regra E0540). Confirme com seu contador.")
    elif p.aliquota is None:
        r["atencao"] = True
        textos.append("Não encontramos a alíquota desta cidade no Portal Nacional nem na tabela oficial.")
    elif p.fonte == "tabela":
        textos.append(f"Fonte: tabela oficial do Portal Nacional de {_data(p.publicado)}. A prefeitura pode ter mudado "
                      "a alíquota depois; confirme com seu contador.")
    else:
        textos.append("Fonte: Portal Nacional da NFS-e. É uma referência: confirme com seu contador.")

    if prest.reg_esp_trib:
        textos.append("Sua empresa tem regime especial de tributação: o portal não aceita a alíquota na nota.")
    elif not usa_aliquota_da_cidade(prest, servico.trib_issqn):     # ME/EPP com o ISS dentro do Simples
        if retido:
            r["atencao"] = True
            textos.append("Com ISS retido, empresa do Simples não usa a alíquota da cidade: vale a alíquota efetiva do "
                          "ISS no Simples no mês anterior ao do serviço (LC 123/2006, art. 21, § 4º). "
                          "Peça esse número ao seu contador e informe na nota.")
        else:
            textos.append("Sua empresa paga o ISS dentro do Simples: esta alíquota é só referência e não vai na nota.")
    else:
        r["automatica"] = p.aliquota is not None
        r["editavel"] = not (r["automatica"] and p.fonte == "portal" and p.convenio_ativo)
        if p.convenio_ativo:
            textos.append("O próprio portal aplica esta alíquota ao gerar a nota (o Drux não pode enviá-la: regra E0617/E0635).")
        elif p.convenio_ativo is False:
            textos.append("A cidade não está ativa no Portal Nacional: a alíquota é obrigatória na nota."
                          + (" O Drux envia a que aparece aqui, a não ser que você informe outra."
                             if r["automatica"] else " Informe a alíquota."))
        else:
            r["atencao"] = True
            textos.append("O portal não respondeu se a cidade está ativa. O Drux confere de novo ao emitir.")
    return r
