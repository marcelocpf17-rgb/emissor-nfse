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


def completar_colunas(motor_):
    """Migração mínima: cria colunas novas em tabelas já existentes (até entrar o Alembic)."""
    from sqlalchemy import inspect, text
    insp = inspect(motor_)
    with motor_.begin() as con:
        for tabela in Base.metadata.sorted_tables:
            if not insp.has_table(tabela.name):
                continue
            existentes = {c["name"] for c in insp.get_columns(tabela.name)}
            for col in tabela.columns:
                if col.name not in existentes:
                    tipo = col.type.compile(dialect=motor_.dialect)
                    con.execute(text(f'ALTER TABLE {tabela.name} ADD COLUMN {col.name} {tipo}'))
    # índices novos (inclusive os únicos) em tabelas que já existiam
    for tabela in Base.metadata.sorted_tables:
        if insp.has_table(tabela.name):
            for indice in tabela.indexes:
                indice.create(motor_, checkfirst=True)
