#!/usr/bin/env python3
"""
Gera o DANFSe (PDF) a partir do XML de uma NFS-e Nacional, seguindo a NT 008
(A4 retrato, página única, QR Code da consulta pública, aviso de ambiente de
testes e marca d'água de cancelada/substituída).

Uso:
  python danfse.py caminho\\da\\nfse.xml [--saida arquivo.pdf] [--situacao cancelada|substituida]
"""
import argparse
import sys
from pathlib import Path

import qrcode
from lxml import etree
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import cm, mm
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfgen import canvas

NS = {"n": "http://www.sped.fazenda.gov.br/nfse"}
URL_CONSULTA = "https://www.nfse.gov.br/ConsultaPublica/?tpc=1&chave="
CINZA = colors.Color(0.95, 0.95, 0.95)
L, T = A4
MARGEM = 2 * mm
LARG = L - 2 * MARGEM
FONTE, FONTE_B = "Helvetica", "Helvetica-Bold"

OP_SIMPLES = {"1": "Não optante", "2": "Optante - MEI", "3": "Optante - ME/EPP"}
TRIB_ISSQN = {"1": "Operação tributável", "2": "Imunidade", "3": "Exportação de serviço", "4": "Não incidência"}
RET_ISSQN = {"1": "Não retido", "2": "Retido pelo tomador", "3": "Retido pelo intermediário"}
FIN_NFSE = {"0": "NFS-e regular", "1": "NFS-e de crédito", "2": "NFS-e de débito"}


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


def doc(num):
    if len(num) == 14 and num.isdigit():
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
    if not x:
        return "-"
    s = f"{float(x):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {s}"


def pct(x):
    return f"{float(x):.2f}%".replace(".", ",") if x else "-"


def fone(f):
    if len(f) in (10, 11):
        return f"({f[:2]}) {f[2:-4]}-{f[-4:]}"
    return f or "-"


# ------------------------------------------------------------------ desenho
class Pagina:
    def __init__(self, pdf):
        self.c = canvas.Canvas(str(pdf), pagesize=A4)
        self.y = T - MARGEM

    def titulo_bloco(self, texto):
        h = 3.6 * mm
        self.c.setFillColor(CINZA)
        self.c.rect(MARGEM, self.y - h, LARG, h, stroke=0, fill=1)
        self.c.setFillColor(colors.black)
        self.c.setFont(FONTE_B, 7)
        self.c.drawString(MARGEM + 1.5 * mm, self.y - h + 1.1 * mm, texto.upper())
        self.y -= h
        self.linha()

    def linha(self):
        self.c.setLineWidth(0.5)
        self.c.line(MARGEM, self.y, MARGEM + LARG, self.y)

    def campos(self, itens, x0=MARGEM, largura=LARG, avanca=True):
        """itens: lista de (rótulo, valor, fração da largura)."""
        h = 6.6 * mm
        x = x0
        for rotulo, valor, frac in itens:
            w = largura * frac
            self.c.setFont(FONTE_B, 6)
            self.c.drawString(x + 1.5 * mm, self.y - 2.4 * mm, rotulo)
            self.c.setFont(FONTE, 7)
            texto = valor or "-"
            while self.c.stringWidth(texto, FONTE, 7) > w - 3 * mm and len(texto) > 4:
                texto = texto[:-4] + "..."
            self.c.drawString(x + 1.5 * mm, self.y - 5.4 * mm, texto)
            x += w
        if avanca:
            self.y -= h

    def texto_longo(self, rotulo, valor, linhas_max):
        self.c.setFont(FONTE_B, 6)
        self.c.drawString(MARGEM + 1.5 * mm, self.y - 2.4 * mm, rotulo)
        self.c.setFont(FONTE, 7)
        linhas = simpleSplit(valor or "-", FONTE, 7, LARG - 3 * mm)
        if len(linhas) > linhas_max:
            linhas = linhas[:linhas_max]
            linhas[-1] = linhas[-1][:-3] + "..."
        yy = self.y - 5.4 * mm
        for ln in linhas:
            self.c.drawString(MARGEM + 1.5 * mm, yy, ln)
            yy -= 3 * mm
        self.y = yy - 0.6 * mm

    def aviso(self, texto):
        h = 4 * mm
        self.c.setFont(FONTE_B, 7)
        self.c.drawString(MARGEM + 1.5 * mm, self.y - 2.8 * mm, texto)
        self.y -= h


