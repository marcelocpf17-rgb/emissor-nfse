"""
Financeiro: vendas, recebimentos, despesas e o resumo do mês (visão de caixa).

É controle gerencial e não substitui a contabilidade. Imposto não se calcula aqui: no Simples, a partir de
01/01/2027 a receita conta na emissão da nota, e não no recebimento (Resoluções CGSN 190 e 196/2026).
"""
from __future__ import annotations

import calendar
import datetime as dt
from collections import defaultdict
from decimal import Decimal

from sqlalchemy import or_, select

from . import emissao as E
from . import margem as G
from . import models as m
from . import operacoes as O
from .pendencias import hoje

ZERO = Decimal("0.00")
VALE_COMO_NOTA = ("autorizada", "enviando", "pendente")


def periodo(mes: str) -> tuple[dt.date, dt.date]:
    ano, n = (int(x) for x in mes.split("-"))
    return dt.date(ano, n, 1), dt.date(ano, n, calendar.monthrange(ano, n)[1])


def somar_meses(d: dt.date, n: int) -> dt.date:
    """Mesmo dia, n meses depois (dia 31 vira o último dia dos meses mais curtos)."""
    ano, mes = divmod(d.year * 12 + d.month - 1 + n, 12)
    return dt.date(ano, mes + 1, min(d.day, calendar.monthrange(ano, mes + 1)[1]))


def nao_futura(d: dt.date | None, oque: str):
    if d and d > hoje():
        raise E.ErroEmissao([f"A data {oque} não pode ser no futuro."])


# ------------------------------------------------------------------ vendas
def sem_nota(e: m.Empresa) -> tuple:
    """Condições das vendas com a nota devida: serviço prestado e nenhuma nota valendo no ambiente em uso."""
    com_nota = select(m.Nota.id).where(m.Nota.venda_id == m.Venda.id, m.Nota.ambiente == e.ambiente,
                                       m.Nota.situacao.in_(VALE_COMO_NOTA)).exists()
    return (m.Venda.empresa_id == e.id, m.Venda.cancelada_em.is_(None), m.Venda.prestado_em.is_not(None),
            m.Venda.nota_externa.is_(None), ~com_nota)


def venda_da_empresa(ctx: O.Contexto, id_: int) -> m.Venda:
    v = O._do_tenant(ctx, m.Venda, id_)
    if v.excluida_em:
        raise O.ErroNaoEncontrado(["Esta venda foi excluída."])
    return v


def texto(v: Decimal | None) -> str | None:
    return None if v is None else str(v)


def saida(e: m.Empresa, v: m.Venda, nota: m.Nota | None, banco: str | None = None) -> dict:
    pagamento = ("cancelada" if v.cancelada_em else "recebida" if v.recebido_em
                 else "vencida" if v.vencimento < hoje() else "a_receber")
    return {"id": v.id, "cliente_id": v.cliente_id, "cliente": v.cliente.nome, "servico_id": v.servico_id,
            "servico": v.servico.nome, "numero_pedido": v.numero_pedido, "descricao": v.descricao,
            "valor": str(v.valor), "data": v.data.isoformat(), "vencimento": v.vencimento.isoformat(),
            "prestado_em": v.prestado_em.isoformat() if v.prestado_em else None,
            "recebido_em": v.recebido_em.isoformat() if v.recebido_em else None,
            "valor_recebido": str(v.valor_recebido) if v.valor_recebido is not None else None,
            "custo": texto(v.custo),
            "valor_minimo": texto(G.minimo(e, v.custo)),
            "sobra": None if v.cancelada_em else texto(G.sobra(e, v.valor_recebido if v.recebido_em else v.valor, v.custo)),
            "observacao": v.observacao, "pagamento": pagamento, "confirmada_por": banco,
            "nota_quando": v.nota_quando, "corrige_id": v.corrige_id,
            "nota_auto": None if nota else v.nota_auto, "nota_auto_erro": None if nota else v.nota_auto_erro,
            "nota_externa": {"numero": v.nota_externa, "em": v.nota_externa_em.isoformat() if v.nota_externa_em else None}
            if v.nota_externa else None,
            "nota_devida": bool(v.prestado_em and not v.cancelada_em and not v.nota_externa
                                and not (nota and nota.situacao in VALE_COMO_NOTA)),
            "nota": {"id": nota.id, "situacao": nota.situacao, "numero_nfse": nota.numero_nfse,
                     "valor": str(nota.valor)} if nota else None}


