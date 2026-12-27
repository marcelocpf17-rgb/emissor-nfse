"""Relatórios em PDF para controle da empresa. Não são documentos fiscais."""
from __future__ import annotations

import io
from decimal import Decimal
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from . import models as m
from .motor.danfse import doc, moeda
from .pendencias import hoje

CINZA, LINHA, VERDE = colors.HexColor("#64748b"), colors.HexColor("#e2e8f0"), colors.HexColor("#ecfdf5")
TEXTO = ParagraphStyle("texto", fontName="Helvetica", fontSize=8.5, leading=11)
FORTE = ParagraphStyle("forte", TEXTO, fontName="Helvetica-Bold")
DIREITA = ParagraphStyle("direita", TEXTO, alignment=2)
TOTAL = ParagraphStyle("total", FORTE, alignment=2, fontSize=10)
TITULO = ParagraphStyle("titulo", fontName="Helvetica-Bold", fontSize=15, leading=20)
SUB = ParagraphStyle("sub", TEXTO, textColor=CINZA)


def _pagamento(v: m.Venda) -> str:
    if v.recebido_em:
        return f"Recebida em {v.recebido_em:%d/%m/%Y}"
    return f"{'Vencida' if v.vencimento < hoje() else 'Vence'} em {v.vencimento:%d/%m/%Y}"


def notas_a_emitir(e: m.Empresa, vendas: list[m.Venda], busca: str = "") -> bytes:
    def p(texto, estilo=TEXTO):
        return Paragraph(escape(texto), estilo)

    linhas = [[p("Prestado em", FORTE), p("Cliente", FORTE), p("Serviço", FORTE), p("Pagamento", FORTE),
               p("Valor", ParagraphStyle("valor", FORTE, alignment=2))]]
    for v in vendas:
        pedido = f"<br/><font color='#64748b'>Pedido {escape(v.numero_pedido)}</font>" if v.numero_pedido else ""
        linhas.append([p(f"{v.prestado_em:%d/%m/%Y}"),
                       Paragraph(f"{escape(v.cliente.nome)}<br/><font color='#64748b'>{escape(doc(v.cliente.documento or ''))}</font>", TEXTO),
                       Paragraph(escape(v.servico.nome) + pedido, TEXTO), p(_pagamento(v)), p(moeda(v.valor), DIREITA)])
    n = len(vendas)
    linhas.append([p(f"Total: {n} {'venda' if n == 1 else 'vendas'}", FORTE), "", "",
                   p(moeda(sum((v.valor for v in vendas), Decimal("0.00"))), TOTAL), ""])
    tabela = Table(linhas, colWidths=(62, 172, 126, 82, 81), repeatRows=1)
    tabela.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -2), 0.5, LINHA),
        ("LINEBELOW", (0, 0), (-1, 0), 1, CINZA), ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5), ("SPAN", (0, -1), (2, -1)), ("SPAN", (3, -1), (4, -1)),
        ("BACKGROUND", (0, -1), (-1, -1), VERDE), ("VALIGN", (0, -1), (-1, -1), "MIDDLE"),
        ("NOSPLIT", (0, -2), (-1, -1))]))

    def rodape(c, d):
        c.setFont("Helvetica", 7.5)
        c.setFillColor(CINZA)
        c.drawString(36, 24, "Controle interno gerado pelo Drux. Não é documento fiscal.")
        c.drawRightString(A4[0] - 36, 24, f"Página {d.page}")

    saida = io.BytesIO()
    SimpleDocTemplate(saida, pagesize=A4, leftMargin=36, rightMargin=36, topMargin=36, bottomMargin=44,
                      title="Notas ainda não emitidas", author="Drux").build([
        p("Notas ainda não emitidas", TITULO), p(f"{e.razao_social} · CNPJ {doc(e.cnpj)}", SUB),
        p(f"Serviços já prestados e sem nota em {hoje():%d/%m/%Y}." + (f" Busca: {busca}." if busca else "")
          + (" Ambiente de testes." if e.ambiente == "restrita" else ""), SUB),
        Spacer(1, 12), tabela], onFirstPage=rodape, onLaterPages=rodape)
    return saida.getvalue()
