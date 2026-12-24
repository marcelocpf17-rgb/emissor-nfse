"""Rotas da conta da pessoa: login em duas etapas."""
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import emissao as E
from .. import models as m
from .. import segunda_etapa as S
from ..db import obter_sessao
from ..seguranca import confere_senha, criar_token, ler_desafio
from .rotas import erro, ip_cliente, usuario_atual

conta = APIRouter(prefix="/api")
MUITAS = "Muitas tentativas erradas. Espere 15 minutos e tente de novo."


class SegundaEtapa(BaseModel):
    desafio: str
    codigo: str = Field(max_length=40)


class ComSenha(BaseModel):
    senha: str


class ComCodigo(BaseModel):
    codigo: str = Field(max_length=40)


class SenhaECodigo(ComSenha, ComCodigo):
    pass


def _exigir_senha(db: Session, u: m.Usuario, senha: str, ip: str | None):
    if S.senha_bloqueada(db, u, ip):
        erro(429, MUITAS)
    if not confere_senha(senha, u.senha_hash):
        E.registrar(db, "senha_errada", u.empresa_id, u.id, ip)
        db.commit()
        erro(400, "Senha incorreta.")


def _exigir_codigo(db: Session, u: m.Usuario, codigo: str, ip: str | None) -> str:
    if S.codigo_bloqueado(db, u):
        erro(429, MUITAS)
    tipo = S.conferir(db, u, codigo)
    if not tipo:
        E.registrar(db, "codigo_errado", u.empresa_id, u.id, ip)
        db.commit()
        erro(400, "Código incorreto ou já usado. Espere o aplicativo mostrar o próximo e tente de novo.")
    return tipo


@conta.post("/auth/segunda-etapa")
def segunda_etapa(d: SegundaEtapa, req: Request, db: Session = Depends(obter_sessao)):
    ip = ip_cliente(req)
    uid, versao = ler_desafio(d.desafio) or (None, None)
    u = db.get(m.Usuario, uid) if uid else None
    if not u or versao != (u.versao_sessao or 0) or not S.ativa(u):
        erro(401, "O tempo para digitar o código acabou. Entre de novo com e-mail e senha.")
    tipo = _exigir_codigo(db, u, d.codigo, ip)
    E.registrar(db, "login", u.empresa_id, u.id, ip, f"segunda etapa: {tipo}")
    db.commit()
    return {"token": criar_token(u.id, u.versao_sessao), "nome": u.nome}


@conta.get("/conta/segunda-etapa")
def ver(u: m.Usuario = Depends(usuario_atual)):
    return {"ativa": S.ativa(u), "desde": u.totp_em.isoformat() if u.totp_em else None,
            "codigos_restantes": len(u.codigos_reserva or [])}


@conta.post("/conta/segunda-etapa/preparar")
def preparar(d: ComSenha, req: Request, u: m.Usuario = Depends(usuario_atual), db: Session = Depends(obter_sessao)):
    if S.ativa(u):
        erro(409, "A verificação em duas etapas já está ligada.")
    _exigir_senha(db, u, d.senha, ip_cliente(req))
    dados = S.preparar(u)
    db.commit()
    return dados


@conta.post("/conta/segunda-etapa/ligar")
def ligar(d: ComCodigo, req: Request, u: m.Usuario = Depends(usuario_atual), db: Session = Depends(obter_sessao)):
    if S.ativa(u):
        erro(409, "A verificação em duas etapas já está ligada.")
    codigos = S.ligar(u, d.codigo)
    if not codigos:
        erro(400, "Código incorreto. Confira se o relógio do celular está no horário automático e tente de novo.")
    E.registrar(db, "segunda_etapa_ligada", u.empresa_id, u.id, ip_cliente(req))
    db.commit()
    return {"codigos": codigos, "token": criar_token(u.id, u.versao_sessao)}


@conta.post("/conta/segunda-etapa/codigos")
def novos_codigos(d: SenhaECodigo, req: Request, u: m.Usuario = Depends(usuario_atual),
                  db: Session = Depends(obter_sessao)):
    ip = ip_cliente(req)
    _exigir_senha(db, u, d.senha, ip)
    _exigir_codigo(db, u, d.codigo, ip)
    codigos = S.novos_codigos_reserva(u)
    E.registrar(db, "codigos_reserva_novos", u.empresa_id, u.id, ip)
    db.commit()
    return {"codigos": codigos}


@conta.post("/conta/segunda-etapa/desligar")
def desligar(d: SenhaECodigo, req: Request, u: m.Usuario = Depends(usuario_atual),
             db: Session = Depends(obter_sessao)):
    ip = ip_cliente(req)
    _exigir_senha(db, u, d.senha, ip)
    _exigir_codigo(db, u, d.codigo, ip)
    S.desligar(u)
    E.registrar(db, "segunda_etapa_desligada", u.empresa_id, u.id, ip)
    db.commit()
    return {"token": criar_token(u.id, u.versao_sessao)}