def uma(ctx: O.Contexto, v: m.Venda) -> dict:
    return saida(ctx.empresa, v, O.nota_da_venda(ctx, v.id), confirmadas_no_banco(ctx.db, [v.id]).get(v.id)) | {
        "recebimento_em": ctx.db.scalar(select(m.Venda.id).where(m.Venda.corrige_id == v.id, m.Venda.excluida_em.is_(None)))}


def notas_das_vendas(db, e: m.Empresa, ids: list[int]) -> dict[int, m.Nota]:
    """A nota que vale para cada venda no ambiente em uso."""
    return {n.venda_id: n for n in db.scalars(select(m.Nota).where(
        m.Nota.empresa_id == e.id, m.Nota.venda_id.in_(ids), m.Nota.ambiente == e.ambiente,
        m.Nota.situacao.not_in(("cancelada", "substituida"))).order_by(m.Nota.id))}


def situacao_da_nota(v: m.Venda, n: m.Nota | None) -> dict:
    """O que mostrar ao lado do dinheiro: a nota, ou por que ela ainda não existe."""
    if not n and v.nota_externa:
        return {"id": None, "numero_nfse": v.nota_externa, "situacao": "nota_externa"}
    return {"id": n.id if n else None, "numero_nfse": n.numero_nfse if n else None,
            "situacao": n.situacao if n else "nota_devida" if v.prestado_em else "aguarda_servico"}


def confirmadas_no_banco(db, ids: list[int]) -> dict[int, str]:
    """Vendas cujo recebimento o banco confirmou, e por onde: "boleto" (definitivo) ou "extrato" (dá para desvincular)."""
    M, B = m.Movimento, m.Boleto
    pelo_extrato = dict.fromkeys(db.scalars(select(M.venda_id).where(M.venda_id.in_(ids))), "extrato")
    return pelo_extrato | dict.fromkeys(db.scalars(
        select(B.venda_id).where(B.venda_id.in_(ids), B.situacao == "RECEBIDO")), "boleto")


def _como_liberar(por: str) -> str:
    return ("O pagamento veio do boleto: para corrigir, passe o recebimento para outra venda." if por == "boleto"
            else "Para mudar, desfaça antes o recebimento da venda.")


# situações em que o cliente ainda pode pagar o boleto
BOLETO_ABERTO = ("CONFIRMANDO", "EM_PROCESSAMENTO", "A_RECEBER", "ATRASADO", "PROTESTO")


def boleto_aberto(db, v: m.Venda) -> m.Boleto | None:
    """O boleto que ainda pode ser pago. Sem conexão com o banco não há como conferir, então ele não trava nada."""
    if not v.id or not db.scalar(select(m.ConexaoInter.id).where(m.ConexaoInter.empresa_id == v.empresa_id)):
        return None
    return db.scalar(select(m.Boleto).where(m.Boleto.venda_id == v.id, m.Boleto.situacao.in_(BOLETO_ABERTO)))


def _exigir_sem_boleto(db, v: m.Venda, oque: str):
    if boleto_aberto(db, v):
        raise E.ErroEmissao([f"Esta venda tem boleto em aberto, que ainda pode ser pago. Cancele o boleto antes de {oque}."])


def soltar_movimento(db, coluna, id_: int):
    """A venda ou o lançamento deixou de estar pago: a linha do extrato volta a ficar sem identificação."""
    for x in db.scalars(select(m.Movimento).where(coluna == id_)):
        x.venda_id = x.lancamento_id = x.valor_antes = None
        x.deu_baixa = x.criou_lancamento = False


def _filtrar_vendas(ctx: O.Contexto, situacao: str, busca: str):
    """A consulta de cada aba de Vendas. A lista, os totais e o relatório usam a mesma, para a soma sempre bater."""
    V, e = m.Venda, ctx.empresa
    q = select(V).join(V.cliente).where(V.empresa_id == e.id, V.excluida_em.is_(None))
    aberta = (V.cancelada_em.is_(None), V.recebido_em.is_(None))
    if situacao == "a_receber":
        q = q.where(*aberta)
    elif situacao == "vencidas":
        q = q.where(*aberta, V.vencimento < hoje())
    elif situacao == "recebidas":
        q = q.where(V.recebido_em.is_not(None))
    elif situacao == "nota_devida":
        q = q.where(*sem_nota(e))
    if busca.strip():
        b = f"%{busca.strip()}%"
        q = q.where(or_(m.Cliente.nome.ilike(b), V.descricao.ilike(b), V.numero_pedido.ilike(b)))
    return q


