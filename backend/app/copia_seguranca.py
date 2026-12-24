"""
Cópia de segurança do banco SQLite, uma por dia, conferida depois de feita.

A cópia usa o recurso de backup do próprio SQLite, que é seguro com o site no ar. Ela fica no mesmo
disco e protege de erro de programa ou de uma atualização que dê errado. Contra a perda do disco
valem as cópias do disco inteiro feitas pela hospedagem (workflow "Cópia de segurança").

  python -m app.copia_seguranca                 faz uma cópia agora
  python -m app.copia_seguranca --conferir ARQ  confere um arquivo e mostra quantos registros ele tem
"""
import argparse
import datetime as dt
import logging
import os
import sqlite3
import sys
from pathlib import Path

from .config import config

log = logging.getLogger("drux.copia")
INTERVALO = dt.timedelta(hours=24)
MANTER = 7


class ErroCopia(Exception):
    pass


def arquivo_do_banco() -> Path | None:
    """O arquivo do SQLite, ou None quando o banco é outro ou fica só na memória."""
    caminho = config.banco.removeprefix("sqlite:///")
    return Path(caminho) if config.banco.startswith("sqlite:///") and caminho not in ("", ":memory:") else None


def _abrir(arquivo: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"{arquivo.resolve().as_uri()}?mode=ro", uri=True, timeout=30)


def conferir(arquivo: Path) -> dict[str, int]:
    """Lê o arquivo inteiro, confere se está íntegro e devolve quantos registros há em cada tabela."""
    try:
        con = _abrir(arquivo)
        try:
            resultado = con.execute("PRAGMA integrity_check").fetchone()[0]
            if resultado != "ok":
                raise ErroCopia(f"{arquivo.name}: arquivo danificado ({resultado})")
            tabelas = [t for (t,) in con.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
            if "empresas" not in tabelas:
                raise ErroCopia(f"{arquivo.name}: não é um banco do Drux")
            return {t: con.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0] for t in tabelas}
        finally:
            con.close()
    except sqlite3.DatabaseError as ex:
        raise ErroCopia(f"{arquivo.name}: {ex}") from ex


def copias(banco: Path) -> list[Path]:
    """Da mais antiga para a mais nova (a data está no nome)."""
    return sorted((banco.parent / "copias").glob("drux-*.db"))


def fazer(banco: Path) -> Path:
    pasta = banco.parent / "copias"
    pasta.mkdir(mode=0o700, exist_ok=True)
    final = pasta / f"drux-{dt.datetime.now(dt.timezone.utc):%Y%m%d-%H%M%S}.db"
    parcial = final.with_suffix(".parcial")
    try:
        origem, destino = _abrir(banco), sqlite3.connect(parcial)
        try:
            origem.backup(destino)
        finally:
            destino.close()
            origem.close()
        conferir(parcial)
        os.chmod(parcial, 0o600)
        parcial.rename(final)       # só ganha o nome definitivo depois de conferida
    except sqlite3.Error as ex:
        raise ErroCopia(str(ex)) from ex
    finally:
        parcial.unlink(missing_ok=True)
    for velha in copias(banco)[:-MANTER]:
        velha.unlink()
    return final


def fazer_se_preciso() -> Path | None:
    """Uma cópia por dia. Uma falha aqui fica no registro, mas não derruba o site."""
    banco = arquivo_do_banco()
    if not banco or not banco.is_file():
        return None
    try:
        ultima = copias(banco)[-1:]
        if ultima:
            feita = dt.datetime.fromtimestamp(ultima[0].stat().st_mtime, dt.timezone.utc)
            if dt.datetime.now(dt.timezone.utc) - feita < INTERVALO:
                return None
        nova = fazer(banco)
        log.info("cópia de segurança feita: %s", nova.name)
        return nova
    except (ErroCopia, OSError):
        log.exception("a cópia de segurança falhou")
        return None


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Faz ou confere uma cópia de segurança do Drux.")
    ap.add_argument("--conferir", type=Path, metavar="ARQUIVO")
    a = ap.parse_args()
    try:
        alvo = a.conferir
        if not alvo:
            banco_ = arquivo_do_banco()
            if not banco_ or not banco_.is_file():
                raise ErroCopia("o banco em uso não é um arquivo SQLite")
            alvo = fazer(banco_)
        totais = conferir(alvo)
    except ErroCopia as ex:
        sys.exit(f"FALHOU: {ex}")
    print(f"{alvo}: íntegro")
    for tabela, n in totais.items():
        print(f"  {tabela}: {n}")
