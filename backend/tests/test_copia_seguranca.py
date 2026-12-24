"""Cópia diária do banco e conferência do arquivo."""
import os
import sqlite3
import time

import pytest


@pytest.fixture
def banco(tmp_path, monkeypatch):
    from app.config import config
    arq = tmp_path / "emissor.db"
    con = sqlite3.connect(arq)
    con.execute("CREATE TABLE empresas (id INTEGER PRIMARY KEY, nome TEXT)")
    con.executemany("INSERT INTO empresas (nome) VALUES (?)", [("x" * 500,)] * 200)
    con.commit()
    con.close()
    monkeypatch.setattr(config, "banco", f"sqlite:///{arq}")
    return arq


def test_uma_copia_por_dia_e_igual_ao_banco(banco):
    from app import copia_seguranca as C
    nova = C.fazer_se_preciso()
    assert C.conferir(nova) == C.conferir(banco) == {"empresas": 200}
    assert C.fazer_se_preciso() is None
    ontem = time.time() - 25 * 3600
    os.utime(nova, (ontem, ontem))
    nova.rename(nova.with_name("drux-20200101-000000.db"))
    assert C.fazer_se_preciso() is not None
    assert len(C.copias(banco)) == 2


def test_guarda_so_as_sete_mais_novas(banco):
    from app import copia_seguranca as C
    (banco.parent / "copias").mkdir()
    for d in range(1, 10):
        (banco.parent / "copias" / f"drux-2020010{d}-000000.db").write_bytes(b"x")
    nova = C.fazer(banco)
    assert len(C.copias(banco)) == 7 and C.copias(banco)[-1] == nova


def test_arquivo_danificado_e_acusado(banco):
    from app import copia_seguranca as C
    copia = C.fazer(banco)
    dados = bytearray(copia.read_bytes())
    dados[8192:20000] = b"\xff" * (20000 - 8192)
    copia.write_bytes(dados)
    with pytest.raises(C.ErroCopia):
        C.conferir(copia)


def test_falha_nao_derruba_o_site(banco):
    from app import copia_seguranca as C
    banco.write_bytes(b"isto nao e um banco" * 100)
    assert C.fazer_se_preciso() is None
    assert not list((banco.parent / "copias").iterdir())


def test_banco_em_memoria_nao_tem_copia():
    from app import copia_seguranca as C
    assert C.arquivo_do_banco() is None and C.fazer_se_preciso() is None