def listar_vendas(ctx: O.Contexto, situacao: str = "todas", busca: str = "") -> list[dict]:
    O.exigir(ctx, "ver")
    V, e = m.Venda, ctx.empresa
    vendas = ctx.db.scalars(_filtrar_vendas(ctx, situacao, busca).order_by(V.data.desc(), V.id.desc()).limit(500)).all()
    notas = notas_das_vendas(ctx.db, e, [v.id for v in vendas])
    banco = confirmadas_no_banco(ctx.db, [v.id for v in vendas])
    return [saida(ctx.empresa, v, notas.get(v.id), banco.get(v.id)) for v in vendas]


def totais_das_vendas(ctx: O.Contexto, situacao: str = "todas", busca: str = "") -> dict:
    """
    A soma da aba inteira, mesmo quando a lista mostra só as 500 mais recentes. Canceladas não entram. Em "recebidas" o
    total é o que entrou de fato, que pode diferir do valor vendido por juros, desconto ou imposto retido.
    """
    O.exigir(ctx, "ver")
    V = m.Venda
    linhas = ctx.db.execute(_filtrar_vendas(ctx, situacao, busca).with_only_columns(
        V.valor, V.valor_recebido, V.recebido_em, V.vencimento, V.cancelada_em)).all()
    validas = [x for x in linhas if not x.cancelada_em]
    abertas = [x for x in validas if not x.recebido_em]
    vencidas = [x for x in abertas if x.vencimento < hoje()]
    vendido = sum((x.valor for x in validas), ZERO)
    recebido = sum((x.valor if x.valor_recebido is None else x.valor_recebido for x in validas if x.recebido_em), ZERO)
    return {"situacao": situacao, "quantidade": len(validas), "canceladas": len(linhas) - len(validas),
            "total": str(recebido if situacao == "recebidas" else vendido), "vendido": str(vendido),
            "recebido": str(recebido), "recebidas": len(validas) - len(abertas),
            "a_receber": str(sum((x.valor for x in abertas), ZERO)), "abertas": len(abertas),
            "vencido": str(sum((x.valor for x in vencidas), ZERO)), "vencidas": len(vencidas)}


def relatorio_nota_devida(ctx: O.Contexto, busca: str = "") -> bytes:
    """PDF com todas as vendas de serviço prestado e nota ainda não emitida, da mais antiga para a mais nova."""
    from .relatorio import notas_a_emitir
    O.exigir(ctx, "ver")
    V = m.Venda
    vendas = ctx.db.scalars(_filtrar_vendas(ctx, "nota_devida", busca).order_by(V.prestado_em, V.id)).all()
    return notas_a_emitir(ctx.empresa, vendas, busca.strip())


