"""
Verificação em duas etapas (TOTP, RFC 6238) e limite de tentativas de login.

O segredo do aplicativo autenticador fica cifrado no cofre, como o certificado. Os códigos de
reserva ficam só como resumo (hash): o Drux mostra cada um uma única vez, na hora de criar.
"""
import base64
import datetime as dt
import hashlib
import hmac
import io
import secrets
import time

import pyotp
import qrcode
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from . import models as m
from .seguranca import cofre

EMISSOR = "Drux"
QTD_RESERVA = 10
ALFABETO = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"    # sem I, O, 0 e 1, fáceis de confundir

JANELA = dt.timedelta(minutes=15)
MAX_SENHA_POR_CONTA_E_IP = 5
MAX_SENHA_POR_CONTA = 50
MAX_SENHA_POR_IP = 30
MAX_CODIGO_POR_CONTA = 5


def ativa(u: m.Usuario) -> bool:
    return u.totp_segredo is not None


# ------------------------------------------------------------------ ligar e desligar
def preparar(u: m.Usuario) -> dict:
    """Cria um segredo novo, que só passa a valer depois que a pessoa digitar o primeiro código."""
    segredo = pyotp.random_base32()
    u.totp_pendente = cofre().cifrar(segredo.encode())
    uri = pyotp.TOTP(segredo).provisioning_uri(name=u.email, issuer_name=EMISSOR)
    buf = io.BytesIO()
    qrcode.make(uri, box_size=6, border=2).save(buf, format="PNG")
    return {"chave": segredo, "qrcode": "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()}


def ligar(u: m.Usuario, codigo: str) -> list[str] | None:
    """Confere o primeiro código e devolve os códigos de reserva (None = código errado)."""
    passo = _passo_do_codigo(cofre().decifrar(u.totp_pendente).decode(), codigo) if u.totp_pendente else None
    if passo is None:
        return None
    u.totp_segredo, u.totp_pendente = u.totp_pendente, None
    u.totp_ultimo_passo = passo
    u.totp_em = m.agora()
    encerrar_outras_sessoes(u)
    return novos_codigos_reserva(u)


def desligar(u: m.Usuario):
    u.totp_segredo = u.totp_pendente = u.totp_ultimo_passo = u.totp_em = u.codigos_reserva = None
    encerrar_outras_sessoes(u)


def encerrar_outras_sessoes(u: m.Usuario):
    u.versao_sessao = (u.versao_sessao or 0) + 1


def novos_codigos_reserva(u: m.Usuario) -> list[str]:
    codigos = ["-".join("".join(secrets.choice(ALFABETO) for _ in range(4)) for _ in range(4))
               for _ in range(QTD_RESERVA)]
    u.codigos_reserva = [_resumo(c) for c in codigos]
    return codigos


# ------------------------------------------------------------------ conferência
def _limpo(codigo: str) -> str:
    return "".join(c for c in codigo.upper() if c.isascii() and c.isalnum())


def _resumo(codigo: str) -> str:
    # 80 bits sorteados: um resumo simples basta (não é uma senha escolhida pela pessoa)
    return hashlib.sha256(_limpo(codigo).encode()).hexdigest()


def _passo_do_codigo(segredo: str, codigo: str) -> int | None:
    """Intervalo de 30 s a que o código pertence, aceitando um de atraso ou de avanço no relógio."""
    totp, agora, codigo = pyotp.TOTP(segredo), int(time.time()) // 30, _limpo(codigo)
    return next((p for p in (agora, agora - 1, agora + 1)
                 if hmac.compare_digest(totp.generate_otp(p), codigo)), None)


def conferir(db: Session, u: m.Usuario, codigo: str) -> str | None:
    """Confere e consome o código. Devolve "aplicativo", "reserva" ou None. Nenhum código vale duas vezes."""
    db.refresh(u, with_for_update=True)     # dois pedidos juntos com o mesmo código: só um passa
    if not ativa(u):
        return None
    passo = _passo_do_codigo(cofre().decifrar(u.totp_segredo).decode(), codigo)
    if passo is not None:
        if passo <= (u.totp_ultimo_passo or 0):
            return None
        u.totp_ultimo_passo = passo
        return "aplicativo"
    resumo = _resumo(codigo)
    if resumo in (u.codigos_reserva or []):
        u.codigos_reserva = [r for r in u.codigos_reserva if r != resumo]
        return "reserva"
    return None


# ------------------------------------------------------------------ limite de tentativas
def _falhas(db: Session, acao: str, *filtros) -> int:
    return db.scalar(select(func.count()).select_from(m.Acesso).where(
        m.Acesso.acao == acao, m.Acesso.em > m.agora() - JANELA, *filtros)) or 0


def _desde_o_ultimo_login(u: m.Usuario, *tambem: str):
    """Depois de entrar com sucesso, os erros anteriores deixam de contar."""
    ultimo = select(func.max(m.Acesso.id)).where(
        m.Acesso.usuario_id == u.id, m.Acesso.acao.in_(("login", *tambem))).scalar_subquery()
    return or_(ultimo.is_(None), m.Acesso.id > ultimo)


def senha_bloqueada(db: Session, u: m.Usuario | None, ip: str | None) -> bool:
    if ip and _falhas(db, "senha_errada", m.Acesso.ip == ip) >= MAX_SENHA_POR_IP:
        return True
    if not u:
        return False
    # quem trocou a senha pelo e-mail pode entrar logo; os códigos errados da segunda etapa continuam contando
    da_conta = (m.Acesso.usuario_id == u.id, _desde_o_ultimo_login(u, "senha_trocada"))
    return (_falhas(db, "senha_errada", *da_conta, m.Acesso.ip == ip) >= MAX_SENHA_POR_CONTA_E_IP
            or _falhas(db, "senha_errada", *da_conta) >= MAX_SENHA_POR_CONTA)


def codigo_bloqueado(db: Session, u: m.Usuario) -> bool:
    return _falhas(db, "codigo_errado", m.Acesso.usuario_id == u.id, _desde_o_ultimo_login(u)) >= MAX_CODIGO_POR_CONTA
