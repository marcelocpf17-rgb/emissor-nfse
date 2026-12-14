"""Conferência da DPS contra o XSD oficial antes de enviar (evita recusa E1235 no portal)."""
import re
from functools import lru_cache
from pathlib import Path

from lxml import etree

PASTA = Path(__file__).resolve().parent / "xsd"


@lru_cache
def _esquema(versao: str):
    arq = PASTA / versao / f"DPS_v{versao}.xsd"
    return etree.XMLSchema(etree.parse(str(arq))) if arq.exists() else None


def problemas(raiz, versao: str) -> list[str]:
    """Lista vazia = DPS no formato do XSD (ou não há XSD guardado para a versão)."""
    esq = _esquema(versao)
    if esq is None or esq.validate(raiz):
        return []
    msgs = []
    for e in esq.error_log:
        campo = re.search(r"Element '\{[^}]*\}([^']+)'", e.message)
        nome = campo.group(1) if campo else "?"
        if "pattern" in e.message or "not a valid value" in e.message or "length" in e.message:
            txt = f"O campo {nome} está em um formato que o portal não aceita."
        else:
            txt = f"Problema no campo {nome} (campo inesperado, fora de ordem ou faltando)."
        if txt not in msgs:
            msgs.append(txt)
    return ["A nota não foi enviada: o formato não segue o padrão nacional. " + " ".join(msgs[:3])
            + " Se o erro continuar, avise o suporte do Drux."]
