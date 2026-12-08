"""
Descobre a série e o último número de DPS já usados pela empresa, nos portais.

1. ADN (distribuição por NSU): lê as NFS-e emitidas pelo CNPJ e pega o maior
   nDPS de cada série. É o único lugar que mostra notas emitidas por outros
   sistemas (Emissor Web, ERP antigo).
2. Sefin (GET /dps/{id}): confere, série por série, se há números acima do
   encontrado (o ADN pode ter alguns minutos de atraso) com uma busca rápida.

Atenção a dois pontos que confundem:
- O número que o portal mostra na lista de notas é o da NFS-e (nNFSe), uma
  sequência única do CNPJ gerada pela Sefin. O que o app controla é o número da
  DPS, que é por série. Os dois são diferentes.
- As séries têm faixas por canal de emissão (leiaute, Anexo IV): 1 a 49999 é de
  aplicativo próprio (como este app), 50000 a 69999 do Emissor Móvel, 70000 a
  79999 do Emissor Web e 80000 a 89999 de transcrição manual. O app só pode
  usar a faixa de aplicativo próprio.

O resultado é só uma sugestão: o usuário confere e salva.
"""

from __future__ import annotations

import time

from lxml import etree

from .motor import dps as D

FAIXAS = [(1, 49999, "Aplicativo próprio"), (50000, 69999, "Emissor Móvel"),
          (70000, 79999, "Emissor Web"), (80000, 89999, "Transcrição manual (Web)")]


def canal(serie: str) -> str:
    n = int(serie) if str(serie).isdigit() else -1
    return next((nome for a, b, nome in FAIXAS if a <= n <= b), "Outra")


def serie_do_app(serie: str) -> bool:
    return str(serie).isdigit() and 1 <= int(serie) <= 49999


MAX_LOTES = 60          # ~3.000 documentos; o suficiente para descobrir a numeração
MAX_CONSULTAS = 80      # consultas GET /dps por série
JANELA_BURACOS = 10     # DPS recusadas deixam números sem nota; olha até 10 à frente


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
    n = raiz.xpath(".//*[local-name()='infNFSe']/*[local-name()='nNFSe']")
    amb = raiz.xpath(".//*[local-name()='infNFSe']/*[local-name()='ambGer']")
    ver = raiz.xpath(".//*[local-name()='infNFSe']/*[local-name()='verAplic']")
    return {"amb_ger": amb[0].text.strip() if amb and amb[0].text else None,
            "ver_aplic_nfse": ver[0].text.strip() if ver and ver[0].text else None,"cnpj": t("prest/CNPJ"), "serie": t("serie"), "numero": t("nDPS"), "tp_amb": t("tpAmb"),
            "nnfse": n[0].text.strip() if n and n[0].text else None, "dh_emi": t("dhEmi")}


def pelo_adn(adn, cnpj: str | None, pausa: float = 1.0, resumo: dict | None = None,
             cnpj_empresa: str | None = None) -> dict[str, dict]:
    """{serie: {"ultimo": n, "notas": qtd}} das notas emitidas pelo CNPJ.
    `resumo` recebe documentos lidos e a última NFS-e (número que o portal mostra)."""
    series: dict[str, dict] = {}
    resumo = resumo if resumo is not None else {}
    resumo.update({"documentos": 0, "notas_emitidas": 0, "ultima_nfse": None, "ultima_nfse_em": None})
    nsu = 0
    for i in range(MAX_LOTES):
        docs, fim = adn.lote(nsu, cnpj)
        if fim:
            break
        for d in docs:
            nsu = max(nsu, d["nsu"])
            resumo["documentos"] += 1
            if not d["xml"] or "EVENTO" in d["tipo"].upper():
                continue
            dados = _dados_dps(d["xml"])
            alvo = (cnpj_empresa or cnpj or "").upper()
            if not dados or (dados["cnpj"] or "").upper() != alvo or not (dados["numero"] or "").isdigit():
                continue
            s = series.setdefault(str(int(dados["serie"])) if (dados["serie"] or "").isdigit() else dados["serie"],
                                  {"ultimo": 0, "notas": 0})
            if int(dados["numero"]) >= s["ultimo"]:
                s["ultimo"] = int(dados["numero"])
                # ambGer 1 = nota gerada pelo sistema da prefeitura e compartilhada com o ADN
                s["origem"] = "Sistema da prefeitura" + (f" ({dados['ver_aplic_nfse'].split()[0]})"
                                                         if dados["ver_aplic_nfse"] else "") \
                    if dados["amb_ger"] == "1" else None
            s["notas"] += 1
            resumo["notas_emitidas"] += 1
            if (dados["nnfse"] or "").isdigit() and int(dados["nnfse"]) > int(resumo["ultima_nfse"] or 0):
                resumo["ultima_nfse"], resumo["ultima_nfse_em"] = dados["nnfse"], dados["dh_emi"]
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
        # números recusados deixam buracos (na prova de conceito, as DPS 1 a 4):
        # confere os próximos antes de concluir que acabou
        acima = next((ultimo + k for k in range(1, JANELA_BURACOS + 1)
                      if consultas < MAX_CONSULTAS and existe(ultimo + k)), None)
        if acima is None:
            break
        ultimo = acima
    return ultimo
