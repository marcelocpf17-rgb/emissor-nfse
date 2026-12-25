"""
Nota automática: emite a nota da venda quando o banco confirmou o boleto E o serviço foi prestado.

- Nasce desligada. Quem liga é uma pessoa que pode emitir, e a escolha só vale no ambiente em que foi feita: ligar nos
  testes não libera a produção.
- Nada é retroativo: a venda entra na fila só quando a segunda condição se cumpre com a opção ligada.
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

log = logging.getLogger("drux.nota_automatica")


def ligada(e: m.Empresa) -> bool:
    return bool(e.nota_automatica_por) and e.nota_automatica_ambiente == e.ambiente


def ligar(ctx: O.Contexto, sim: bool):
    O.exigir(ctx, "empresa")
    O.exigir(ctx, "emitir")
    e = ctx.empresa
    if sim and e.ambiente == "producao" and not E.producao_liberada(e):
        raise E.ErroEmissao(["A emissão em produção ainda não foi liberada para esta empresa."])
    e.nota_automatica_por, e.nota_automatica_ambiente = (ctx.usuario.id, e.ambiente) if sim else (None, None)
    E.registrar(ctx.db, "nota_automatica_ligada" if sim else "nota_automatica_desligada", e.id, ctx.usuario.id, ctx.ip,
                f"ambiente={e.ambiente}")
    ctx.db.commit()


def _cumpriu(db, v: m.Venda) -> bool:
    return bool(v.prestado_em and v.recebido_em and not v.cancelada_em and db.scalar(
        select(m.Boleto.id).where(m.Boleto.venda_id == v.id, m.Boleto.situacao == "RECEBIDO")))


def agendar(db, v: m.Venda):
    """Chamada quando o boleto é pago ou a data do serviço muda. A emissão acontece na próxima rodada."""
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
    if v.valor_recebido != v.valor:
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
    V, N = m.Venda, m.Nota
    com_nota = select(N.id).where(N.venda_id == V.id, N.ambiente == e.ambiente,
                                  N.situacao.not_in(("cancelada", "substituida"))).exists()
    paradas = db.scalar(select(func.count()).select_from(V).where(
        V.empresa_id == e.id, V.nota_auto == "erro", V.cancelada_em.is_(None), ~com_nota))
    recusadas = db.scalar(select(func.count()).select_from(N).where(
        N.empresa_id == e.id, N.ambiente == e.ambiente, N.origem == "automatica", N.situacao == "rejeitada"))
    return ([f"{paradas} nota(s) automática(s) não saíram e dependem de você. Veja em Vendas."] if paradas else []) + (
        [f"{recusadas} nota(s) automática(s) recusada(s) pelo portal. Corrija em Minhas notas."] if recusadas else [])
