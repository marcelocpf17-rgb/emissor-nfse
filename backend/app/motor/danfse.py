#!/usr/bin/env python3
"""
Gera o DANFSe (PDF) a partir do XML de uma NFS-e Nacional.

Segue o modelo obrigatório da NT 008, versão 1.03.01 (Anexo I, "DANFSe v2.1"), em
vigor desde 11/12/2026: mesma disposição do PDF do portal nacional, em página única.
As medidas são as do PDF do portal, em pontos, contadas a partir do topo da folha.
O DANFSe Especial (Anexo II, novos fatos geradores) não é gerado aqui.

Uso:
  python danfse.py caminho\\da\\nfse.xml [--saida arquivo.pdf] [--situacao cancelada|substituida]
"""
import argparse
import gzip
import json
import sys
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

import qrcode
from lxml import etree
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

NS = {"n": "http://www.sped.fazenda.gov.br/nfse"}
URL_CONSULTA = "https://www.nfse.gov.br/ConsultaPublica/?tpc=1&chave="
PASTA = Path(__file__).resolve().parent
CINZA = colors.Color(0.949, 0.949, 0.949)
L, T = A4
# Helvetica tem o mesmo desenho e as mesmas larguras da Arial pedida pela NT
FONTE, FONTE_B = "Helvetica", "Helvetica-Bold"

ESQ, DIR = 8.5, 586.77                       # limites das linhas divisórias
COLUNAS = (8.5, 153.07, 297.64, 442.2, DIR)
RECUO = 3.4                                  # distância do texto até o começo da coluna
LINHA = 19.074                               # altura de uma linha de campos
AVISO = 8.42                                 # altura de um bloco reduzido a uma frase
TEXTO = 8.42                                 # distância entre linhas de texto corrido
FUNDO = 837                                  # borda de baixo da página
CANHOTO = 795.8

# Descrições das opções do leiaute (anexo I da documentação da Sefin Nacional)
C_STAT = {"100": "NFS-e Gerada", "101": "NFS-e de Substituição Gerada", "102": "NFS-e de Decisão Judicial",
          "103": "NFS-e Avulsa", "107": "NFS-e MEI"}
TP_EMIT = {"1": "Prestador", "2": "Tomador", "3": "Intermediário"}
FIN_NFSE = {"0": "NFS-e regular", "1": "NFS-e de crédito", "2": "NFS-e de débito"}
OP_SIMPLES = {"1": "Não Optante", "2": "Optante - Microempreendedor Individual (MEI)",
              "3": "Optante - Microempresa ou Empresa de Pequeno Porte (ME/EPP)"}
REG_AP_SN = {"1": "Regime de apuração dos tributos federais e municipal pelo Simples Nacional",
             "2": "Regime de apuração dos tributos federais pelo SN e ISSQN por fora do SN",
             "3": "Regime de apuração dos tributos federais e municipal por fora do SN"}
REG_AP_IBSCBS = {"1": "IBS e CBS apurados pelo SN"}
TRIB_ISSQN = {"1": "Operação Tributável", "2": "Imunidade", "3": "Exportação de Serviço", "4": "Não Incidência"}
RET_ISSQN = {"1": "Não Retido", "2": "Retido pelo Tomador", "3": "Retido pelo Intermediário"}
REG_ESPECIAL = {"1": "Ato Cooperado (Cooperativa)", "2": "Estimativa", "3": "Microempresa Municipal",
                "4": "Notário ou Registrador", "5": "Profissional Autônomo", "6": "Sociedade de Profissionais",
                "9": "Outros"}
IMUNIDADE = {"0": "Imunidade (tipo não informado na nota de origem)",
             "1": "Patrimônio, renda ou serviços, uns dos outros", "2": "Templos de qualquer culto",
             "3": "Patrimônio, renda ou serviços dos partidos políticos, entidades sindicais e instituições",
             "4": "Livros, jornais, periódicos e o papel destinado a sua impressão",
             "5": "Fonogramas e videofonogramas musicais produzidos no Brasil"}
SUSPENSAO = {"1": "Exigibilidade Suspensa por Decisão Judicial",
             "2": "Exigibilidade Suspensa por Processo Administrativo"}
BENEFICIO = {"1": "Isenção", "2": "Redução da BC em percentual", "3": "Redução da BC em valor",
             "4": "Alíquota Diferenciada"}