def salvar_venda(ctx: O.Contexto, dados: dict, v: m.Venda | None = None, gravar: bool = True) -> m.Venda:
    O.exigir(ctx, "vender")
    cli = O._do_tenant(ctx, m.Cliente, dados["cliente_id"])
    srv = O._do_tenant(ctx, m.Servico, dados["servico_id"])
    if v is None and not (cli.ativo and srv.ativo):
        raise E.ErroEmissao(["O cliente ou o serviço escolhido foi removido do cadastro."])
    nao_futura(dados["prestado_em"], "do serviço")
    if v is None:
        v = m.Venda(empresa_id=ctx.empresa.id, criado_por=ctx.usuario.id, custo=srv.custo)
        ctx.db.add(v)
    else:
        if v.cancelada_em:
            raise E.ErroEmissao(["Venda cancelada não pode ser alterada."])
        nota = O.nota_da_venda(ctx, v.id)
        if nota and nota.situacao != "rejeitada" and any(
                getattr(v, c) != dados[c] for c in ("cliente_id", "servico_id", "valor", "prestado_em")
                ) or nota and nota.situacao != "rejeitada" and v.descricao != dados.get("descricao", v.descricao):
            raise E.ErroEmissao(["Esta venda já tem nota: cliente, serviço, descrição, valor e data do serviço não mudam mais. "
                                 "Para corrigir, cancele ou substitua a nota em Minhas notas."])
        if any(getattr(v, c) != dados.get(c, getattr(v, c)) for c in ("cliente_id", "valor", "vencimento")):
            _exigir_sem_boleto(ctx.db, v, "mudar o cliente, o valor ou o vencimento")
            por = confirmadas_no_banco(ctx.db, [v.id]).get(v.id)
            if por:
                raise E.ErroEmissao(["O banco confirmou o recebimento desta venda, então cliente, valor e vencimento "
                                     f"estão travados. {_como_liberar(por)}"])
    mudou_servico = any(getattr(v, c) != dados.get(c, getattr(v, c)) for c in ("prestado_em", "nota_quando"))
    for c, x in dados.items():
        setattr(v, c, x)
    if mudou_servico:
        from .nota_automatica import agendar
        agendar(ctx.db, v)
    if gravar:
        ctx.db.commit()
    return v


def marcar_prestado(ctx: O.Contexto, v: m.Venda, data: dt.date | None) -> m.Venda:
    return salvar_venda(ctx, {c: getattr(v, c) for c in ("cliente_id", "servico_id", "valor")}
                        | {"prestado_em": data}, v)


def receber(ctx: O.Contexto, v: m.Venda, data: dt.date | None, valor: Decimal | None = None) -> m.Venda:
    """Dá baixa no recebimento; data vazia desfaz a baixa."""
    O.exigir(ctx, "financeiro")
    if v.cancelada_em:
        raise E.ErroEmissao(["Venda cancelada não pode ser recebida."])
    nao_futura(data, "do recebimento")
    if data:
        _exigir_sem_boleto(ctx.db, v, "dar baixa por outro meio")
        por = confirmadas_no_banco(ctx.db, [v.id]).get(v.id)
        if v.recebido_em and por:
            raise E.ErroEmissao([f"O banco confirmou o recebimento desta venda. {_como_liberar(por)}"])
    elif ctx.db.scalar(select(m.Boleto.id).where(m.Boleto.venda_id == v.id, m.Boleto.situacao == "RECEBIDO")):
        raise E.ErroEmissao(["O banco confirmou o pagamento do boleto desta venda, então a baixa não pode ser desfeita."])
    else:
        soltar_movimento(ctx.db, m.Movimento.venda_id, v.id)
    v.recebido_em = data
    v.valor_recebido = (valor if valor is not None else v.valor) if data else None
    E.registrar(ctx.db, "venda_recebida" if data else "recebimento_desfeito", ctx.empresa.id, ctx.usuario.id, ctx.ip,
                f"venda={v.id}")
    ctx.db.commit()
    return v


def cancelar_venda(ctx: O.Contexto, v: m.Venda) -> m.Venda:
    O.exigir(ctx, "vender")
    if v.recebido_em:
        raise E.ErroEmissao(["Esta venda já foi recebida. Desfaça o recebimento antes de cancelar."])
    if O.nota_da_venda(ctx, v.id):
        raise E.ErroEmissao(["Esta venda tem nota. Cancele ou exclua a nota em Minhas notas antes de cancelar a venda."])
    _exigir_sem_boleto(ctx.db, v, "cancelar a venda")
    v.cancelada_em = v.cancelada_em or m.agora()
    ctx.db.commit()
    return v


