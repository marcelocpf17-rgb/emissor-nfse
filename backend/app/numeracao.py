"""
Descobre a série e o último número de DPS já usados pela empresa, nos portais.

1. ADN (distribuição por NSU): lê as NFS-e emitidas pelo CNPJ e pega o maior
   nDPS de cada série. É o único lugar que mostra notas emitidas por outros
   sistemas (Emissor Web, ERP antigo).
2. Sefin (GET /dps/{id}): confere, série por série, se há números acima do
   encontrado (o ADN pode ter alguns minutos de atraso) com uma busca rápida.

O resultado é só uma sugestão: o usuário confere e salva.
"""
from __future__ import annotations

import time

from lxml import etree

from .motor import dps as D

MAX_LOTES = 60          # ~3.000 documentos; o suficiente para descobrir a numeração
MAX_CONSULTAS = 40      # consultas GET /dps por série


def _parser():
    return etree.XMLParser(resolve_entities=False, no_network=True)


def _dados_dps(xml: bytes) -> dict | None:
    try:
        raiz = etree.fromstring(xml, _parser())
    except etree.XMLSyntaxError:
        return None
    inf = raiz.xpath(".//*[local-name()='infDPS']")
    if not inf:
        return None

    def t(caminho):
        r = inf[0].xpath("./" + "/".join(f"*[local-name()='{p}']" for p in caminho.split("/")))
        return r[0].text.strip() if r and r[0].text else None
    return {"cnpj": t("prest/CNPJ"), "serie": t("serie"), "numero": t("nDPS"), "tp_amb": t("tpAmb")}


def pelo_adn(adn, cnpj: str, pausa: float = 1.0) -> dict[str, dict]:
    """{serie: {"ultimo": n, "notas": qtd}} das notas emitidas pelo CNPJ."""
    series: dict[str, dict] = {}
    nsu = 0
    for i in range(MAX_LOTES):
        docs, fim = adn.lote(nsu, cnpj)
        if fim:
            break
        for d in docs:
            nsu = max(nsu, d["nsu"])
            if not d["xml"] or "EVENTO" in d["tipo"].upper():
                continue
            dados = _dados_dps(d["xml"])
            if not dados or (dados["cnpj"] or "").upper() != cnpj.upper() or not (dados["numero"] or "").isdigit():
                continue
            s = series.setdefault(str(int(dados["serie"])) if (dados["serie"] or "").isdigit() else dados["serie"],
                                  {"ultimo": 0, "notas": 0})
            s["ultimo"] = max(s["ultimo"], int(dados["numero"]))
            s["notas"] += 1
        if pausa and i:
            time.sleep(pausa)
    return series


def pela_sefin(sefin, cod_municipio: str, cnpj: str, serie: str, desde: int = 0) -> int:
    """Maior número de DPS desta série que já virou nota, a partir de `desde`."""
    consultas = 0

    def existe(n):
        nonlocal consultas
        consultas += 1
        return sefin.consultar_dps(D.id_dps(cod_municipio, cnpj, serie, n)) is not None

    ultimo = desde
    while consultas < MAX_CONSULTAS:
        # busca exponencial para cima
        passo = 1
        while consultas < MAX_CONSULTAS and existe(ultimo + passo):
            ultimo += passo
            passo *= 2
        # busca binária entre ultimo (usado) e ultimo + passo (livre)
        lo, hi = ultimo, ultimo + passo
        while hi - lo > 1 and consultas < MAX_CONSULTAS:
            meio = (lo + hi) // 2
            if existe(meio):
                lo = meio
            else:
                hi = meio
        ultimo = lo
        # números rejeitados deixam buracos: confere os 3 seguintes antes de parar
        acima = next((ultimo + k for k in (2, 3, 4) if consultas < MAX_CONSULTAS and existe(ultimo + k)), None)
        if acima is None:
            break
        ultimo = acima
    return ultimo