RET_PISCOFINS = {"0": "PIS/COFINS/CSLL Não Retidos", "1": "PIS/COFINS Retidos", "2": "PIS/COFINS Não Retidos",
                 "3": "PIS/COFINS/CSLL Retidos", "4": "PIS/COFINS Retidos, CSLL Não Retido",
                 "5": "PIS Retido, COFINS/CSLL Não Retido", "6": "COFINS Retido, PIS/CSLL Não Retido",
                 "7": "PIS Não Retido, COFINS/CSLL Retidos", "8": "PIS/COFINS Não Retidos, CSLL Retido",
                 "9": "COFINS Não Retido, PIS/CSLL Retidos"}


# ------------------------------------------------------------------ leitura
class Nota:
    def __init__(self, caminho):
        self.raiz = etree.parse(str(caminho)).getroot()
        self.inf = self.raiz.find("n:infNFSe", NS)
        self.dps = self.inf.find("n:DPS/n:infDPS", NS)

    def v(self, caminho, base=None):
        el = (base if base is not None else self.inf).find(caminho, NS)
        return el.text.strip() if el is not None and el.text else ""

    def d(self, caminho):
        return self.v(caminho, self.dps)

    def todos(self, caminho):
        return [el.text.strip() for el in self.dps.findall(caminho, NS) if el.text]


@lru_cache(maxsize=1)
def municipios():
    """Código do IBGE -> (nome, UF). Mesma lista usada pelas telas (frontend/public/municipios.json)."""
    return {c: (nome, uf) for c, nome, uf in json.loads(gzip.decompress((PASTA / "municipios.json.gz").read_bytes()))}


def doc(num):
    if len(num) == 14:                       # o CNPJ também pode ter letras
        return f"{num[:2]}.{num[2:5]}.{num[5:8]}/{num[8:12]}-{num[12:]}"
    if len(num) == 11:
        return f"{num[:3]}.{num[3:6]}.{num[6:9]}-{num[9:]}"
    return num or "-"


def cep(c):
    return f"{c[:2]}.{c[2:5]}-{c[5:]}" if len(c) == 8 else (c or "-")


def data(x):
    if not x:
        return "-"
    d = f"{x[8:10]}/{x[5:7]}/{x[:4]}"
    return d + (f" {x[11:19]}" if len(x) > 10 else "")


def moeda(x):
    if x in ("", None):
        return "-"
    s = f"{Decimal(x):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {s}"


def pct(x):
    return f"{Decimal(x):.2f} %".replace(".", ",") if x else "-"


def fone(f):
    if len(f) in (10, 11):
        return f"({f[:2]}) {f[2:-4]}-{f[-4:]}"
    return f or "-"


def soma(*valores):
    """Soma o que estiver preenchido; vazio se nada estiver."""
    v = [Decimal(x) for x in valores if x]
    return sum(v) if v else ""


def limitar(texto, maximo):
    """Reticências como manda a NT: 40 caracteres viram 37 + '...'."""
    return texto if len(texto) <= maximo else texto[:maximo - 3] + "..."


def barra(*partes):
    return " / ".join(p or "-" for p in partes)


def cidade_uf(codigo, nome=""):
    m = municipios().get(codigo)
    return barra(nome or (m[0] if m else ""), m[1] if m else "") if (m or nome) else "-"


# ------------------------------------------------------------------ desenho
class Pagina:
    """Desenha de cima para baixo; `y` é a distância do topo até a última linha divisória."""

    def __init__(self, pdf):
        self.c = canvas.Canvas(str(pdf), pagesize=A4)
        self.y = 39.93

    def texto(self, x, y, texto, tamanho=7, negrito=False, centro=False):
        self.c.setFont(FONTE_B if negrito else FONTE, tamanho)
        (self.c.drawCentredString if centro else self.c.drawString)(x, T - y, texto)

    def fundo(self, x0, y0, x1, y1):
        self.c.setFillColor(CINZA)
        self.c.rect(x0, T - y1, x1 - x0, y1 - y0, stroke=0, fill=1)
        self.c.setFillColor(colors.black)

    def linha(self):
        self.c.setLineWidth(0.5)
        self.c.line(ESQ, T - self.y, DIR, T - self.y)

    def campos(self, itens, destaque=None):
        """Uma linha de campos. itens: (coluna 0-3, rótulo, valor); o valor vai até o próximo campo."""
        if destaque is not None:
            self.fundo(COLUNAS[destaque], self.y + .25, COLUNAS[destaque + 1], self.y + LINHA)
        for i, (col, rotulo, valor) in enumerate(itens):
            x = COLUNAS[col] + RECUO
            fim = COLUNAS[itens[i + 1][0]] if i + 1 < len(itens) else DIR
            self.texto(x, self.y + 5.95, rotulo, 6, True)
            valor = " ".join((valor or "-").split())
            corte = valor
            while stringWidth(corte, FONTE, 7) > fim - x - 2 and len(corte) > 4:
                valor = valor[:-1]
                corte = valor.rstrip() + "..."
            self.texto(x, self.y + 13.63, corte)
        self.y += LINHA

    def bloco(self, titulo, itens):
        """Primeira linha de um bloco: o título ocupa a primeira coluna."""
        self.linha()
        self.fundo(COLUNAS[0], self.y + .25, COLUNAS[1], self.y + LINHA)
        self.texto(ESQ + RECUO, self.y + 6.85, titulo, 7, True)
        self.campos(itens)

    def fim_bloco(self):
        self.y += .5

    def aviso(self, texto):
        self.linha()
        self.texto((ESQ + DIR) / 2, self.y + 6.7, texto, centro=True)
        self.y += AVISO

    def paragrafo(self, linhas, primeira):
        for i, ln in enumerate(linhas):
            self.texto(ESQ + RECUO, self.y + primeira + i * TEXTO, ln)