def passar_recebimento(ctx: O.Contexto, v: m.Venda, dados: dict | None = None, destino: m.Venda | None = None) -> m.Venda:
    """
    Corrige uma venda que o banco já confirmou: o recebimento (boleto pago e linha do extrato) passa para uma venda nova,
    com os `dados` certos, ou para uma venda em aberto (`destino`), e a venda errada fica cancelada. Tudo de uma vez, para
    o dinheiro nunca sair dos totais nem contar em dobro. Só sem nota valendo: assim o mesmo serviço não fica com duas.
    """
    from .banco import _trava
    O.exigir(ctx, "vender")
    O.exigir(ctx, "financeiro")
    db = ctx.db
    with _trava:
        db.refresh(v)
        if v.cancelada_em:
            raise E.ErroEmissao(["Venda cancelada não tem recebimento para passar."])
        if not v.recebido_em or not confirmadas_no_banco(db, [v.id]):
            raise E.ErroEmissao(["O banco não confirmou o recebimento desta venda. Corrija a própria venda em Editar."])
        nota = O.nota_da_venda(ctx, v.id) or db.scalar(select(m.Nota).where(
            m.Nota.venda_id == v.id, m.Nota.ambiente == "producao",
            m.Nota.situacao.not_in(("cancelada", "substituida"))).limit(1))
        if nota:
            raise E.ErroEmissao(["Esta venda ainda tem nota. Resolva antes a nota em Minhas notas: a autorizada se cancela, "
                                 "e a recusada ou não enviada se exclui."])
        if v.nota_externa:
            raise E.ErroEmissao([f"Esta venda já tem a nota nº {v.nota_externa}, emitida fora do Drux. Desvincule o "
                                 "recebimento e ligue-o à venda certa no extrato."])
        if v.nota_auto == "pendente":
            raise E.ErroEmissao(["A nota automática desta venda sai em cerca de um minuto. Para impedir, desfaça antes a data "
                                 "do serviço."])
        _exigir_sem_boleto(db, v, "passar o recebimento")
        if destino is None:
            # quem corrige emite a nota nova: ela não sai sozinha
            destino = salvar_venda(ctx, {**dados, "vencimento": v.vencimento, "nota_quando": "manual"}, gravar=False)
        else:
            db.refresh(destino)
            if destino.id == v.id or destino.cancelada_em or destino.recebido_em:
                raise E.ErroEmissao(["Escolha outra venda, que ainda esteja a receber."])
            _exigir_sem_boleto(db, destino, "receber o pagamento de outra venda")
        db.flush()
        for tabela, cond in ((m.Boleto, m.Boleto.situacao == "RECEBIDO"), (m.Movimento, True)):
            for x in db.scalars(select(tabela).where(tabela.venda_id == v.id, cond)):
                x.venda_id = destino.id
        destino.recebido_em, destino.valor_recebido, destino.corrige_id = v.recebido_em, v.valor_recebido, v.id
        v.recebido_em = v.valor_recebido = v.nota_auto = v.nota_auto_erro = None
        v.cancelada_em = m.agora()
        E.registrar(db, "recebimento_passado", ctx.empresa.id, ctx.usuario.id, ctx.ip, f"de={v.id} para={destino.id}")
        db.commit()
    return destino


def excluir_venda(ctx: O.Contexto, v: m.Venda):
    """Tira a venda das telas e dos totais. Nota emitida, mesmo cancelada, e dinheiro confirmado pelo banco precisam da venda."""
    from .banco import _trava
    O.exigir(ctx, "vender")
    db = ctx.db
    with _trava:                    # nenhum boleto pode nascer nem ser pago no meio da exclusão
        db.refresh(v)
        if v.recebido_em:
            O.exigir(ctx, "financeiro")
        if O.nota_da_venda(ctx, v.id):
            raise E.ErroEmissao(["Esta venda tem nota, então não pode ser excluída. Se a nota foi recusada ou ainda não foi "
                                 "enviada, exclua-a antes em Minhas notas."])
        if db.scalar(select(m.Nota.id).where(m.Nota.venda_id == v.id, m.Nota.ambiente == "producao").limit(1)):
            raise E.ErroEmissao(["Esta venda já teve nota fiscal emitida, então não pode ser excluída, mesmo com a nota "
                                 "cancelada. Ela pode ficar como cancelada."])
        por = confirmadas_no_banco(db, [v.id]).get(v.id)
        if por == "boleto":
            raise E.ErroEmissao(["O banco confirmou o pagamento do boleto desta venda, então ela não pode ser excluída."])
        if por:
            raise E.ErroEmissao(["Esta venda está ligada ao extrato do banco. Desvincule antes de excluir."])
        # aqui vale mesmo sem conexão com o Inter: o boleto continua pagável no banco
        b = db.scalar(select(m.Boleto).where(m.Boleto.venda_id == v.id, m.Boleto.situacao.in_(BOLETO_ABERTO)))
        if b and b.cancelamento_em:
            raise E.ErroEmissao(["O banco ainda não confirmou o cancelamento do boleto. Tente excluir em alguns minutos."])
        if b:
            raise E.ErroEmissao(["Esta venda tem boleto em aberto, que ainda pode ser pago. Cancele o boleto antes de excluir."])
        E.registrar(db, "venda_excluida", ctx.empresa.id, ctx.usuario.id, ctx.ip,
                    f"venda={v.id} valor={v.valor} recebido_em={v.recebido_em} valor_recebido={v.valor_recebido}")
        # também cancelada e sem recebimento: assim ela sai de todos os totais, avisos e buscas
        v.excluida_em = m.agora()
        v.cancelada_em = v.cancelada_em or v.excluida_em
        v.recebido_em = v.valor_recebido = v.nota_auto = v.nota_auto_erro = None
        db.commit()


