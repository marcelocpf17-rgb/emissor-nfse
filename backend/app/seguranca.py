"""Senhas, sessão (JWT) e cofre do certificado (criptografia Fernet)."""
import datetime as dt

import bcrypt
import jwt
from cryptography.fernet import Fernet

from .config import config


def hash_senha(senha: str) -> str:
    return bcrypt.hashpw(senha.encode(), bcrypt.gensalt()).decode()


def confere_senha(senha: str, hash_: str) -> bool:
    try:
        return bcrypt.checkpw(senha.encode(), hash_.encode())
    except ValueError:
        return False


def criar_token(usuario_id: int) -> str:
    exp = dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=config.horas_sessao)
    return jwt.encode({"sub": str(usuario_id), "exp": exp}, config.segredo_sessao, algorithm="HS256")


def ler_token(token: str) -> int | None:
    try:
        return int(jwt.decode(token, config.segredo_sessao, algorithms=["HS256"])["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        return None


class Cofre:
    """Cifra o .pfx e a senha antes de gravar. Em produção a chave vem do KMS."""

    def __init__(self, chave: str):
        if not chave:
            raise RuntimeError("Defina NFSE_CHAVE_COFRE (gere com: python -m app.gerar_chave).")
        self._f = Fernet(chave.encode())

    def cifrar(self, dados: bytes) -> bytes:
        return self._f.encrypt(dados)

    def decifrar(self, dados: bytes) -> bytes:
        return self._f.decrypt(dados)


def cofre() -> Cofre:
    return Cofre(config.chave_cofre)
