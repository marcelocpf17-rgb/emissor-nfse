"""
Nota automática, no dia do recebimento ou no dia da venda (padrão da empresa, que cada venda pode mudar).

- "recebimento": quando o banco confirma o pagamento (boleto, ou entrada do extrato ligada à venda).
- "venda": quando a venda é registrada, sem esperar o pagamento.
- Nos dois casos o serviço precisa estar prestado. A NFS-e documenta o serviço e é emitida "por ocasião da prestação"
  (DF: Decreto 43.982/2022, art. 3º), então venda ou pagamento sem serviço não gera nota.

- Nasce desligada. Quem liga é uma pessoa que pode emitir, e a escolha só vale no ambiente em que foi feita: ligar nos
  testes não libera a produção.
- Nada é retroativo: a venda entra na fila só quando a última condição se cumpre com a opção ligada.
- O que pede uma decisão (informação fiscal faltando, valor pago diferente do da venda, nota anterior cancelada) não é
  decidido aqui: fica avisado na venda para a pessoa emitir.
- Serviço prestado sem pagamento continua com a nota devida; quem avisa disso é o financeiro.
"""
from __future__ import annotations

import logging

from sqlalchemy import func, select

from . import emissao as E
from . import models as m
from . import operacoes as O
from . import planos as L
from .pendencias import hoje

log = logging.getLogger("drux.nota_automatica")


def ligada(e: m.Empresa) -> bool:
    return (bool(e.nota_automatica_por) and e.nota_automatica_ambiente == e.ambiente
            and L.tem(e, "notas") and L.tem(e, "financeiro"))


def quando(e: m.Empresa, v: m.Venda | None = None) -> str:
    return (v.nota_quando if v else None) or e.nota_automatica_quando or "recebimento"


def ligar(ctx: O.Contexto, sim: bool, momento: str = "recebimento"):
    O.exigir(ctx, "empresa")
    O.exigir(ctx, "emitir")
    e = ctx.empresa
    if sim:
        L.exigir(e, "notas")
    if sim and e.ambiente == "producao" and not E.producao_liberada(e):
        raise E.ErroEmissao(["A emissão em produção ainda não foi liberada para esta empresa."])
    e.nota_automatica_por, e.nota_automatica_ambiente = (ctx.usuario.id, e.ambiente) if sim else (None, None)
    e.nota_automatica_quando = momento
    E.registrar(ctx.db, "nota_automatica_ligada" if sim else "nota_automatica_desligada", e.id, ctx.usuario.id, ctx.ip,
                f"ambiente={e.ambiente} quando={momento}")
    ctx.db.commit()


def _pago_no_banco(db, v: m.Venda) -> bool:
    """Baixa digitada à mão não vale aqui: ela também serve para registrar vendas antigas."""
    return bool(v.recebido_em and (
        db.scalar(select(m.Boleto.id).where(m.Boleto.venda_id == v.id, m.Boleto.situacao == "RECEBIDO"))
        or db.scalar(select(m.Movimento.id).where(m.Movimento.venda_id == v.id, m.Movimento.deu_baixa.is_(True)))))


def _cumpriu(db, v: m.Venda) -> bool:
    e = db.get(m.Empresa, v.empresa_id)
    if v.cancelada_em or not L.cobra_nota(e, v.prestado_em):
        return False
    momento = quando(e, v)
    return momento == "venda" or (momento == "recebimento" and _pago_no_banco(db, v))


def agendar(db, v: m.Venda):
    """Chamada quando o pagamento é confirmado ou quando mudam a data do serviço ou o momento da nota. A emissão acontece na próxima rodada."""
    db.flush()
    v.nota_auto = v.nota_auto_erro = None
    if ligada(db.get(m.Empresa, v.empresa_id)) and _cumpriu(db, v):
        v.nota_auto = "pendente"


def _emitir(db, v: m.Venda):
    e = db.get(m.Empresa, v.empresa_id)
    u = db.get(m.Usuario, e.nota_automatica_por)
    vinculo = u and O.vinculo(db, u, e.id)
    if not vinculo:
        raise E.ErroEmissao(["Quem ligou a nota automática não tem mais acesso à empresa. Ligue de novo em Minha empresa."])
    if quando(e, v) == "venda" and f"{v.prestado_em:%Y-%m}" != f"{hoje():%Y-%m}":
        raise E.ErroEmissao(["O serviço é de outro mês. Confira se ele já não tem nota antes de emitir."])
    if quando(e, v) == "recebimento" and v.valor_recebido != v.valor:
        raise E.ErroEmissao(["O valor pago é diferente do valor da venda. Confira o valor da nota antes de emitir."])
    if db.scalar(select(m.Nota.id).where(m.Nota.venda_id == v.id, m.Nota.ambiente == e.ambiente,
                                         m.Nota.situacao == "cancelada").limit(1)):
        raise E.ErroEmissao(["Esta venda já teve uma nota cancelada."])
    ctx = O.Contexto(db=db, empresa=e, usuario=u, perfil=vinculo.perfil, origem="automatica")
    if O.nota_da_venda(ctx, v.id):
        return
    O.emitir(ctx, O.Pedido(cliente_id=v.cliente_id, servico_id=v.servico_id, valor=v.valor, descricao=v.descricao,
                           venda_id=v.id))


def rodada(db) -> int:
    """Emite as notas da fila. Devolve quantas vendas foram resolvidas."""
    n = 0
    for id_ in db.scalars(select(m.Venda.id).where(m.Venda.nota_auto == "pendente").order_by(m.Venda.id)).all():
        v = db.get(m.Venda, id_)
        db.refresh(v)
        if not ligada(db.get(m.Empresa, v.empresa_id)) or not _cumpriu(db, v):
            v.nota_auto = None          # desligada, ou a data do serviço foi desfeita, antes da emissão
            db.commit()
            continue
        try:
            _emitir(db, v)
            situacao, erro = "feita", None
            n += 1
        except E.ErroEmissao as ex:
            situacao, erro = "erro", " ".join(ex.mensagens)[:500]
        except Exception:
            log.exception("nota automática da venda %s falhou", id_)
            situacao, erro = "erro", "Não foi possível emitir a nota automaticamente. Emita por aqui."
        db.rollback()
        v = db.get(m.Venda, id_)
        v.nota_auto, v.nota_auto_erro = situacao, erro
        db.commit()
    return n


def alertas(db, e: m.Empresa) -> list[str]:
    if not (L.tem(e, "notas") and L.tem(e, "financeiro")):
        return []
    V, N = m.Venda, m.Nota
    com_nota = select(N.id).where(N.venda_id == V.id, N.ambiente == e.ambiente,
                                  N.situacao.not_in(("cancelada", "substituida"))).exists()
    paradas = db.scalar(select(func.count()).select_from(V).where(
        V.empresa_id == e.id, V.nota_auto == "erro", V.cancelada_em.is_(None), ~com_nota))
    recusadas = db.scalar(select(func.count()).select_from(N).where(
        N.empresa_id == e.id, N.ambiente == e.ambiente, N.origem == "automatica", N.situacao == "rejeitada"))
    return ([f"{paradas} nota(s) automática(s) não saíram e dependem de você. Veja em Vendas."] if paradas else []) + (
        [f"{recusadas} nota(s) automática(s) recusada(s) pelo portal. Corrija em Minhas notas."] if recusadas else [])