def quebrar(texto):
    return [ln for p in texto.splitlines() for ln in (simpleSplit(p, FONTE, 7, DIR - ESQ - 2 * RECUO) or [""])]


def pessoa(p, titulo, nome_aviso, g, com_im=True, contato=True):
    """Tomador, destinatário ou intermediário: mesma disposição de campos."""
    if g is None:
        p.aviso(f"{nome_aviso} NÃO IDENTIFICADO NA NFS-e")
        return
    v = lambda c: (g.findtext("/".join("n:" + x for x in c.split("/")), "", NS) or "").strip()  # noqa: E731
    itens = [(1, "CNPJ / CPF / NIF", doc(v("CNPJ") or v("CPF")) if v("CNPJ") or v("CPF") else v("NIF"))]
    if com_im:
        itens.append((2, "Indicador Municipal (Inscrição)", v("IM")))
    p.bloco(titulo, itens + [(3, "Telefone", fone(v("fone")))])
    if v("end/endNac/cMun"):
        cidade, codigo = cidade_uf(v("end/endNac/cMun")), barra(v("end/endNac/cMun"), cep(v("end/endNac/CEP")))
    else:
        cidade = barra(v("end/endExt/xCidade"), v("end/endExt/cPais")) if v("end/endExt/xCidade") else ""
        codigo = barra("", v("end/endExt/cEndPost")) if v("end/endExt/cEndPost") else ""
    p.campos([(0, "Nome / Nome Empresarial", limitar(v("xNome"), 80)), (2, "Município / Sigla UF", cidade),
              (3, "Código IBGE / CEP", codigo)])
    if contato:
        p.campos([(0, "Endereço", endereco(v, "end/")), (2, "E-mail", v("email"))])
    p.fim_bloco()


def endereco(v, base):
    partes = [v(base + t) for t in ("xLgr", "nro", "xCpl", "xBairro")]
    return limitar(", ".join(x for x in partes if x), 80)


def informacoes(n):
    """Informações complementares, na ordem da NT. Devolve (texto do contribuinte, demais itens, linha dos tributos)."""
    itens = []

    def item(rotulo, valor):
        if valor:
            itens.append(f"{rotulo} {valor}")
    ic, ob, un = "n:serv/n:infoCompl/", "n:serv/n:obra/", "n:IBSCBS/n:imovel/n:gUnidImob"
    item("NFS-e Subst.:", n.d("n:subst/n:chSubstda"))
    item("Doc. Ref.:", n.d(ic + "n:docRef"))
    item("Inf. Obra - Cód. Obra:", n.d(ob + "n:cObra"))
    item("Inf. Obra - CIB:", n.d(ob + "n:cCIB"))
    item("Inf. Obra - CEP:", n.d(ob + "n:end/n:CEP"))
    item("Inf. Obra - CEP Ext.:", n.d(ob + "n:end/n:endExt/n:cEndPost"))
    for u in n.dps.findall(un, NS):
        item("Inf. Imóvel - CIB:", n.v("n:cCIB", u))
        item("Inf. Imóvel - CEP:", n.v("n:end/n:CEP", u))
        item("Insc. Imob.:", n.v("n:inscImobFisc", u))
    item("Insc. Imob.:", n.d(ob + "n:inscImobFisc"))
    item("Cod. Evt.:", n.d("n:serv/n:atvEvento/n:idAtvEvt"))
    item("Doc. Tec.:", n.d(ic + "n:idDocTec"))
    item("Núm. Ped.:", n.d(ic + "n:xPed"))
    item("Item Ped.:", ", ".join(n.todos(ic + "n:gItemPed/n:xItemPed")))
    item("Inf. A. T. Mun.:", " ".join(n.v("n:xOutInf").split()))

    tt = "n:valores/n:trib/n:totTrib/"
    if n.d(tt + "n:pTotTribSN"):
        trib = f'Alíquota no Simples Nacional: {pct(n.d(tt + "n:pTotTribSN"))}'
    else:
        def total(ente):
            v = n.d(f"{tt}n:vTotTrib/n:vTotTrib{ente}")
            return moeda(v) if v else pct(n.d(f"{tt}n:pTotTrib/n:pTotTrib{ente}"))
        trib = f'Federais: {total("Fed")} ; Estaduais: {total("Est")} ; Municipais: {total("Mun")}'
    contrib = " ".join(n.d(ic + "n:xInfComp").split())
    return contrib, itens, "Totais Aproximados dos Tributos cfe. Lei nº 12.741/2012: " + trib


