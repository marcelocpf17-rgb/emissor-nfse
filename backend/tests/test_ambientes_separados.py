"""Notas de teste e de produção não se misturam na lista, no painel nem na exportação."""
import io
import zipfile

from conftest import CNPJ


def _trocar(api, ambiente):
    assert api.put("/api/empresa/ambiente", json={"ambiente": ambiente}).status_code == 200


def _ids(api):
    return [n["id"] for n in api.get("/api/notas").json()]


def _exportadas(api):
    r = api.get("/api/exportar", params={"inicio": "2000-01-01", "fim": "2100-01-01"})
    nomes = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
    return r.headers["content-disposition"], [x for x in nomes if x.endswith(".xml")]


def test_cada_ambiente_mostra_so_as_suas_notas(empresa_pronta, sefin, monkeypatch):
    from app.config import config
    monkeypatch.setattr(config, "permitir_producao", True)
    monkeypatch.setattr(config, "producao_cnpjs", CNPJ)
    api, cli, srv = empresa_pronta
    corpo = {"cliente_id": cli["id"], "servico_id": srv["id"], "valor": "10.00"}
    teste = api.post("/api/notas", json=corpo).json()
    sefin.roteiro = ["403"]                      # esta fica aguardando o portal de testes
    parada = api.post("/api/notas", json=corpo).json()
    assert parada["situacao"] == "pendente"
    assert _ids(api) == [parada["id"], teste["id"]]

    _trocar(api, "producao")
    assert _ids(api) == []
    assert _exportadas(api)[1] == []
    painel = api.get("/api/painel").json()
    assert painel["ano"]["quantidade"] == 0 and not any("aguardando" in a for a in painel["alertas"])
    real = api.post("/api/notas", json=corpo).json()
    assert real["situacao"] == "autorizada" and _ids(api) == [real["id"]]
    nome, xmls = _exportadas(api)
    assert "teste" not in nome and len(xmls) == 1

    _trocar(api, "restrita")                     # nada foi apagado: as de teste voltam
    assert _ids(api) == [parada["id"], teste["id"]]
    nome, xmls = _exportadas(api)
    assert "notas-teste-" in nome and len(xmls) == 1
    assert any("1 nota(s) aguardando" in a for a in api.get("/api/painel").json()["alertas"])


def test_nota_de_teste_nao_e_cancelada_nem_substituida_em_producao(empresa_pronta, sefin):
    api, cli, srv = empresa_pronta
    corpo = {"cliente_id": cli["id"], "servico_id": srv["id"], "valor": "10.00"}
    n = api.post("/api/notas", json=corpo).json()
    _trocar(api, "producao")
    motivo = {"codigo": "1", "motivo": "Nota emitida com erro nos dados."}
    for acao, dados in (("cancelar", motivo), ("substituir", {**corpo, **motivo, "codigo": "99"})):
        r = api.post(f"/api/notas/{n['id']}/{acao}", json=dados)
        assert r.status_code == 400 and "ambiente de testes" in r.text, r.text
    assert sefin.eventos == [] and len(sefin.envios) == 1
    _trocar(api, "restrita")
    assert api.post(f"/api/notas/{n['id']}/cancelar", json=motivo).json()["situacao"] == "cancelada"
