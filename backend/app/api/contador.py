"""Rotas do contador: convite, acesso e conferência dos códigos fiscais (regras em contador.py)."""
from typing import Literal, Optional

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from .. import contador as T
from .. import contas as A
from .. import emissao as E
from .. import models as m
from .. import operacoes as O
from .. import planos as L
from ..db import obter_sessao
from .rotas import _do_tenant, contexto, empresa_gestao, erro, exigir_email_confirmado, falha, ip_cliente, usuario_atual

contador = APIRouter(prefix="/api")
CONVITE_VENCIDO = "Este convite venceu, foi cancelado ou já foi usado. Peça outro à empresa."


@contador.get("/contador")
def ver(e: m.Empresa = Depends(empresa_gestao), db: Session = Depends(obter_sessao)):
    return {"contadores": [{"id": u.id, "nome": u.nome, "email": u.email, "crc": v.crc, "desde": E.utc(v.criado_em).isoformat()}
                           for u, v in T.contadores(db, e)],
            "convites": [{"id": c.id, "email": c.email, "expira_em": E.utc(c.expira_em).isoformat(),
                          "vencido": E.utc(c.expira_em) <= m.agora()} for c in T.convites_abertos(db, e)]}


class ConviteIn(BaseModel):
    email: EmailStr


@contador.post("/contador/convites")
def convidar(d: ConviteIn, ctx: O.Contexto = Depends(contexto)):
    if not A.envio_ligado() and not A.config.simular_sefin:
        erro(503, "O envio de e-mails não está configurado no Drux. Fale com o suporte.")
    exigir_email_confirmado(ctx.usuario)
    email = d.email.lower()
    try:
        c, link = T.convidar(ctx, email)
    except E.ErroEmissao as ex:
        falha(ex)
    ctx.db.commit()
    if motivo := A.enviar(T.mensagem_convite(ctx.empresa, ctx.usuario, email, link,
                                                 L.tem(ctx.empresa, "financeiro"))):
        c.encerrado_em = m.agora()
        ctx.db.commit()
        erro(502, motivo)
    return {"ok": True}


@contador.delete("/contador/convites/{id_}")
def cancelar_convite(id_: int, e: m.Empresa = Depends(empresa_gestao), db: Session = Depends(obter_sessao)):
    c = _do_tenant(db, m.Convite, id_, e)
    c.encerrado_em = c.encerrado_em or m.agora()
    db.commit()
    return {"ok": True}


@contador.delete("/contador/eu")
def sair(ctx: O.Contexto = Depends(contexto)):
    """O próprio contador deixa de acompanhar a empresa."""
    try:
        T.remover(ctx.db, ctx.empresa, ctx.usuario, ctx.usuario, ctx.ip)
    except E.ErroEmissao as ex:
        falha(ex)
    ctx.db.commit()
    return {"ok": True}


@contador.delete("/contador/{usuario_id}")
def remover(usuario_id: int, req: Request, u: m.Usuario = Depends(usuario_atual), e: m.Empresa = Depends(empresa_gestao),
            db: Session = Depends(obter_sessao)):
    pessoa = db.get(m.Usuario, usuario_id)
    if not pessoa:
        erro(404, "Contador não encontrado nesta empresa.")
    try:
        T.remover(db, e, pessoa, u, ip_cliente(req))
    except E.ErroEmissao as ex:
        falha(ex)
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ do lado do contador
class ComConvite(BaseModel):
    link: str = Field(max_length=100)


class AceiteIn(ComConvite):
    crc: str = Field(max_length=30)


@contador.post("/convite/ver")
def ver_convite(d: ComConvite, db: Session = Depends(obter_sessao)):
    """Abre sem login: quem tem o link recebeu o e-mail."""
    c = T.convite_do_link(db, d.link)
    if not c:
        erro(400, CONVITE_VENCIDO)
    e, quem = db.get(m.Empresa, c.empresa_id), db.get(m.Usuario, c.criado_por)
    return {"empresa": e.razao_social, "cnpj": e.cnpj, "convidado_por": quem.nome, "email": c.email}


@contador.post("/convite/aceitar")
def aceitar(d: AceiteIn, req: Request, u: m.Usuario = Depends(usuario_atual), db: Session = Depends(obter_sessao)):
    c = T.convite_do_link(db, d.link)
    if not c:
        erro(400, CONVITE_VENCIDO)
    if u.email != c.email:
        erro(403, f"Este convite é para {c.email}, e você entrou com {u.email}. Saia e entre com o e-mail do convite.")
    crc = T.crc_valido(d.crc)
    if not crc:
        erro(400, "Confira o número do CRC. Exemplo: DF-012345/O-1.")
    try:
        e = T.aceitar(db, c, u, crc, ip_cliente(req))
    except E.ErroEmissao as ex:
        db.rollback()
        falha(ex)
    db.commit()
    return {"ok": True, "empresa_id": e.id}


class ConferenciaIn(BaseModel):
    resultado: Literal["conferido", "corrigir"]
    impressao: str = Field(max_length=64)
    observacao: Optional[str] = Field(default=None, max_length=500)


@contador.post("/servicos/{id_}/conferencia")
def conferir(id_: int, d: ConferenciaIn, ctx: O.Contexto = Depends(contexto)):
    s = _do_tenant(ctx.db, m.Servico, id_, ctx.empresa)
    try:
        L.exigir(ctx.empresa, "notas")
        T.conferir(ctx, s, d.resultado, d.impressao, d.observacao)
    except E.ErroEmissao as ex:
        falha(ex)
    ctx.db.commit()
    return T.situacao(ctx.db, ctx.empresa, s)
