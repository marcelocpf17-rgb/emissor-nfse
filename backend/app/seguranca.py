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


def _criar(usuario_id: int, versao: int | None, validade: dt.timedelta, uso: str) -> str:
    exp = dt.datetime.now(dt.timezone.utc) + validade
    return jwt.encode({"sub": str(usuario_id), "exp": exp, "v": versao or 0, "uso": uso},
                      config.segredo_sessao, algorithm="HS256")


def _ler(token: str, uso: str) -> tuple[int, int] | None:
    """(id do usuário, versão da sessão), só se o token foi criado para este uso."""
    try:
        d = jwt.decode(token, config.segredo_sessao, algorithms=["HS256"])
        # sessões abertas antes da verificação em duas etapas não têm "uso" nem "v"
        return (int(d["sub"]), int(d.get("v", 0))) if d.get("uso", "sessao") == uso else None
    except (jwt.PyJWTError, KeyError, ValueError):
        return None


def criar_token(usuario_id: int, versao: int | None = 0) -> str:
    return _criar(usuario_id, versao, dt.timedelta(hours=config.horas_sessao), "sessao")


def ler_token(token: str) -> tuple[int, int] | None:
    return _ler(token, "sessao")


def criar_desafio(usuario_id: int, versao: int | None) -> str:
    """Prova de que a senha já foi conferida; só serve para mandar o código da segunda etapa."""
    return _criar(usuario_id, versao, dt.timedelta(minutes=5), "segunda_etapa")


def ler_desafio(token: str) -> tuple[int, int] | None:
    return _ler(token, "segunda_etapa")


def criar_acesso_pdf(usuario_id: int, versao: int | None, nota_id: int) -> str:
    """Endereço temporário do PDF de uma única nota (a aba do navegador não manda o cabeçalho da sessão)."""
    return _criar(usuario_id, versao, dt.timedelta(minutes=30), f"pdf:{nota_id}")


def ler_acesso_pdf(token: str, nota_id: int) -> tuple[int, int] | None:
    return _ler(token, f"pdf:{nota_id}")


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
