"""
Camada única das operações com notas.

Tela, planilha, notas recorrentes e, no futuro, a integração com IAs (MCP) chamam
estas funções, nunca o motor direto. Assim as mesmas regras valem para todos:
quem pode fazer o quê (perfil), de onde veio o pedido (origem), a chave que impede
nota duplicada e a aprovação humana antes do envio.

O certificado continua sendo aberto só em `emissao.py`, durante a chamada à Sefin.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import emissao as E
from . import models as m
from .pendencias import pendencias

ORIGENS = ("tela", "planilha", "recorrencia", "ia", "api")

# O que cada perfil pode fazer. A regra vale no servidor.
PERMISSOES = {
    "dono": {"ver", "cadastros", "preparar", "emitir", "aprovar", "cancelar", "empresa", "vender", "financeiro", "ver_financeiro"},
    "emissor": {"ver", "cadastros", "preparar", "emitir", "aprovar", "cancelar", "vender"},
    "conferente": {"ver", "cadastros", "preparar", "vender"},
    "contador": {"ver", "ver_financeiro", "conferir"},
}
PERFIS = tuple(PERMISSOES)

NOMES_ACAO = {"ver": "ver as notas", "cadastros": "mudar clientes e serviços nem enviar notas por e-mail",
              "conferir": "confirmar os códigos fiscais (só o contador convidado)", "preparar": "preparar notas", "emitir": "emitir notas",
              "aprovar": "aprovar o envio de notas", "cancelar": "cancelar ou substituir notas",
              "empresa": "mudar os dados da empresa, o certificado ou o ambiente",
              "vender": "registrar vendas", "financeiro": "lançar recebimentos e despesas",
              "ver_financeiro": "ver o financeiro"}

# Origens que nunca aprovam sozinhas: o pedido fica esperando uma pessoa dentro do Drux.
SEM_APROVACAO_PROPRIA = ("ia",)


class ErroPermissao(E.ErroEmissao):
    pass


class ErroNaoEncontrado(E.ErroEmissao):
    pass


class ErroChaveRepetida(E.ErroEmissao):
    pass


class ErroPendencias(E.ErroEmissao):
    """Faltam informações fiscais e a pessoa ainda não confirmou que quer emitir assim."""


@dataclass
class Contexto:
    db: Session
    empresa: m.Empresa
    usuario: m.Usuario
    perfil: str = "dono"
    origem: str = "tela"
    ip: str | None = None


@dataclass
class Pedido:
    cliente_id: int
    servico_id: int
    valor: Decimal
    descricao: str | None = None
    competencia: dt.date | None = None
    retencoes: dict | None = None
    extras: dict | None = None
    chave: str | None = None            # chave única do pedido (repetir a chave não gera outra nota)
    venda_id: int | None = None         # venda que esta nota documenta
    ciente_pendencias: bool = False     # a pessoa viu o que falta e confirmou (não libera o que é obrigatório)


# ------------------------------------------------------------------ perfis e vínculos
def pode(perfil: str, acao: str) -> bool:
    return acao in PERMISSOES.get(perfil, set())


def exigir(ctx: Contexto, acao: str):
    if not pode(ctx.perfil, acao):
        raise ErroPermissao([f"Seu perfil ({ctx.perfil}) não permite {NOMES_ACAO.get(acao, acao)} nesta empresa."])


def vinculo(db: Session, usuario: m.Usuario, empresa_id: int) -> m.Vinculo | None:
    v = db.scalar(select(m.Vinculo).where(m.Vinculo.usuario_id == usuario.id, m.Vinculo.empresa_id == empresa_id))
    if v is None and usuario.empresa_id == empresa_id:
        # contas antigas (antes dos vínculos): quem cadastrou a empresa vira o dono
        sem_dono = not db.scalar(select(func.count()).select_from(m.Vinculo).where(m.Vinculo.empresa_id == empresa_id))
        if sem_dono:
            v = m.Vinculo(usuario_id=usuario.id, empresa_id=empresa_id, perfil="dono")
            db.add(v)
            db.commit()
    return v


def vincular(db: Session, usuario: m.Usuario, empresa: m.Empresa, perfil: str = "dono") -> m.Vinculo:
    if perfil not in PERFIS:
        raise E.ErroEmissao([f"Perfil desconhecido: {perfil}."])
    v = db.scalar(select(m.Vinculo).where(m.Vinculo.usuario_id == usuario.id, m.Vinculo.empresa_id == empresa.id))
    if v is None:
        v = m.Vinculo(usuario_id=usuario.id, empresa_id=empresa.id, perfil=perfil)
        db.add(v)
    return v


def empresas_do_usuario(db: Session, usuario: m.Usuario) -> list[tuple[m.Empresa, str]]:
    if usuario.empresa_id:
        vinculo(db, usuario, usuario.empresa_id)    # conserta conta antiga, se for o caso
    linhas = db.execute(select(m.Empresa, m.Vinculo.perfil).join(m.Vinculo, m.Vinculo.empresa_id == m.Empresa.id)
                        .where(m.Vinculo.usuario_id == usuario.id).order_by(m.Empresa.razao_social)).all()
    return [(e, p) for e, p in linhas]


# ------------------------------------------------------------------ apoio
def _do_tenant(ctx: Contexto, modelo, id_):
    obj = ctx.db.get(modelo, id_) if id_ is not None else None
    if not obj or obj.empresa_id != ctx.empresa.id:
        raise ErroNaoEncontrado(["Registro não encontrado."])
    return obj


def nota_da_empresa(ctx: Contexto, id_: int) -> m.Nota:
    return _do_tenant(ctx, m.Nota, id_)


def conferir_ambiente(ctx: Contexto, nota: m.Nota, acao: str):
    """Nota de teste não pode ser cancelada nem substituída no portal de produção, e vice-versa."""
    if nota.ambiente != ctx.empresa.ambiente:
        raise E.ErroEmissao([f"Esta nota é do ambiente de {'produção' if nota.ambiente == 'producao' else 'testes'}. "
                             f"Troque o ambiente em Minha empresa para {acao}."])


def conferir_fiscal(ctx: Contexto, srv: m.Servico, competencia: dt.date | None, ciente: bool):
    """Barra o que já é obrigatório; o que é opcional exige que a pessoa confirme."""
    itens = pendencias(ctx.empresa, srv, competencia)
    obrigatorias = [i["texto"] for i in itens if i["nivel"] == "obrigatoria"]
    if obrigatorias:
        raise E.ErroEmissao(obrigatorias)
    if itens and not ciente:
        raise ErroPendencias([i["texto"] for i in itens] + list(dict.fromkeys(
            f"Para emitir assim, confirme: {i['confirmacao']}" for i in itens)))
    if itens:
        E.registrar(ctx.db, "ciente_pendencias", ctx.empresa.id, ctx.usuario.id, ctx.ip,
                    ",".join(i["campo"] for i in itens))


def _marcas(ctx: Contexto, chave: str | None, aprovado: bool, criado_por: int | None = None,
            origem: str | None = None) -> dict:
    d = {"origem": origem or ctx.origem, "criado_por": criado_por or ctx.usuario.id, "chave_pedido": chave}
    if aprovado:
        d.update(aprovado_por=ctx.usuario.id, aprovado_em=dt.datetime.now(dt.timezone.utc), aprovado_via=ctx.origem)
    return d


def _por_chave(ctx: Contexto, chave: str | None) -> m.Nota | None:
    if not chave:
        return None
    return ctx.db.scalar(select(m.Nota).where(m.Nota.empresa_id == ctx.empresa.id, m.Nota.chave_pedido == chave))


def _mesmo_pedido(n: m.Nota, p: Pedido) -> bool:
    return n.cliente_id == p.cliente_id and n.servico_id == p.servico_id and Decimal(n.valor) == Decimal(p.valor)


def _repetido(ctx: Contexto, p: Pedido) -> m.Nota | None:
    """Mesma chave de pedido: devolve a nota que já existe em vez de criar outra."""
    n = _por_chave(ctx, p.chave)
    if n and not _mesmo_pedido(n, p):
        raise ErroChaveRepetida(["Essa chave de pedido já foi usada para outra nota (cliente, serviço ou valor "
                                 "diferentes). Use uma chave nova para um pedido novo."])
    return n


def _numero_provisorio(ctx: Contexto) -> int:
    """Nota esperando aprovação não ocupa número de DPS: usa um número negativo só para o banco.
    O número de verdade é escolhido na hora do envio, para não deixar buraco na numeração."""
    menor = ctx.db.scalar(select(func.min(m.Nota.numero_dps)).where(
        m.Nota.empresa_id == ctx.empresa.id, m.Nota.numero_dps < 0)) or 0
    return menor - 1


def _pedido_guardado(n: m.Nota) -> dict:
    return (n.snapshot or {}).get("pedido") or {}


def exigir_modulo(ctx: Contexto, modulo: str):
    from .planos import exigir as exigir_plano
    exigir_plano(ctx.empresa, modulo)


# ------------------------------------------------------------------ nota de uma venda
def nota_da_venda(ctx: Contexto, venda_id: int) -> m.Nota | None:
    """A nota que vale para a venda no ambiente em uso (nota de teste não conta para a produção)."""
    return ctx.db.scalar(select(m.Nota).where(
        m.Nota.empresa_id == ctx.empresa.id, m.Nota.venda_id == venda_id, m.Nota.ambiente == ctx.empresa.ambiente,
        m.Nota.situacao.not_in(("cancelada", "substituida"))).order_by(m.Nota.id.desc()).limit(1))


def _conferir_venda(ctx: Contexto, p: Pedido) -> m.Nota | None:
    """Confere a nota com a venda. Devolve a nota já existente quando o mesmo pedido se repete."""
    if p.venda_id is None:
        return None
    exigir_modulo(ctx, "financeiro")
    v = _do_tenant(ctx, m.Venda, p.venda_id)
    if v.cancelada_em:
        raise E.ErroEmissao(["Esta venda foi cancelada."])
    if not v.prestado_em:
        raise E.ErroEmissao(["Marque na venda a data em que o serviço foi prestado antes de emitir a nota."])
    p.competencia = p.competencia or v.prestado_em
    if (p.cliente_id, p.servico_id, Decimal(p.valor), p.competencia) != (
            v.cliente_id, v.servico_id, Decimal(v.valor), v.prestado_em):
        raise E.ErroEmissao(["Cliente, serviço, valor e data do serviço precisam ser iguais aos da venda. "
                             "Se algo mudou, corrija primeiro a venda."])
    existente = nota_da_venda(ctx, v.id)
    if existente and (existente.situacao in ("rejeitada", "em_aprovacao") or not _mesmo_pedido(existente, p)):
        raise E.ErroEmissao(["Esta venda já tem uma nota. Continue por ela em Minhas notas."])
    # chave fixa por venda: dois cliques ao mesmo tempo não geram duas notas
    canceladas = ctx.db.scalar(select(func.count()).select_from(m.Nota).where(
        m.Nota.venda_id == v.id, m.Nota.ambiente == ctx.empresa.ambiente, m.Nota.situacao == "cancelada"))
    p.chave = f"venda-{v.id}-{ctx.empresa.ambiente}-{canceladas}"
    return existente


# ------------------------------------------------------------------ operações
def previa(ctx: Contexto, p: Pedido) -> dict:
    """Confere tudo sem enviar: devolve o que vai na nota ou a lista do que falta."""
    exigir(ctx, "ver")
    exigir_modulo(ctx, "notas")
    if _conferir_venda(ctx, p):
        raise E.ErroEmissao(["Esta venda já tem uma nota. Veja em Minhas notas."])
    db, e = ctx.db, ctx.empresa
    cli = _do_tenant(ctx, m.Cliente, p.cliente_id)
    srv = _do_tenant(ctx, m.Servico, p.servico_id)
    if not srv.cod_trib_nac:        # cadastrado quando a empresa não tinha o módulo de notas
        return {"ok": False, "mensagens": [i["texto"] for i in pendencias(e, srv, p.competencia) if i["campo"] == "cod_trib_nac"]}
    try:
        dados, _ = E.montar(db, e, cli, srv, p.valor, p.descricao, p.competencia, retencoes=p.retencoes,
                            extras=p.extras)
    except E.ErroEmissao as ex:
        return {"ok": False, "mensagens": ex.mensagens}
    finally:
        db.commit()     # guarda o registro de uso do certificado na consulta da alíquota
    from .motor.dps import deve_informar_aliquota
    sv = dados.servico
    return {"ok": True, "mensagens": [], "numero_dps": dados.numero, "ambiente": e.ambiente,
            "prestador": e.razao_social, "tomador": cli.nome, "servico": srv.nome,
            "descricao": sv.descricao, "valor": str(p.valor),
            "iss_retido": sv.tp_ret_issqn != 1,
            "tp_ret_issqn": sv.tp_ret_issqn,
            "aliquota_iss": str(sv.aliquota_iss) if sv.aliquota_iss is not None else None,
            "total_retido_federal": str(sv.total_retido_federal()),
            "descontos": str((sv.desc_incond or 0) + (sv.desc_cond or 0)),
            "local_prestacao": f"Exterior ({sv.cod_pais_prestacao})" if sv.cod_pais_prestacao
            else sv.cod_local_prestacao,
            "info_compl": sv.info_compl,
            "valor_liquido": str(E.valor_liquido(sv)),
            "aliquota_informada": deve_informar_aliquota(dados.prestador, sv),
            "com_ibscbs": sv.ibscbs is not None,
            "pendencias": pendencias(e, srv, p.competencia),
            "tem_certificado": E.certificado_ativo(db, e) is not None}


def emitir(ctx: Contexto, p: Pedido, aguardar_aprovacao: bool = False, substitui: m.Nota | None = None,
           codigo: str = "99", motivo: str = "") -> m.Nota:
    """
    Emite a nota, ou só a prepara para uma pessoa aprovar (aguardar_aprovacao).
    Pedidos vindos de IA sempre ficam esperando aprovação.
    """
    if ctx.origem in SEM_APROVACAO_PROPRIA:
        aguardar_aprovacao = True
    exigir(ctx, ("cancelar" if substitui else "emitir") if not aguardar_aprovacao else "preparar")
    if not substitui:           # corrigir uma nota já emitida continua possível em qualquer plano
        exigir_modulo(ctx, "notas")
    existente = (None if substitui else _conferir_venda(ctx, p)) or _repetido(ctx, p)
    if existente:
        return existente
    db, e = ctx.db, ctx.empresa
    cli = _do_tenant(ctx, m.Cliente, p.cliente_id)
    srv = _do_tenant(ctx, m.Servico, p.servico_id)
    if aguardar_aprovacao:
        return _preparar(ctx, p, cli, srv, substitui, codigo, motivo)
    conferir_fiscal(ctx, srv, p.competencia, p.ciente_pendencias)
    try:
        return E.emitir(db, e, cli, srv, p.valor, p.descricao, p.competencia, substitui, codigo, motivo,
                        p.retencoes, p.extras, marcas={**_marcas(ctx, p.chave, aprovado=True), "venda_id": p.venda_id})
    except IntegrityError:
        # dois pedidos iguais ao mesmo tempo: o outro já reservou a nota
        db.rollback()
        existente = _por_chave(ctx, p.chave)
        if existente:
            return existente
        raise


def _preparar(ctx: Contexto, p: Pedido, cli, srv, substitui, codigo, motivo) -> m.Nota:
    db, e = ctx.db, ctx.empresa
    if substitui and substitui.situacao != "autorizada":
        raise E.ErroEmissao(["Só é possível substituir uma nota autorizada."])
    # confere agora (XSD e regras), para a pessoa aprovar algo que já está certo
    _, nota = E.montar(db, e, cli, srv, p.valor, p.descricao, p.competencia, substitui, codigo, motivo,
                       p.retencoes, p.extras)
    nota.numero_dps = _numero_provisorio(ctx)
    nota.id_dps = ""
    nota.situacao = "em_aprovacao"
    nota.snapshot = {**nota.snapshot, "pedido": {
        "cliente_id": cli.id, "servico_id": srv.id, "valor": str(p.valor), "descricao": p.descricao,
        "competencia": p.competencia.isoformat() if p.competencia else None,
        "retencoes": p.retencoes, "extras": p.extras, "codigo": codigo, "motivo": motivo}}
    nota.venda_id = p.venda_id
    for campo, valor in _marcas(ctx, p.chave, aprovado=False).items():
        setattr(nota, campo, valor)
    db.add(nota)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existente = _por_chave(ctx, p.chave)
        if existente:
            return existente
        raise
    E.registrar(db, "nota_preparada", e.id, ctx.usuario.id, ctx.ip, f"origem={ctx.origem}")
    db.commit()
    return nota


def aprovar(ctx: Contexto, nota: m.Nota, ciente_pendencias: bool = False) -> m.Nota:
    """Uma pessoa aprova o envio de uma nota preparada. Só aqui ela ganha número e vai para a Sefin."""
    if ctx.origem in SEM_APROVACAO_PROPRIA:
        raise ErroPermissao(["A aprovação precisa ser feita por uma pessoa, dentro do Drux."])
    exigir(ctx, "aprovar")
    if not nota.substitui_id:
        exigir_modulo(ctx, "notas")
    if nota.situacao != "em_aprovacao":
        raise E.ErroEmissao(["Só notas esperando aprovação podem ser aprovadas."])
    db, e = ctx.db, ctx.empresa
    if nota.ambiente != e.ambiente:
        raise E.ErroEmissao([f"Esta nota foi preparada para o ambiente de "
                             f"{'produção' if nota.ambiente == 'producao' else 'testes'}. "
                             "Troque o ambiente em Minha empresa para aprová-la."])
    g = _pedido_guardado(nota)
    cli = _do_tenant(ctx, m.Cliente, g.get("cliente_id"))
    srv = _do_tenant(ctx, m.Servico, g.get("servico_id"))
    substitui = db.get(m.Nota, nota.substitui_id) if nota.substitui_id else None
    if substitui and substitui.situacao != "autorizada":
        raise E.ErroEmissao(["A nota que esta substituiria não está mais autorizada. Exclua esta nota."])
    valor = Decimal(g["valor"])
    competencia = dt.date.fromisoformat(g["competencia"]) if g.get("competencia") else None
    args = (cli, srv, valor, g.get("descricao"), competencia, substitui, g.get("codigo", "99"),
            g.get("motivo", ""), g.get("retencoes"), g.get("extras"))
    conferir_fiscal(ctx, srv, competencia, ciente_pendencias)
    # confere de novo antes de apagar a preparada (os cadastros podem ter mudado)
    E.montar(db, e, *args)
    if E.certificado_ativo(db, e) is None:
        raise E.ErroEmissao(["Envie o certificado digital da empresa antes de aprovar."])
    marcas = _marcas(ctx, nota.chave_pedido, aprovado=True, criado_por=nota.criado_por, origem=nota.origem)
    marcas["venda_id"] = nota.venda_id
    copia = {c.name: getattr(nota, c.name) for c in m.Nota.__table__.columns}
    db.delete(nota)
    db.flush()
    try:
        nova = E.emitir(db, e, *args, marcas=marcas)
    except E.ErroEmissao:
        db.rollback()
        if not db.get(m.Nota, copia["id"]):     # o envio falhou: a preparada volta a esperar
            db.add(m.Nota(**copia))
            db.commit()
        raise
    E.registrar(db, "nota_aprovada", e.id, ctx.usuario.id, ctx.ip, f"nota={nova.id} via={ctx.origem}")
    db.commit()
    return nova


def descartar(ctx: Contexto, nota: m.Nota):
    """Exclui nota recusada ou que esperava aprovação (o portal não recebeu nada)."""
    exigir(ctx, "aprovar" if nota.situacao == "em_aprovacao" else "emitir")
    E.excluir_rascunho(ctx.db, nota)


def substituir(ctx: Contexto, antiga: m.Nota, p: Pedido, codigo: str = "99", motivo: str = "",
               aguardar_aprovacao: bool = False) -> m.Nota:
    exigir(ctx, "cancelar")
    conferir_ambiente(ctx, antiga, "substituí-la")
    p.venda_id = antiga.venda_id
    # a substituta mantém a competência da original, salvo pedido expresso
    p.competencia = p.competencia or antiga.competencia
    cli = _do_tenant(ctx, m.Cliente, p.cliente_id)
    prob = E.problemas_e0063(antiga, ctx.empresa, p.valor, p.competencia, cli.documento or cli.nif)
    if prob:
        raise E.ErroEmissao(E.mensagem_e0063(prob))
    return emitir(ctx, p, aguardar_aprovacao, antiga, codigo, motivo)


def cancelar(ctx: Contexto, nota: m.Nota, codigo: str, motivo: str) -> m.Evento:
    if ctx.origem in SEM_APROVACAO_PROPRIA:
        raise ErroPermissao(["Cancelamento só pode ser feito por uma pessoa, dentro do Drux."])
    exigir(ctx, "cancelar")
    conferir_ambiente(ctx, nota, "cancelá-la")
    return E.cancelar(ctx.db, ctx.empresa, nota, codigo, motivo)


def reenviar(ctx: Contexto, nota: m.Nota, ajustes: dict | None = None) -> m.Nota:
    exigir(ctx, "emitir")
    if nota.situacao == "rejeitada":
        if not nota.substitui_id:
            exigir_modulo(ctx, "notas")
        # as pendências opcionais já foram confirmadas no primeiro envio; o que virou obrigatório barra
        a = ajustes or {}
        srv = _do_tenant(ctx, m.Servico, a.get("servico_id") or nota.servico_id)
        conferir_fiscal(ctx, srv, a.get("competencia") or nota.competencia, ciente=True)
    # nota recusada é montada de novo: mantém origem, chave do pedido e aprovação
    marcas = {"origem": nota.origem, "criado_por": nota.criado_por, "chave_pedido": nota.chave_pedido,
              "venda_id": nota.venda_id, "aprovado_por": nota.aprovado_por or ctx.usuario.id,
              "aprovado_em": nota.aprovado_em or dt.datetime.now(dt.timezone.utc),
              "aprovado_via": nota.aprovado_via or ctx.origem}
    return E.reenviar(ctx.db, ctx.empresa, nota, ajustes, marcas=marcas)


def atualizar_pendente(ctx: Contexto, nota: m.Nota) -> m.Nota:
    exigir(ctx, "ver")
    return E.atualizar_pendente(ctx.db, ctx.empresa, nota)