def notas_sem_venda(ctx: O.Contexto) -> list[m.Nota]:
    O.exigir(ctx, "ver")
    return list(ctx.db.scalars(select(m.Nota).where(
        m.Nota.empresa_id == ctx.empresa.id, m.Nota.ambiente == ctx.empresa.ambiente,
        m.Nota.situacao == "autorizada", m.Nota.venda_id.is_(None)).order_by(m.Nota.id.desc()).limit(200)))


def venda_da_nota(ctx: O.Contexto, nota: m.Nota, recebido_em: dt.date | None) -> m.Venda:
    """Traz para o financeiro uma nota emitida sem passar por Vendas."""
    O.exigir(ctx, "financeiro")
    O.conferir_ambiente(ctx, nota, "trazê-la para as vendas")
    if nota.situacao != "autorizada" or nota.venda_id:
        raise E.ErroEmissao(["Só notas autorizadas e ainda sem venda podem ser trazidas."])
    nao_futura(recebido_em, "do recebimento")
    v = m.Venda(empresa_id=ctx.empresa.id, cliente_id=nota.cliente_id, servico_id=nota.servico_id,
                custo=ctx.db.get(m.Servico, nota.servico_id).custo,
                descricao=nota.descricao, valor=nota.valor, data=nota.competencia, vencimento=nota.competencia,
                prestado_em=nota.competencia, recebido_em=recebido_em,
                valor_recebido=nota.valor if recebido_em else None, criado_por=ctx.usuario.id)
    ctx.db.add(v)
    ctx.db.flush()
    nota.venda_id = v.id
    ctx.db.commit()
    return v


# ------------------------------------------------------------------ despesas e outras receitas
def lancamento_da_empresa(ctx: O.Contexto, id_: int) -> m.Lancamento:
    return O._do_tenant(ctx, m.Lancamento, id_)


def lancamento_saida(x: m.Lancamento, no_extrato: bool = False) -> dict:
    return {"id": x.id, "tipo": x.tipo, "descricao": x.descricao, "categoria": x.categoria, "pessoa": x.pessoa,
            "valor": str(x.valor), "vencimento": x.vencimento.isoformat(),
            "pago_em": x.pago_em.isoformat() if x.pago_em else None, "observacao": x.observacao, "no_extrato": no_extrato,
            "situacao": "pago" if x.pago_em else "vencido" if x.vencimento < hoje() else "aberto"}


def listar_lancamentos(ctx: O.Contexto, mes: str) -> list[dict]:
    """Os que vencem ou foram pagos no mês; no mês atual, também os atrasados de meses anteriores."""
    O.exigir(ctx, "ver_financeiro")
    L, (ini, fim) = m.Lancamento, periodo(mes)
    cond = [L.vencimento.between(ini, fim), L.pago_em.between(ini, fim)]
    if ini <= hoje() <= fim:
        cond.append(L.pago_em.is_(None) & (L.vencimento < ini))
    q = select(L).where(L.empresa_id == ctx.empresa.id, or_(*cond)).order_by(L.vencimento, L.id)
    itens = ctx.db.scalars(q).all()
    ligados = set(ctx.db.scalars(select(m.Movimento.lancamento_id).where(
        m.Movimento.lancamento_id.in_([x.id for x in itens]))))
    return [lancamento_saida(x, x.id in ligados) for x in itens]


