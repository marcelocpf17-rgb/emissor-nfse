"""Rotas da conta da pessoa: login em duas etapas, senha esquecida, confirmação do e-mail e termos."""
from fastapi import APIRouter, BackgroundTasks, Depends, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import contas as A
from .. import emissao as E
from .. import models as m
from .. import segunda_etapa as S
from ..db import obter_sessao
from ..seguranca import confere_senha, criar_token, ler_desafio
from .rotas import conferir_senha_nova, erro, ip_cliente, usuario_atual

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


# ------------------------------------------------------------------ senha esquecida
class Esqueci(BaseModel):
    email: EmailStr


class ComLink(BaseModel):
    link: str = Field(max_length=100)


class NovaSenha(ComLink):
    senha: str


LINK_VENCIDO = "Este link já foi usado ou venceu. Peça outro."


@conta.post("/auth/esqueci-senha")
def esqueci_senha(d: Esqueci, req: Request, tarefas: BackgroundTasks, db: Session = Depends(obter_sessao)):
    """A resposta é sempre a mesma, para não revelar quem tem conta; o envio acontece depois dela."""
    ip = ip_cliente(req)
    if not A.envio_ligado() and not A.config.simular_sefin:
        erro(503, "O envio de e-mails não está configurado no Drux. Fale com o suporte.")
    if A.muitos_pedidos_do_ip(db, "senha_pedida", ip):
        erro(429, "Muitos pedidos seguidos. Espere uma hora e tente de novo.")
    u = db.scalar(select(m.Usuario).where(m.Usuario.email == d.email.lower()))
    if u and not A.muitos_pedidos_da_conta(db, "senha_pedida", u):
        tarefas.add_task(A.enviar, A.mensagem_senha(u, A.criar_link(db, u, "senha")))
    E.registrar(db, "senha_pedida", u.empresa_id if u else None, u.id if u else None, ip)
    db.commit()
    return {"ok": True}


@conta.post("/auth/nova-senha")
def nova_senha(d: NovaSenha, req: Request, tarefas: BackgroundTasks, db: Session = Depends(obter_sessao)):
    conferir_senha_nova(d.senha)
    u = A.trocar_senha(db, d.link, d.senha)
    if not u:
        erro(400, LINK_VENCIDO)
    E.registrar(db, "senha_trocada", u.empresa_id, u.id, ip_cliente(req))
    db.commit()
    tarefas.add_task(A.enviar, A.mensagem_senha_trocada(u))
    return {"ok": True}         # sem abrir a sessão: a pessoa entra com a senha nova e, se tiver, o código


# ------------------------------------------------------------------ confirmação do e-mail
@conta.post("/auth/confirmar-email")
def confirmar_email(d: ComLink, req: Request, tarefas: BackgroundTasks, db: Session = Depends(obter_sessao)):
    try:
        feito = A.confirmar_email(db, d.link)
        db.flush()
    except IntegrityError:           # o endereço foi cadastrado em outra conta neste mesmo instante
        db.rollback()
        feito = None
    if not feito:
        erro(400, "Este link venceu ou não é válido. Entre no Drux e peça outro.")
    u, antigo = feito
    E.registrar(db, "email_trocado" if antigo else "email_confirmado", u.empresa_id, u.id, ip_cliente(req),
                f"de={antigo} para={u.email}"[:300] if antigo else None)
    db.commit()
    if antigo:
        tarefas.add_task(A.enviar, A.mensagem_email_trocado(u, antigo))
    return {"ok": True, "email": u.email}


class TrocarEmail(ComSenha):
    email: EmailStr
    codigo: str = Field("", max_length=40)      # só para quem ligou as duas etapas


@conta.post("/conta/email")
def trocar_email(d: TrocarEmail, req: Request, u: m.Usuario = Depends(usuario_atual), db: Session = Depends(obter_sessao)):
    """Troca o e-mail de entrada. Só vale depois que a pessoa abrir o link mandado para o endereço novo."""
    ip, novo = ip_cliente(req), d.email.lower()
    if not A.envio_ligado() and not A.config.simular_sefin:
        erro(503, "O envio de e-mails não está configurado no Drux. Fale com o suporte.")
    if novo == u.email:
        erro(400, "Este já é o e-mail da sua conta.")
    if A.muitos_pedidos_da_conta(db, "troca_email_pedida", u):
        erro(429, "Muitos pedidos de troca seguidos. Espere uma hora e tente de novo.")
    _exigir_senha(db, u, d.senha, ip)
    if A.em_uso(db, novo):
        erro(409, "Já existe uma conta com esse e-mail.")
    if S.ativa(u):
        _exigir_codigo(db, u, d.codigo, ip)
    link = A.criar_link(db, u, "trocar", novo)
    E.registrar(db, "troca_email_pedida", u.empresa_id, u.id, ip)
    db.commit()
    if motivo := A.enviar(A.mensagem_trocar_email(u, novo, link)):
        erro(502, motivo)
    return {"ok": True}


@conta.post("/conta/confirmar-email")
def reenviar_confirmacao(req: Request, u: m.Usuario = Depends(usuario_atual), db: Session = Depends(obter_sessao)):
    if u.email_confirmado_em:
        return {"ok": True}
    if A.muitos_pedidos_da_conta(db, "confirmacao_pedida", u):
        erro(429, "Já enviamos alguns links agora há pouco. Confira também a caixa de spam, ou espere uma hora.")
    link = A.criar_link(db, u, "confirmar")
    E.registrar(db, "confirmacao_pedida", u.empresa_id, u.id, ip_cliente(req))
    db.commit()
    if motivo := A.enviar(A.mensagem_confirmar(u, link)):
        erro(502, motivo)
    return {"ok": True}


# ------------------------------------------------------------------ termos de uso
class Aceite(BaseModel):
    versao: str


@conta.post("/conta/termos")
def aceitar_termos(d: Aceite, req: Request, u: m.Usuario = Depends(usuario_atual), db: Session = Depends(obter_sessao)):
    if d.versao != A.TERMOS_VERSAO:       # tela antiga aberta: o texto lido não é o que está valendo
        erro(409, "Os termos foram atualizados. Recarregue a página para ler a versão nova.")
    A.aceitar_termos(db, u, ip_cliente(req))
    db.commit()
    return {"ok": True}
