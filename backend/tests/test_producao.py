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
