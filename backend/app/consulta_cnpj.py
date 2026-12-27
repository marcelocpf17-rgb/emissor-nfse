"""Dados do cartão CNPJ (cadastro público da Receita Federal).

Três serviços gratuitos devolvem o mesmo cadastro. A BrasilAPI é a primeira; se ela falhar, a
consulta segue nas outras, e elas também completam o que faltar (a BrasilAPI não traz o e-mail).
Só há erro quando nenhuma responde. Cada falha vai para o registro do servidor com o motivo.

Para testar as três a partir do servidor: python -m app.consulta_cnpj 00000000000191
"""
from __future__ import annotations

import logging
import re
import sys
import time

import requests

log = logging.getLogger("drux.cnpj")
ESPERA = 6   # segundos por serviço
COMPLETAR = ("complemento", "email", "fone")


class CnpjNaoEncontrado(Exception):
    pass


class ConsultaIndisponivel(Exception):
    """Nenhum serviço respondeu. O texto traz o motivo de cada um."""


def _texto(v) -> str | None:
    return re.sub(r"\s+", " ", str(v or "")).strip() or None


def _maiusculo(v) -> str | None:
    return (_texto(v) or "").upper() or None


def _digitos(v) -> str | None:
    return re.sub(r"\D", "", str(v or "")) or None


def _regime(mei, simples) -> int | None:
    """2 MEI, 3 Simples (ME/EPP), 1 não optante; None quando o serviço não informa."""
    return 2 if mei else 3 if simples else 1 if simples is False else None


def _brasilapi(d: dict) -> dict:
    return {"razao_social": d.get("razao_social"), "nome_fantasia": d.get("nome_fantasia"), "cep": d.get("cep"),
            "logradouro": d.get("logradouro"), "numero": d.get("numero"), "complemento": d.get("complemento"),
            "bairro": d.get("bairro"), "cidade": d.get("municipio"), "uf": d.get("uf"),
            "cod_municipio": d.get("codigo_municipio_ibge"), "email": d.get("email"),
            "fone": d.get("ddd_telefone_1") or d.get("ddd_telefone_2"),
            "op_simples": _regime(d.get("opcao_pelo_mei"), d.get("opcao_pelo_simples"))}


def _cnpja(d: dict) -> dict:
    e = d.get("address") or {}
    return {"razao_social": (d.get("company") or {}).get("legalName"), "nome_fantasia": d.get("tradeName"),
            "cep": e.get("postalCode"), "logradouro": e.get("street"), "numero": e.get("number"),
            "complemento": e.get("details"), "bairro": e.get("district"), "cidade": e.get("city"),
            "uf": e.get("state"), "cod_municipio": e.get("municipality"),
            "email": next((x.get("address") for x in d.get("emails") or []), None),
            "fone": next((str(x.get("number") or "").removeprefix("+55") for x in d.get("phones") or []), None),
            "op_simples": None}   # sem chave, o CNPJá não informa o regime


def _cnpj_ws(d: dict) -> dict:
    e, s = d.get("estabelecimento") or {}, d.get("simples") or {}
    cidade = e.get("cidade") or {}
    sim = {"Sim": True, "Não": False}
    return {"razao_social": d.get("razao_social"), "nome_fantasia": e.get("nome_fantasia"), "cep": e.get("cep"),
            "logradouro": e.get("logradouro"), "numero": e.get("numero"), "complemento": e.get("complemento"),
            "bairro": e.get("bairro"), "cidade": cidade.get("nome"), "uf": (e.get("estado") or {}).get("sigla"),
            "cod_municipio": cidade.get("ibge_id"), "email": e.get("email"),
            "fone": f"{e.get('ddd1') or ''}{e['telefone1']}" if e.get("telefone1") else None,
            "op_simples": _regime(sim.get(s.get("mei")), sim.get(s.get("simples")))}


# nome, endereço e leitura da resposta, na ordem de uso
FONTES = (("BrasilAPI", "https://brasilapi.com.br/api/cnpj/v1/{}", _brasilapi),
          ("CNPJá", "https://api.cnpja.com/v2/establishments/{}", _cnpja),
          ("CNPJ.ws", "https://publica.cnpj.ws/cnpj/{}", _cnpj_ws))


def _consultar_fonte(url: str, ler, cnpj: str) -> tuple[dict | None, str]:
    """Os dados já limpos, ou None e o motivo da falha (código HTTP ou tipo do erro)."""
    try:
        r = requests.get(url.format(cnpj), timeout=ESPERA)
        if r.status_code != 200:
            return None, str(r.status_code)
        d = ler(r.json())
    except requests.Timeout:
        return None, "demorou"
    except requests.RequestException:
        return None, "sem conexão"
    except (ValueError, AttributeError, TypeError):
        return None, "resposta inválida"
    if not d["razao_social"]:
        return None, "resposta inválida"
    limpos = {k: _maiusculo(v) for k, v in d.items() if k != "op_simples"}
    return {**limpos, "cep": _digitos(d["cep"]), "fone": _digitos(d["fone"]),
            "email": (_texto(d["email"]) or "").lower() or None,
            "cod_municipio": _digitos(d["cod_municipio"]) or "", "op_simples": d["op_simples"]}, "200"


def consultar(cnpj: str) -> dict:
    dados, falhas = None, []
    for nome, url, ler in FONTES:
        if dados and all(dados[c] for c in COMPLETAR):
            break
        achado, motivo = _consultar_fonte(url, ler, cnpj)
        if not achado:
            log.warning("Consulta de CNPJ: %s falhou (%s)", nome, motivo)
            falhas.append((nome, motivo))
            if motivo == "400":   # número inválido: as outras diriam o mesmo
                break
        elif dados:   # o que já veio nunca é trocado
            dados = {k: v if v not in (None, "") else achado[k] for k, v in dados.items()}
        else:
            dados = achado
    if dados:
        return {"cnpj": cnpj, **dados}
    # o CNPJá também responde 404 para empresa que só não está no cache dele: sozinho, não prova nada
    if any(motivo == "400" or (motivo == "404" and nome != "CNPJá") for nome, motivo in falhas):
        raise CnpjNaoEncontrado
    raise ConsultaIndisponivel("; ".join(f"{n}: {m}" for n, m in falhas))


if __name__ == "__main__":
    for numero in sys.argv[1:]:
        for nome, url, ler in FONTES:
            inicio = time.monotonic()
            _, motivo = _consultar_fonte(url, ler, numero)
            print(f"{numero} {nome}: {motivo} em {time.monotonic() - inicio:.1f}s")
