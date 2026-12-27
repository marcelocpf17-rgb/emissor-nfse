"""
Informações fiscais que ainda faltam na nota, mesmo as que o portal ainda não exige.

A ideia é o usuário completar os cadastros antes da virada de prazo. Cada pendência tem um nível:
- "opcional": alerta, e a pessoa confirma que quer emitir assim;
- "declarar": o prazo geral já passou, mas há uma exceção que o Drux não tem como verificar; só emite
  com a declaração de que é esse o caso;
- "obrigatoria": não emite.

Só entram campos que o portal aceita. Ficam de fora, de propósito:
- cIndOp com CST sem tributação (E0859), já tratado em motor/dps.py;
- alíquota do ISS: o portal proíbe informá-la em vários casos (E0617, E0625, E0631, E0635);
- campos novos do Simples (Release 4 da NT 009), que ainda não existem no leiaute.
"""
from __future__ import annotations

import datetime as dt

from . import models as m
from .motor.dps import ME_EPP, MEI, NAO_OPTANTE
from .motor.ibscbs import SIMPLES as TODOS_OBRIGADOS
from .motor.ibscbs import obrigatorio_desde

FUSO_BRASILIA = dt.timezone(dt.timedelta(hours=-3))
CONTADOR = "Peça os códigos ao seu contador."


def hoje() -> dt.date:
    return dt.datetime.now(FUSO_BRASILIA).date()


def _br(d: dt.date) -> str:
    return f"{d:%d/%m/%Y}"


def _item(campo, onde, titulo, texto, nivel="opcional", desde=None, confirmacao=None) -> dict:
    return {"campo": campo, "onde": onde, "titulo": titulo, "texto": texto, "nivel": nivel,
            "desde": desde.isoformat() if desde else None,
            "confirmacao": confirmacao or "Entendi o que falta e quero emitir a nota mesmo assim."}


def _ibscbs(e: m.Empresa, s: m.Servico, competencia: dt.date) -> dict | None:
    if s.ibscbs_cst and s.ibscbs_c_class_trib:
        return None      # NBS e cIndOp, quando cabem, são cobrados em motor/dps.py
    desde = obrigatorio_desde(e.op_simples, s.cod_trib_nac)
    falta = "CST, cClassTrib e indicador de operação" + ("" if s.cod_nbs else ", além do código NBS")
    base = f"Faltam no serviço os códigos do IBS/CBS ({falta}). "
    titulo = "IBS/CBS"
    if competencia < desde:
        extra = (" Se a empresa optou por pagar IBS/CBS fora do Simples, já pode ser obrigatório."
                 if e.op_simples == ME_EPP else "")
        return _item("ibscbs", "servico", titulo,
                     f"{base}Passa a ser obrigatório em {_br(desde)}.{extra} {CONTADOR}", desde=desde)
    if e.op_simples == MEI:
        return _item("ibscbs", "servico", titulo,
                     f"{base}É obrigatório no Simples desde {_br(desde)}; as normas não trazem data própria para o "
                     f"MEI. {CONTADOR}", desde=desde)
    if competencia < TODOS_OBRIGADOS:
        return _item("ibscbs", "servico", titulo,
                     f"{base}Já é obrigatório desde {_br(desde)}. A exceção é o serviço de plataforma digital, com "
                     f"prazo em {_br(TODOS_OBRIGADOS)}. {CONTADOR}", nivel="declarar", desde=desde,
                     confirmacao="Declaro que este serviço é prestado ou intermediado por plataforma digital.")
    return _item("ibscbs", "servico", titulo, f"{base}É obrigatório desde {_br(desde)}. {CONTADOR}",
                 nivel="obrigatoria", desde=desde)


def pendencias(e: m.Empresa, s: m.Servico, competencia: dt.date | None = None) -> list[dict]:
    competencia = competencia or hoje()
    if not s.cod_trib_nac:      # serviço de quando a empresa só tinha o financeiro: sem o código, nada mais se confere
        return [_item("cod_trib_nac", "servico", "Códigos fiscais",
                      f"Falta no serviço o código de tributação nacional, sem o qual a nota não sai. {CONTADOR}",
                      nivel="obrigatoria")]
    itens = [_ibscbs(e, s, competencia)]
    if e.op_simples == ME_EPP and e.p_tot_trib_sn is None:
        itens.append(_item("p_tot_trib_sn", "empresa", "Carga do Simples",
                           "Falta em Minha empresa o percentual aproximado de tributos do Simples, que informa ao "
                           "cliente quanto há de imposto no preço (Lei 12.741/2012)."))
    if e.op_simples == NAO_OPTANTE:
        if all(v is None for v in (s.p_trib_fed, s.p_trib_est, s.p_trib_mun)):
            itens.append(_item("p_trib", "servico", "Tributos aproximados",
                               "Faltam no serviço os percentuais aproximados de tributos federais, estaduais e "
                               "municipais (Lei 12.741/2012)."))
        # o PIS/COFINS dá lugar à CBS quando ela passa a ser cobrada
        if competencia < TODOS_OBRIGADOS and s.piscofins_cst in (None, "", "00"):
            itens.append(_item("piscofins", "servico", "PIS/COFINS",
                               "O serviço está sem situação tributária de PIS/COFINS (CST 00). Fora do Simples, "
                               "confirme com seu contador qual é a correta."))
    return [i for i in itens if i]