def gerar(xml, pdf, situacao=None):
    n = Nota(xml)
    p = Pagina(pdf)
    c = p.c
    chave = n.inf.get("Id", "")[3:]
    tp_amb = n.d("n:tpAmb")

    # Cabeçalho
    h_cab = 13 * mm
    c.setFillColor(CINZA)
    c.rect(MARGEM, p.y - h_cab, LARG, h_cab, stroke=0, fill=1)
    c.setFillColor(colors.black)
    c.setFont(FONTE_B, 9)
    c.drawCentredString(L / 2, p.y - 4.5 * mm, "DANFSe v2.0")
    c.drawCentredString(L / 2, p.y - 8.2 * mm, "Documento Auxiliar da NFS-e")
    if tp_amb == "2":
        c.setFillColor(colors.red)
        c.drawCentredString(L / 2, p.y - 11.8 * mm, "NFS-e SEM VALIDADE JURÍDICA")
        c.setFillColor(colors.black)
    c.setFont(FONTE, 8)
    c.drawRightString(MARGEM + LARG - 2 * mm, p.y - 4.5 * mm, n.v("n:xLocEmi") or "-")
    c.setFont(FONTE, 6)
    c.drawRightString(MARGEM + LARG - 2 * mm, p.y - 8 * mm,
                      "Ambiente: " + ("Produção" if tp_amb == "1" else "Produção restrita"))
    c.drawRightString(MARGEM + LARG - 2 * mm, p.y - 11 * mm,
                      "Gerador: " + ("Sistema Nacional" if n.v("n:ambGer") == "2" else "Município"))
    p.y -= h_cab
    p.linha()

    # Dados da NFS-e + QR Code à direita
    w_dados = LARG - 3.3 * cm
    topo = p.y
    p.campos([("CHAVE DE ACESSO DA NFS-e", " ".join(chave[i:i + 4] for i in range(0, len(chave), 4)), 1)],
             largura=w_dados)
    p.campos([("NÚMERO DA NFS-e", n.v("n:nNFSe"), .2), ("COMPETÊNCIA", data(n.d("n:dCompet")), .2),
              ("DATA E HORA DA NFS-e", data(n.v("n:dhProc")), .3), ("NÚMERO DA DPS", n.d("n:nDPS"), .15),
              ("SÉRIE", n.d("n:serie"), .15)], largura=w_dados)
    emitente = "Prestador" if n.d("n:tpEmit") == "1" else ("Tomador" if n.d("n:tpEmit") == "2" else "Intermediário")
    situ = {"cancelada": "Cancelada", "substituida": "Substituída"}.get(situacao, "Normal")
    fin = n.d("n:finNFSe") or n.d("n:IBSCBS/n:finNFSe") or "0"
    p.campos([("EMITENTE DA NFS-e", emitente, .3), ("DATA E HORA DA DPS", data(n.d("n:dhEmi")), .3),
              ("SITUAÇÃO", situ, .2), ("FINALIDADE", FIN_NFSE.get(fin, fin), .2)], largura=w_dados)
    qr = qrcode.make(URL_CONSULTA + chave, border=1)
    lado = 2.6 * cm
    c.drawImage(ImageReader(qr.get_image()), MARGEM + LARG - lado - 3 * mm, topo - lado - 0.5 * mm, lado, lado)
    c.setFont(FONTE, 5)
    for i, t in enumerate(("A autenticidade desta NFS-e pode", "ser verificada pela leitura deste",
                           "código QR ou pela consulta da chave")):
        c.drawRightString(MARGEM + LARG - 1.5 * mm, topo - lado - 2.8 * mm - i * 2.2 * mm, t)
    p.y = min(p.y, topo - lado - 9.5 * mm)
    p.linha()

    # Prestador
    e = "n:emit"
    end = e + "/n:enderNac"
    p.titulo_bloco("Prestador / Fornecedor")
    p.campos([("CNPJ / CPF / NIF", doc(n.v(e + "/n:CNPJ") or n.v(e + "/n:CPF")), .25),
              ("Inscrição Municipal", n.v(e + "/n:IM"), .2), ("Telefone", fone(n.v(e + "/n:fone")), .2),
              ("E-mail", n.v(e + "/n:email"), .35)])
    p.campos([("Nome / Nome Empresarial", n.v(e + "/n:xNome"), .6),
              ("Simples Nacional na data de competência", OP_SIMPLES.get(n.d("n:prest/n:regTrib/n:opSimpNac"), "-"), .4)])
    p.campos([("Endereço", f'{n.v(end + "/n:xLgr")}, {n.v(end + "/n:nro")} - {n.v(end + "/n:xBairro")}', .6),
              ("Município / UF", f'{n.v("n:xLocEmi")} / {n.v(end + "/n:UF")}', .25), ("CEP", cep(n.v(end + "/n:CEP")), .15)])

    # Tomador
    t = "n:toma"
    p.titulo_bloco("Tomador / Adquirente")
    if n.dps.find(t, NS) is None:
        p.aviso("TOMADOR / ADQUIRENTE NÃO IDENTIFICADO NA NFS-e")
    else:
        p.campos([("CNPJ / CPF / NIF", doc(n.d(t + "/n:CNPJ") or n.d(t + "/n:CPF") or n.d(t + "/n:NIF")), .25),
                  ("Inscrição Municipal", n.d(t + "/n:IM"), .2), ("Telefone", fone(n.d(t + "/n:fone")), .2),
                  ("E-mail", n.d(t + "/n:email"), .35)])
        p.campos([("Nome / Nome Empresarial", n.d(t + "/n:xNome"), 1)])
        p.campos([("Endereço", f'{n.d(t + "/n:end/n:xLgr")}, {n.d(t + "/n:end/n:nro")} - {n.d(t + "/n:end/n:xBairro")}', .6),
                  ("Código do município", n.d(t + "/n:end/n:endNac/n:cMun"), .25),
                  ("CEP", cep(n.d(t + "/n:end/n:endNac/n:CEP")), .15)])

    p.titulo_bloco("Destinatário da operação")
    p.aviso("O DESTINATÁRIO É O PRÓPRIO TOMADOR/ADQUIRENTE DA OPERAÇÃO" if n.dps.find("n:dest", NS) is None
            else f'{doc(n.d("n:dest/n:CNPJ") or n.d("n:dest/n:CPF"))} - {n.d("n:dest/n:xNome")}')
    p.titulo_bloco("Intermediário da operação")
    p.aviso("INTERMEDIÁRIO DA OPERAÇÃO NÃO IDENTIFICADO NA NFS-e" if n.dps.find("n:interm", NS) is None
            else f'{doc(n.d("n:interm/n:CNPJ") or n.d("n:interm/n:CPF"))} - {n.d("n:interm/n:xNome")}')

    # Serviço
    p.titulo_bloco("Serviço prestado")
    p.campos([("Código de Tributação Nacional", f'{n.d("n:serv/n:cServ/n:cTribNac")} - {n.v("n:xTribNac")}', 1)])
    p.campos([("Código NBS", n.v("n:xNBS") or n.d("n:serv/n:cServ/n:cNBS"), .6),
              ("Local da prestação", n.v("n:xLocPrestacao"), .4)])
    p.texto_longo("Descrição do Serviço", n.d("n:serv/n:cServ/n:xDescServ"), 8)
    p.linha()

    # Tributação municipal
    tm = "n:valores/n:trib/n:tribMun"
    p.titulo_bloco("Tributação municipal (ISSQN)")
    p.campos([("Tributação do ISSQN", TRIB_ISSQN.get(n.d(tm + "/n:tribISSQN"), "-"), .3),
              ("Município de incidência", n.v("n:xLocIncid"), .25),
              ("Retenção do ISSQN", RET_ISSQN.get(n.d(tm + "/n:tpRetISSQN"), "-"), .2),
              ("Alíquota aplicada", pct(n.v("n:valores/n:pAliqAplic")), .25)])
    p.campos([("Valor do serviço", moeda(n.d("n:valores/n:vServPrest/n:vServ")), .3),
              ("Base de cálculo do ISSQN", moeda(n.v("n:valores/n:vBC")), .25),
              ("ISSQN apurado", moeda(n.v("n:valores/n:vISSQN")), .2),
              ("Regime de apuração", "Simples Nacional" if n.d("n:prest/n:regTrib/n:regApTribSN") else "-", .25)])

    # Tributação federal
    pc = "n:valores/n:trib/n:tribFed/n:piscofins"
    p.titulo_bloco("Tributação federal (exceto CBS)")
    p.campos([("CST PIS/COFINS", n.d(pc + "/n:CST"), .2), ("PIS", moeda(n.d(pc + "/n:vPis")), .2),
              ("COFINS", moeda(n.d(pc + "/n:vCofins")), .2), ("IRRF retido", moeda(n.d("n:valores/n:trib/n:tribFed/n:vRetIRRF")), .2),
              ("PIS/COFINS/CSLL retidos", moeda(n.d("n:valores/n:trib/n:tribFed/n:vRetCSLL")), .2)])

    # IBS/CBS
    # a DPS pode ter IBS/CBS declarado sem o portal devolver o grupo calculado
    ib = n.inf.find("n:IBSCBS", NS)
    ib = ib if ib is not None else n.dps.find("n:IBSCBS", NS)
    p.titulo_bloco("Tributação IBS / CBS")
    if ib is None:
        p.aviso("NFS-e SEM DESTAQUE DE IBS/CBS")
    else:
        # leiaute 1.02: CST e cClassTrib direto em trib; notas antigas (1.01) trazem em trib/gIBSCBS
        g = "n:IBSCBS/n:valores/n:trib"
        cst = n.d(g + "/n:CST") or n.d(g + "/n:gIBSCBS/n:CST")
        classe = n.d(g + "/n:cClassTrib") or n.d(g + "/n:gIBSCBS/n:cClassTrib")
        p.campos([("Indicador da operação", n.d("n:IBSCBS/n:cIndOp"), .2), ("CST", cst, .15),
                  ("Classificação tributária", classe, .2),
                  ("Local de incidência", n.v("n:IBSCBS/n:xLocalidadeIncid"), .25),
                  ("Base de cálculo", moeda(n.v("n:IBSCBS/n:valores/n:vBC")), .2)])
        p.campos([("Alíquota IBS UF", pct(n.v("n:IBSCBS/n:valores/n:uf/n:pAliqEfetUF")), .2),
                  ("Alíquota IBS Mun.", pct(n.v("n:IBSCBS/n:valores/n:mun/n:pAliqEfetMun")), .2),
                  ("Alíquota CBS", pct(n.v("n:IBSCBS/n:valores/n:fed/n:pAliqEfetCBS")), .2),
                  ("Valor do IBS", moeda(n.v("n:IBSCBS/n:totCIBS/n:gIBS/n:vIBSTot")), .2),
                  ("Valor da CBS", moeda(n.v("n:IBSCBS/n:totCIBS/n:gCBS/n:vCBS")), .2)])

    # Valor total
    p.titulo_bloco("Valor total da NFS-e")
    v_liq = n.v("n:valores/n:vLiq")
    v_tot = n.v("n:IBSCBS/n:totCIBS/n:vTotNF") or v_liq
    topo_tot = p.y
    c.setFillColor(CINZA)
    c.rect(MARGEM + LARG * .75, topo_tot - 6.6 * mm, LARG * .25, 6.6 * mm, stroke=0, fill=1)
    c.setFillColor(colors.black)
    p.campos([("Valor do serviço", moeda(n.d("n:valores/n:vServPrest/n:vServ")), .25),
              ("Descontos / deduções", moeda(n.d("n:valores/n:vDescCondIncond/n:vDescIncond")), .25),
              ("Valor líquido da NFS-e", moeda(v_liq), .25),
              ("Valor líquido da NFS-e + IBS/CBS", moeda(v_tot), .25)])
    p.linha()

    # Informações complementares
    p.titulo_bloco("Informações complementares")
    p_sn = n.d("n:valores/n:trib/n:totTrib/n:pTotTribSN")
    p.campos([("Totais aproximados dos tributos", f"Simples Nacional: {pct(p_sn)}" if p_sn else "-", 1)])
    p.texto_longo("Outras informações", n.v("n:xOutInf"), 10)

    # Borda e marca d'água
    c.setLineWidth(1)
    c.rect(MARGEM, p.y, LARG, T - MARGEM - p.y)
    if situacao:
        c.saveState()
        c.setFillColor(colors.Color(0.65, 0.65, 0.65, alpha=0.5))
        c.setFont(FONTE_B, 72)
        c.translate(L / 2, T / 2)
        c.rotate(35)
        c.drawCentredString(0, 0, "CANCELADA" if situacao == "cancelada" else "SUBSTITUÍDA")
        c.restoreState()
    c.showPage()
    c.save()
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