def _desenhar(n, pdf, situacao, canhoto=True, contato=True, max_desc=None):
    """Desenha a nota. Devolve a página e se tudo coube nesta disposição."""
    p = Pagina(pdf)
    c = p.c
    chave = n.inf.get("Id", "")[3:]
    c.setTitle(f'NFS-e {n.v("n:nNFSe")} - {chave}')
    c.setAuthor(n.v("n:emit/n:xNome"))
    c.setSubject("DANFSe - Documento Auxiliar da NFS-e")
    cod_trib = n.d("n:serv/n:cServ/n:cTribNac")
    fora_do_iss = cod_trib.startswith("99")

    # Cabeçalho
    p.fundo(ESQ, 5.67, DIR, 39.68)
    c.drawImage(ImageReader(str(PASTA / "logo_nfse.png")), 11.91, T - 33.24, 115.65, 22.92,
                mask="auto", preserveAspectRatio=True)
    teste = n.d("n:tpAmb") == "2"
    sobe = 4.4 if teste else 0               # abre espaço para a terceira linha
    p.texto(L / 2, 20.8 - sobe, "DANFSe v2.1", 9, True, True)
    p.texto(L / 2, 31.1 - sobe, "Documento Auxiliar da NFS-e", 9, True, True)
    if teste:
        c.setFillColor(colors.red)
        p.texto(L / 2, 36.8, "NFS-e SEM VALIDADE JURÍDICA", 9, True, True)
        c.setFillColor(colors.black)
    x = COLUNAS[3] + RECUO
    if not fora_do_iss:
        uf = n.v("n:emit/n:enderNac/n:UF")
        cidade = f'Município: {n.v("n:xLocEmi") or "-"}' + (f" - {uf}" if uf else "")
        while stringWidth(cidade, FONTE, 8) > DIR - x and len(cidade) > 4:
            cidade = cidade[:-4] + "..."
        p.texto(x, 18.7, cidade, 8)
    p.texto(x, 25.9, f'Ambiente Gerador: {n.v("n:ambGer") or "-"}', 6)
    p.texto(x, 32.7, f'Tipo de Ambiente: {n.d("n:tpAmb") or "-"}', 6)

    # Dados da NFS-e
    p.linha()
    p.fundo(COLUNAS[0], 105.11, COLUNAS[1], 125.33)
    fin = n.d("n:finNFSe") or n.d("n:IBSCBS/n:finNFSe")
    stat = n.v("n:cStat")
    for i, linha in enumerate((
            [("CHAVE DE ACESSO DA NFS-e", chave)],
            [("NÚMERO DA NFS-e", n.v("n:nNFSe")), ("COMPETÊNCIA DA NFS-e", data(n.d("n:dCompet"))),
             ("DATA E HORA DA EMISSÃO DA NFS-e", data(n.v("n:dhProc")))],
            [("NÚMERO DA DPS", n.d("n:nDPS")), ("SÉRIE DA DPS", n.d("n:serie")),
             ("DATA E HORA DA EMISSÃO DA DPS", data(n.d("n:dhEmi")))],
            [("EMITENTE DA NFS-e", TP_EMIT.get(n.d("n:tpEmit"))),
             ("SITUAÇÃO DA NFS-e", limitar(C_STAT.get(stat, stat), 40)),
             ("FINALIDADE", limitar(FIN_NFSE.get(fin, fin), 40))])):
        for col, (rotulo, valor) in enumerate(linha):
            p.texto(COLUNAS[col] + RECUO, 51 + i * 20.224, rotulo, 7, True)
            p.texto(COLUNAS[col] + RECUO, 58.95 + i * 20.224, valor or "-")
    qr = qrcode.make(URL_CONSULTA + chave, border=0)
    c.drawImage(ImageReader(qr.get_image()), 491.99, T - 89.76, 45, 45)
    for i, t in enumerate(("A autenticidade desta NFS-e pode ser verificada",
                           "pela leitura deste código QR ou pela consulta da",
                           "chave de acesso no portal nacional da NFS-e")):
        p.texto(x, 97.4 + i * 6.8, t, 6)
    p.y = 125.58

    # Prestador: a DPS só traz nome e endereço quando ele não é o emitente
    emitente = n.d("n:tpEmit") == "1"

    def pr(c):
        cam = "/".join("n:" + x for x in c.split("/"))
        return n.d("n:prest/" + cam) or (n.v("n:emit/" + cam) if emitente else "")
    sn = "n:prest/n:regTrib/n:"
    simples = n.d(sn + "opSimpNac")
    p.bloco("PRESTADOR / FORNECEDOR", [
        (1, "CNPJ / CPF / NIF", doc(pr("CNPJ") or pr("CPF")) if pr("CNPJ") or pr("CPF") else pr("NIF")),
        (2, "Indicador Municipal (Inscrição)", pr("IM")), (3, "Telefone", fone(pr("fone")))])
    base = "end/" if n.d("n:prest/n:end/n:xLgr") or not emitente else "enderNac/"
    nac = "end/endNac/" if base == "end/" else base
    if pr(nac + "cMun"):
        cidade, codigo = cidade_uf(pr(nac + "cMun")), barra(pr(nac + "cMun"), cep(pr(nac + "CEP")))
    else:
        cidade, codigo = pr("end/endExt/xCidade"), barra("", pr("end/endExt/cEndPost"))
    p.campos([(0, "Nome / Nome Empresarial", limitar(pr("xNome"), 80)), (2, "Município / Sigla UF", cidade),
              (3, "Código IBGE / CEP", codigo)])
    if contato:
        p.campos([(0, "Endereço", endereco(pr, base)), (2, "E-mail", pr("email"))])
    ap, ap_ibs = n.d(sn + "regApTribSN"), n.d(sn + "regApIBSCBSSN")
    p.campos([(0, "Simples Nacional na Data de Competência", limitar(OP_SIMPLES.get(simples, simples), 40)),
              (1, "Regime de Apuração Tributária pelo SN", limitar(REG_AP_SN.get(ap, ap), 80)),
              (3, "Reg. Apur. Tributária pelo SN para IBS/CBS", limitar(REG_AP_IBSCBS.get(ap_ibs, ap_ibs), 40))])
    p.fim_bloco()

    # Tomador, destinatário e intermediário
    pessoa(p, "TOMADOR / ADQUIRENTE", "TOMADOR/ADQUIRENTE DA OPERAÇÃO", n.dps.find("n:toma", NS), contato=contato)
    dest = n.dps.find("n:dest", NS)
    dest = dest if dest is not None else n.dps.find("n:IBSCBS/n:dest", NS)
    if dest is None and (n.d("n:indDest") or n.d("n:IBSCBS/n:indDest")) == "0":
        p.aviso("O DESTINATÁRIO É O PRÓPRIO TOMADOR/ADQUIRENTE DA OPERAÇÃO")
    else:
        pessoa(p, "DESTINATÁRIO DA OPERAÇÃO", "DESTINATÁRIO DA OPERAÇÃO", dest, com_im=False, contato=contato)
    pessoa(p, "INTERMEDIÁRIO DA OPERAÇÃO", "INTERMEDIÁRIO DA OPERAÇÃO", n.dps.find("n:interm", NS), contato=contato)

    # Serviço
    cs = "n:serv/n:cServ/n:"
    nbs = n.d(cs + "cNBS")
    loc = n.d("n:serv/n:locPrest/n:cLocPrestacao")
    trib = f"{cod_trib[:2]}.{cod_trib[2:4]}.{cod_trib[4:]}" if len(cod_trib) == 6 else cod_trib
    p.bloco("SERVIÇO PRESTADO", [
        (1, "Código de Tributação Nacional / Municipal", barra(trib, n.d(cs + "cTribMun"))),
        (2, "Código da NBS", f"{nbs[0]}.{nbs[1:5]}.{nbs[5:7]}.{nbs[7:]}" if len(nbs) == 9 else nbs),
        (3, "Local da Prestação / Sigla UF / País",
         barra(n.v("n:xLocPrestacao") or municipios().get(loc, ("", ""))[0], municipios().get(loc, ("", ""))[1],
               n.d("n:serv/n:locPrest/n:cPaisPrestacao")))])
    desc_trib = quebrar(limitar(n.v("n:xTribMun") or n.v("n:xTribNac") or "-", 170))[:2]
    p.paragrafo(desc_trib, 6.68)
    p.y += 12.13 + (len(desc_trib) - 1) * TEXTO
    if n.d(cs + "cAtvSN"):
        p.campos([(0, "Código da Atividade do Simples Nacional", n.d(cs + "cAtvSN"))])
    desc = quebrar(limitar(n.d(cs + "xDescServ") or "-", 1300))
    if max_desc and len(desc) > max_desc:
        desc = desc[:max_desc]
        desc[-1] = desc[-1][:-3] + "..."
    p.texto(ESQ + RECUO, p.y + 5.95, "Descrição do Serviço", 6, True)
    p.paragrafo(desc, 13.63)
    p.y += LINHA + (len(desc) - 1) * TEXTO
    p.fim_bloco()

    # Tributação municipal
    tm, val = "n:valores/n:trib/n:tribMun/n:", "n:valores/n:"
    if fora_do_iss:
        p.aviso("TRIBUTAÇÃO MUNICIPAL (ISSQN) - OPERAÇÃO NÃO SUJEITA AO ISSQN")
    else:
        inc = municipios().get(n.v("n:cLocIncid"), ("", ""))
        p.bloco("TRIBUTAÇÃO MUNICIPAL (ISSQN)", [
            (1, "Tipo de Tributação do ISSQN", TRIB_ISSQN.get(n.d(tm + "tribISSQN"))),
            (2, "Município / Sigla UF / País de Incidência do ISSQN",
             barra(n.v("n:xLocIncid") or inc[0], inc[1], n.d(tm + "cPaisResult")))])
        # estas duas linhas só aparecem quando algum campo delas está na nota
        imun, susp = n.d(tm + "tpImunidade"), n.d(tm + "exigSusp/n:tpSusp")
        esp = REG_ESPECIAL.get(n.d(sn + "regEspTrib"), "")
        if imun or susp or esp:
            p.campos([(0, "Regime Especial de Tributação do ISSQN", esp),
                      (1, "Tipo de Imunidade do ISSQN", limitar(IMUNIDADE.get(imun, imun), 40)),
                      (2, "Suspensão da Exigibilidade do ISSQN", limitar(SUSPENSAO.get(susp, susp), 40)),
                      (3, "Número Processo Suspensão", n.d(tm + "exigSusp/n:nProcesso"))])
        bm, calc = n.v(val + "tpBM"), n.v(val + "vCalcBM") or n.d(tm + "BM/n:vRedBCBM")
        ajustes = soma(n.d(val + "vAjusteBC/n:vAjusteBCISSQN"), n.v(val + "vCalcAjusteBCISSQN"))
        incond = desconto(n)
        if bm or calc or ajustes != "" or incond:
            p.campos([(0, "Benefício Municipal", BENEFICIO.get(bm, bm)), (1, "Cálculo do BM", moeda(calc)),
                      (2, "Total de Ajustes (Deduções/Reduções)", moeda(ajustes)),
                      (3, "Desconto Incondicionado", moeda(incond))])
        p.campos([(0, "BC ISSQN", moeda(n.v(val + "vBC"))), (1, "Alíquota Aplicada", pct(n.v(val + "pAliqAplic"))),
                  (2, "Retenção do ISSQN", RET_ISSQN.get(n.d(tm + "tpRetISSQN"))),
                  (3, "ISSQN Apurado", moeda(n.v(val + "vISSQN")))])
        p.fim_bloco()

    # Tributação federal
    tf = "n:valores/n:trib/n:tribFed/n:"
    ret, pis, cofins, csll = (n.d(tf + t) for t in ("piscofins/n:tpRetPisCofins", "piscofins/n:vPis",
                                                    "piscofins/n:vCofins", "vRetCSLL"))
    retido = ret == "1"
    p.bloco("TRIBUTAÇÃO FEDERAL (EXCETO CBS)", [
        (1, "IRRF", moeda(n.d(tf + "vRetIRRF"))), (2, "Contribuição Previdenciária - Retida", moeda(n.d(tf + "vRetCP"))),
        (3, "Contribuições Sociais - Retidas", moeda(soma(csll, pis, cofins) if retido else csll))])
    if n.d("n:dCompet")[:4] <= "2026":       # a partir de 2027 não há mais PIS/COFINS
        p.campos([(0, "PIS - Débito Apuração Própria", moeda("0" if retido else pis)),
                  (1, "COFINS - Débito Apuração Própria", moeda("0" if retido else cofins)),
                  (2, "Descrição Contrib. Sociais - Retidas",
                   f"{ret} - {RET_PISCOFINS[ret]}" if ret in RET_PISCOFINS else ret)])
    p.fim_bloco()

    # IBS/CBS. Leiaute 1.02: CST e cClassTrib direto em trib; notas antigas (1.01) trazem em trib/gIBSCBS
    g, iv, it = "n:IBSCBS/n:valores/n:trib/n:", "n:IBSCBS/n:valores/n:", "n:IBSCBS/n:totCIBS/n:"
    cst = n.d(g + "CST") or n.d(g + "gIBSCBS/n:CST")
    classe = n.d(g + "cClassTrib") or n.d(g + "gIBSCBS/n:cClassTrib")
    inc = n.v("n:IBSCBS/n:cLocalidadeIncid")
    indop = n.d("n:IBSCBS/n:cIndOp")
    p.bloco("TRIBUTAÇÃO IBS / CBS", [
        (1, "CST / cClassTrib", barra(cst, classe) if cst or classe else ""),
        (2, "Indicador de Operação / Código IBGE Incidência / Município Incidência / Sigla UF",
         barra(indop, inc, cidade_uf(inc, n.v("n:IBSCBS/n:xLocalidadeIncid"))) if indop or inc else "")])
    ajuste = ""
    if n.v(iv + "vBC"):
        ajuste = abs(soma("0", desconto(n), n.v(iv + "vCalcAjusteBCIBSCBS"), n.v("n:valores/n:vISSQN"), pis, cofins,
                          n.d("n:valores/n:vAjusteBC/n:vAjusteBCIBSCBSComExt")))
    tem = n.v(iv + "vBC") != ""
    p.campos([(0, "Ajustes da Base de Cálculo", moeda(ajuste)), (1, "Base de Cálculo Após Ajustes", moeda(n.v(iv + "vBC"))),
              (2, "Red. Alíquota IBS / Red. Alíquota CBS",
               barra(pct(n.v(iv + "uf/n:pRedAliqUF")), pct(n.v(iv + "mun/n:pRedAliqMun")), pct(n.v(iv + "fed/n:pRedAliqCBS")))),
              (3, "Alíquota - IBS UF / IBS Mun",
               barra(pct(n.v(iv + "uf/n:pIBSUF")), pct(n.v(iv + "mun/n:pIBSMun"))) if tem else "")])
    p.campos([(0, "Alíq. Efetiva Municipal - IBS", pct(n.v(iv + "mun/n:pAliqEfetMun"))),
              (1, "Valor Apurado Municipal - IBS", moeda(n.v(it + "gIBS/n:gIBSMunTot/n:vIBSMun"))),
              (2, "Alíq. Efetiva Estadual - IBS", pct(n.v(iv + "uf/n:pAliqEfetUF"))),
              (3, "Valor Apurado Estadual - IBS", moeda(n.v(it + "gIBS/n:gIBSUFTot/n:vIBSUF")))])
    ibs, cbs = n.v(it + "gIBS/n:vIBSTot"), n.v(it + "gCBS/n:vCBS")
    p.campos([(0, "Valor Total Apurado - IBS", moeda(ibs)), (1, "Alíquota - CBS", pct(n.v(iv + "fed/n:pCBS"))),
              (2, "Alíquota Efetiva - CBS", pct(n.v(iv + "fed/n:pAliqEfetCBS"))),
              (3, "Valor Total Apurado - CBS", moeda(cbs))])
    p.fim_bloco()

    # Simples Nacional: some para não optante; a segunda linha só com dados
    if simples != "1":
        p.bloco("SIMPLES NACIONAL", [(1, "Receita Bruta no Simples Nacional", moeda(n.v(iv + "vReceitaBrutaSN")))])
        s = [n.v(it + "gTribSN/n:" + t) for t in ("pIBSSN", "vIBSSN", "pCBSSN", "vCBSSN")]
        if any(s):
            p.campos([(0, "Alíq. Total do IBS no Simples Nacional", pct(s[0])),
                      (1, "Valor Apurado do IBS no Simples Nacional", moeda(s[1])),
                      (2, "Alíq. da CBS no Simples Nacional", pct(s[2])),
                      (3, "Valor Apurado da CBS no Simples Nacional", moeda(s[3]))])
        p.fim_bloco()

    # Valor total
    liquido = n.v(val + "vLiq")
    p.bloco("VALOR TOTAL DA NFS-e", [
        (1, "VALOR DA OPERAÇÃO / SERVIÇO", moeda(n.d(val + "vServPrest/n:vServ"))),
        (2, "Desconto Incondicionado", moeda(desconto(n))),
        (3, "Desconto Condicionado", moeda(n.d(val + "vDescCondIncond/n:vDescCond")))])
    p.campos([(0, "Total das Retenções (ISSQN / Federais)", moeda(n.v(val + "vTotalRet"))),
              (1, "VALOR LÍQUIDO DA NFS-e", moeda(liquido)), (2, "Total do IBS/CBS", moeda(soma(ibs, cbs))),
              (3, "VALOR LÍQUIDO DA NFS-e + IBS/CBS", moeda(n.v(it + "vTotNF") or liquido))], destaque=3)
    p.fim_bloco()

    # Informações complementares: só o texto livre do contribuinte pode ser abreviado
    p.linha()
    p.texto(ESQ + RECUO, p.y + 6.8, "INFORMAÇÕES COMPLEMENTARES", 7, True)
    contrib, outros, tributos = informacoes(n)
    limite = CANHOTO if canhoto else FUNDO
    cabem = int((limite - p.y - 18.4 - 3) // TEXTO) + 1

    def montar(livre):
        t = " | ".join(([f"Inf. Cont.: {livre}"] if livre else []) + outros)
        return (quebrar(t) if t else [""]) + quebrar(tributos)
    linhas = montar(contrib)
    coube = len(linhas) <= cabem
    if not coube:                            # encurta até caber (busca binária no tamanho do texto)
        a, b = 0, len(contrib)
        while a < b:
            meio = (a + b + 1) // 2
            a, b = (meio, b) if len(montar(contrib[:meio] + "...")) <= cabem else (a, meio - 1)
        linhas = montar(contrib[:a] + "..." if a else "")
    p.paragrafo(linhas, 18.4)
    obrigatorias = len(linhas) <= cabem      # o que não pode ser abreviado coube

    # Canhoto (opcional) e borda
    c.setLineWidth(1)
    if canhoto:
        for col, rotulo, valor in ((0, "DATA CIENTIFICAÇÃO", ""), (1, "IDENTIFICAÇÃO E ASSINATURA", ""),
                                   (2, "Nº NFS-e / CHAVE NFS-e", f'{n.v("n:nNFSe")} / {chave}')):
            x1 = DIR if col == 2 else COLUNAS[col + 1]
            c.rect(COLUNAS[col] + .5, T - 815.88, x1 - COLUNAS[col], 815.88 - CANHOTO)
            p.texto(COLUNAS[col] + RECUO + 1, 801.9, rotulo, 6, True)
            p.texto(COLUNAS[col] + RECUO + 1, 809.7, valor)
    c.rect(5, T - FUNDO, L - 10, FUNDO - 5)

    if situacao:
        c.saveState()
        c.setFillColor(colors.Color(0.65, 0.65, 0.65, alpha=0.5))
        c.setFont(FONTE, 72)
        c.translate(L / 2, T / 2)
        c.rotate(45)
        c.drawCentredString(0, 0, "CANCELADA" if situacao == "cancelada" else "SUBSTITUÍDA")
        c.restoreState()
    c.showPage()
    return p, coube, obrigatorias


def desconto(n):
    return n.d("n:valores/n:vDescCondIncond/n:vDescIncond")


def gerar(xml, pdf, situacao=None):
    """
    Sempre uma página. Se a nota for longa demais, tira nesta ordem só o que a NT deixa tirar:
    canhoto, linhas de endereço/e-mail, texto livre do contribuinte e fim da descrição do serviço.
    """
    n = Nota(xml)
    opcoes = [dict(), dict(canhoto=False), dict(canhoto=False, contato=False)]
    for o in opcoes:
        p, coube, obrigatorias = _desenhar(n, pdf, situacao, **o)
        if coube:
            break
    else:
        # nem sem endereços o texto livre cabe inteiro: volta os endereços se só ele precisar encurtar
        for o in [opcoes[1], opcoes[2]] + [dict(opcoes[2], max_desc=k) for k in range(12, 0, -1)]:
            p, _, obrigatorias = _desenhar(n, pdf, situacao, **o)
            if obrigatorias:
                break
    p.c.save()
    return pdf


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("xml")
    ap.add_argument("--saida")
    ap.add_argument("--situacao", choices=("cancelada", "substituida"))
    a = ap.parse_args()
    xml = Path(a.xml)
    if not xml.exists():
        sys.exit(f"Arquivo não encontrado: {xml}")
    pdf = Path(a.saida) if a.saida else xml.with_suffix(".pdf")
    print(f"DANFSe gerado: {gerar(xml, pdf, a.situacao)}")


if __name__ == "__main__":
    main()