def salvar_lancamento(ctx: O.Contexto, dados: dict, x: m.Lancamento | None = None, repetir: int = 1) -> m.Lancamento:
    """repetir: cria a mesma conta nos meses seguintes (só a primeira pode nascer paga)."""
    O.exigir(ctx, "financeiro")
    nao_futura(dados["pago_em"], "do pagamento")
    if x is not None:
        if any(getattr(x, c) != dados[c] for c in ("tipo", "valor", "pago_em")) and _no_extrato(ctx.db, x):
            raise E.ErroEmissao(["Este lançamento está ligado ao extrato do banco, então valor e data de pagamento estão "
                                 "travados. Para mudar, desfaça antes o pagamento."])
        for c, v in dados.items():
            setattr(x, c, v)
        ctx.db.commit()
        return x
    novos = [m.Lancamento(empresa_id=ctx.empresa.id, criado_por=ctx.usuario.id, **{
        **dados, "vencimento": somar_meses(dados["vencimento"], i), "pago_em": None if i else dados["pago_em"]})
        for i in range(repetir)]
    ctx.db.add_all(novos)
    ctx.db.commit()
    return novos[0]


def _no_extrato(db, x: m.Lancamento) -> bool:
    return bool(db.scalar(select(m.Movimento.id).where(m.Movimento.lancamento_id == x.id)))


def pagar(ctx: O.Contexto, x: m.Lancamento, data: dt.date | None) -> m.Lancamento:
    O.exigir(ctx, "financeiro")
    nao_futura(data, "do pagamento")
    if data is None:
        soltar_movimento(ctx.db, m.Movimento.lancamento_id, x.id)
    elif data != x.pago_em and _no_extrato(ctx.db, x):
        raise E.ErroEmissao(["Este lançamento está ligado ao extrato do banco. Desfaça antes o pagamento."])
    x.pago_em = data
    ctx.db.commit()
    return x


def excluir_lancamento(ctx: O.Contexto, x: m.Lancamento):
    O.exigir(ctx, "financeiro")
    soltar_movimento(ctx.db, m.Movimento.lancamento_id, x.id)
    ctx.db.delete(x)
    ctx.db.commit()


# ------------------------------------------------------------------ resumo
def movimentacao(ctx: O.Contexto, mes: str) -> list[dict]:
    """
    Vendas, outras receitas e despesas numa lista só, com o mesmo critério do resumo: o que foi pago no mês e o que está
    em aberto com vencimento até o fim dele. Assim a soma da lista bate com os totais da tela.
    """
    O.exigir(ctx, "ver_financeiro")
    db, e, V, L, (ini, fim) = ctx.db, ctx.empresa, m.Venda, m.Lancamento, periodo(mes)
    vendas = db.scalars(select(V).where(V.empresa_id == e.id, V.cancelada_em.is_(None), or_(
        V.recebido_em.between(ini, fim), V.recebido_em.is_(None) & (V.vencimento <= fim)))).all()
    ids = [v.id for v in vendas]
    notas, banco = notas_das_vendas(db, e, ids), confirmadas_no_banco(db, ids)
    linhas = [{"origem": "venda", "id": v.id, "entrada": True, "titulo": v.cliente.nome, "categoria": v.servico.nome,
               "detalhe": f"Pedido {v.numero_pedido}" if v.numero_pedido else None,
               "valor": str(v.valor_recebido if v.recebido_em else v.valor), "pago_em": v.recebido_em,
               "vencimento": v.vencimento, "no_banco": v.id in banco, "nota": situacao_da_nota(v, notas.get(v.id)),
               "lancamento": None} for v in vendas]
    lancamentos = db.scalars(select(L).where(L.empresa_id == e.id, or_(
        L.pago_em.between(ini, fim), L.pago_em.is_(None) & (L.vencimento <= fim)))).all()
    ligados = set(db.scalars(select(m.Movimento.lancamento_id).where(
        m.Movimento.lancamento_id.in_([x.id for x in lancamentos]))))
    linhas += [{"origem": "lancamento", "id": x.id, "entrada": x.tipo == "receita", "titulo": x.descricao,
                "categoria": x.categoria, "detalhe": x.pessoa, "valor": str(x.valor), "pago_em": x.pago_em,
                "vencimento": x.vencimento, "no_banco": x.id in ligados, "nota": None,
                "lancamento": lancamento_saida(x, x.id in ligados)} for x in lancamentos]
    # primeiro o que está em aberto, do mais atrasado ao mais novo; depois o que já aconteceu, do mais recente ao mais antigo
    abertas = sorted((x for x in linhas if not x["pago_em"]), key=lambda x: x["vencimento"])
    pagas = sorted((x for x in linhas if x["pago_em"]), key=lambda x: x["pago_em"], reverse=True)
    return [x | {"vencido": not x["pago_em"] and x["vencimento"] < hoje()} for x in abertas + pagas]


