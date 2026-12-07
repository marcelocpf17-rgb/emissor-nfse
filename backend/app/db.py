from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import config


class Base(DeclarativeBase):
    pass


def criar_motor(url: str):
    if url.startswith("sqlite:///"):
        from pathlib import Path
        Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
        return create_engine(url, connect_args={"check_same_thread": False})
    return create_engine(url, pool_pre_ping=True)


motor = criar_motor(config.banco)
Sessao = sessionmaker(bind=motor, expire_on_commit=False)


def obter_sessao():
    s = Sessao()
    try:
        yield s
    finally:
        s.close()
