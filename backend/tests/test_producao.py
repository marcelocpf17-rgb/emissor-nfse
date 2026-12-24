"""Nota com validade jurídica só sai para empresa liberada pelo CNPJ."""
import pytest
from conftest import CNPJ


@pytest.mark.parametrize("geral, cnpjs, liberada", [
    (False, "", False), (False, CNPJ, False), (True, "", False), (True, "11222333000181", False),
    (True, f"11222333000181, 36.565.605/0001-77", True)])
def test_so_a_empresa_da_lista_emite_em_producao(empresa_pronta, monkeypatch, geral, cnpjs, liberada):
    from app.config import config
    api, cli, srv = empresa_pronta
    monkeypatch.setattr(config, "permitir_producao", geral)
    monkeypatch.setattr(config, "producao_cnpjs", cnpjs)
    assert api.put("/api/empresa/ambiente", json={"ambiente": "producao"}).status_code == 200
    r = api.post("/api/notas", json={"cliente_id": cli["id"], "servico_id": srv["id"], "valor": "1.00"})
    if liberada:
        assert r.status_code == 200, r.text
    else:
        assert r.status_code == 400 and "não foi liberada para esta empresa" in r.text
        assert api.get("/api/notas").json() == []


def test_competencia_vai_na_nota_e_nao_pode_ser_futura(empresa_pronta):
    import datetime as dt
    from app.motor import dps as D
    api, cli, srv = empresa_pronta
    corpo = {"cliente_id": cli["id"], "servico_id": srv["id"], "valor": "1.00"}
    ontem = (D.hoje() - dt.timedelta(days=1)).isoformat()
    n = api.post("/api/notas", json={**corpo, "competencia": ontem}).json()
    assert n["competencia"] == ontem
    from app import models as m
    from app.db import Sessao
    with Sessao() as db:
        assert f"<dCompet>{ontem}</dCompet>".encode() in db.get(m.Nota, n["id"]).xml_dps
    amanha = (D.hoje() + dt.timedelta(days=1)).isoformat()
    r = api.post("/api/notas", json={**corpo, "competencia": amanha})
    assert r.status_code == 400 and "depois de hoje" in r.text


def test_repetir_o_envio_da_tela_nao_gera_outra_nota(empresa_pronta):
    api, cli, srv = empresa_pronta
    corpo = {"cliente_id": cli["id"], "servico_id": srv["id"], "valor": "1.00", "chave_pedido": "tela-0123456789"}
    a, b = api.post("/api/notas", json=corpo).json(), api.post("/api/notas", json=corpo).json()
    assert a["id"] == b["id"] and len(api.get("/api/notas").json()) == 1
