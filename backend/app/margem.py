"""
Valor mínimo de venda e margem: quanto cobrar para pagar o custo e o imposto e ainda ter lucro.

É conta gerencial. O imposto é uma estimativa sobre o preço, que um contador habilitado deve confirmar, e o custo
da venda não é despesa do Financeiro (a compra de créditos já entra lá quando é paga).
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, ROUND_UP, Decimal

from sqlalchemy import select, update

from . import emissao as E
from . import models as m
from . import operacoes as O

ZERO, CEM, CENTAVO = Decimal("0.00"), Decimal(100), Decimal("0.01")


def imposto(e: m.Empresa) -> Decimal:
    """Percentual estimado sobre o preço: o informado ou, sem ele, a carga do Simples do cadastro."""
    return e.imposto_estimado if e.imposto_estimado is not None else e.p_tot_trib_sn or ZERO


def imposto_de(e: m.Empresa, valor: Decimal) -> Decimal:
    return (valor * imposto(e) / CEM).quantize(CENTAVO, ROUND_HALF_UP)


def minimo(e: m.Empresa, custo: Decimal | None) -> Decimal | None:
    """Menor preço que cobre custo, imposto e a margem definida (sem margem definida, só empata)."""
    if custo is None:
        return None
    alvo, livre = custo, 1 - imposto(e) / CEM
    if e.margem_tipo == "percentual":
        livre -= (e.margem_minima or ZERO) / CEM
    elif e.margem_tipo == "reais":
        alvo += e.margem_minima or ZERO
    return (alvo / livre).quantize(CENTAVO, ROUND_UP) if livre > 0 else None


def sobra(e: m.Empresa, valor: Decimal, custo: Decimal | None) -> Decimal | None:
    return None if custo is None else valor - custo - imposto_de(e, valor)


def configuracao(e: m.Empresa) -> dict:
    return {"tipo": e.margem_tipo, "margem": str(e.margem_minima) if e.margem_minima is not None else None,
            "imposto": str(imposto(e)), "imposto_do_cadastro": e.imposto_estimado is None}


def configurar(ctx: O.Contexto, tipo: str, margem: Decimal, percentual: Decimal):
    O.exigir(ctx, "financeiro")
    if percentual + (margem if tipo == "percentual" else ZERO) >= CEM:
        raise E.ErroEmissao(["A margem e o imposto somados precisam ficar abaixo de 100% do preço."])
    e = ctx.empresa
    e.margem_tipo, e.margem_minima, e.imposto_estimado = tipo, margem, percentual
    ctx.db.commit()


def completar_vendas(db, s: m.Servico) -> int:
    """Leva o custo do serviço às vendas dele que ainda não têm custo; as que já têm não mudam."""
    if s.custo is None:
        return 0
    return db.execute(update(m.Venda).where(m.Venda.empresa_id == s.empresa_id, m.Venda.servico_id == s.id,
                                            m.Venda.custo.is_(None)).values(custo=s.custo)).rowcount


def do_mes(ctx: O.Contexto, ini, fim) -> dict:
    """Margem das vendas recebidas no período. As sem custo ficam fora da conta e só são contadas."""
    O.exigir(ctx, "ver_financeiro")
    V, e = m.Venda, ctx.empresa
    linhas = ctx.db.execute(select(V.valor_recebido, V.custo).where(
        V.empresa_id == e.id, V.recebido_em.between(ini, fim))).all()
    com = [(v, c) for v, c in linhas if c is not None]
    receita, custo = sum((v for v, _ in com), ZERO), sum((c for _, c in com), ZERO)
    tributo = sum((imposto_de(e, v) for v, _ in com), ZERO)
    return {"vendas": len(com), "sem_custo": len(linhas) - len(com), "receita": str(receita), "custo": str(custo),
            "imposto": str(tributo), "sobra": str(receita - custo - tributo)}