def resumo(ctx: O.Contexto, mes: str) -> dict:
    """Dinheiro que entrou e saiu no mês, e o que ainda está em aberto até o fim dele."""
    O.exigir(ctx, "ver_financeiro")
    db, e, V, L = ctx.db, ctx.empresa, m.Venda, m.Lancamento
    ini, fim = periodo(mes)
    desde = somar_meses(ini, -5)

    entradas, saidas = defaultdict(lambda: ZERO), defaultdict(lambda: ZERO)
    vendas_mes = outras_mes = ZERO
    categorias, origens = defaultdict(lambda: ZERO), defaultdict(lambda: ZERO)
    for d, v, servico in db.execute(select(V.recebido_em, V.valor_recebido, m.Servico.nome).join(V.servico).where(
            V.empresa_id == e.id, V.recebido_em.between(desde, fim))):
        entradas[f"{d:%Y-%m}"] += v
        if d >= ini:
            vendas_mes += v
            origens[servico] += v
    for d, tipo, cat, v in db.execute(select(L.pago_em, L.tipo, L.categoria, L.valor).where(
            L.empresa_id == e.id, L.pago_em.between(desde, fim))):
        (entradas if tipo == "receita" else saidas)[f"{d:%Y-%m}"] += v
        if d >= ini and tipo == "receita":
            outras_mes += v
            origens[cat] += v
        elif d >= ini:
            categorias[cat] += v

    def por_valor(grupos):
        return [{"categoria": c, "total": str(v)} for c, v in sorted(grupos.items(), key=lambda i: -i[1])]

    def aberto(linhas):
        linhas = list(linhas)
        atrasadas = [v for d, v in linhas if d < hoje()]
        return {"total": str(sum((v for _, v in linhas), ZERO)), "quantidade": len(linhas),
                "vencido": str(sum(atrasadas, ZERO)), "vencidas": len(atrasadas)}

    def lancamentos_abertos(tipo):
        return db.execute(select(L.vencimento, L.valor).where(
            L.empresa_id == e.id, L.tipo == tipo, L.pago_em.is_(None), L.vencimento <= fim)).all()

    a_receber = db.execute(select(V.vencimento, V.valor).where(
        V.empresa_id == e.id, V.cancelada_em.is_(None), V.recebido_em.is_(None), V.vencimento <= fim)).all()
    adiantadas = db.scalars(select(V.valor_recebido).where(
        V.empresa_id == e.id, V.cancelada_em.is_(None), V.recebido_em.is_not(None), V.prestado_em.is_(None),
        V.nota_externa.is_(None))).all()
    devidas = db.scalars(select(V.valor).where(*sem_nota(e))).all()
    chave = f"{ini:%Y-%m}"
    meses = [f"{somar_meses(desde, i):%Y-%m}" for i in range(6)]
    return {"mes": chave, "recebido": str(entradas[chave]), "recebido_vendas": str(vendas_mes),
            "recebido_outras": str(outras_mes), "pago": str(saidas[chave]),
            "resultado": str(entradas[chave] - saidas[chave]),
            "a_receber": aberto(list(a_receber) + list(lancamentos_abertos("receita"))),
            "a_pagar": aberto(lancamentos_abertos("despesa")),
            "notas_devidas": {"total": str(sum(devidas, ZERO)), "quantidade": len(devidas)},
            "adiantamentos": {"total": str(sum(adiantadas, ZERO)), "quantidade": len(adiantadas)},
            "margem": G.do_mes(ctx, ini, fim),
            "categorias": por_valor(categorias), "origens": por_valor(origens),
            "historico": [{"mes": k, "entradas": str(entradas[k]), "saidas": str(saidas[k])} for k in meses]}
