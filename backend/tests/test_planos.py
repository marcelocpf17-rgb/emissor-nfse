"""Planos: só Notas, só Financeiro e os dois; e o que muda quando a empresa contrata o outro módulo."""
import datetime as dt

import pytest

from app import db as dbmod
from app import models as m
from app import planos as L
from app.config import config
from app.pendencias import hoje

HOJE = hoje()
MES = f"{HOJE:%Y-%m}"
ONTEM = HOJE - dt.timedelta(days=1)


@pytest.fixture
def base(empresa_pronta):
    api, cli, srv = empresa_pronta

    def plano(novo, crua=False):
        with dbmod.Sessao() as db:
            e = db.query(m.Empresa).one()
            if crua:                    # como se a empresa tivesse nascido neste plano
                e.plano, e.financeiro_desde, e.notas_desde = novo, None, None
                db.commit()
            else:
                L.mudar(db, e, novo, 1, None)

    def emitir(**k):
        return api.post("/api/notas", json={"cliente_id": cli["id"], "servico_id": srv["id"], "valor": "150.00",
                                            "ciente_pendencias": True, **k})

    def vender(**k):
        return api.post("/api/vendas", json={"cliente_id": cli["id"], "servico_id": srv["id"], "descricao": "ECNPJ A1",
                                             "valor": "150.00", "data": str(HOJE), "vencimento": str(HOJE), **k})
    return api, plano, emitir, vender


def alertas(api):
    return " ".join(api.get("/api/painel").json()["alertas"])


def test_empresa_nova_e_empresa_antiga(api, monkeypatch):
    monkeypatch.setattr(config, "plano_inicial", "notas")
    assert api.get("/api/eu").json()["modulos"] == ["notas"]
    api.put("/api/empresa", json={"cnpj": "36565605000177", "razao_social": "TESTE", "cod_municipio": "5300108", "op_simples": 3})
    assert api.get("/api/eu").json()["plano"] == "notas"
    with dbmod.Sessao() as db:
        db.query(m.Empresa).one().plano = None      # cadastrada antes dos planos
        db.commit()
    assert api.get("/api/eu").json()["modulos"] == ["financeiro", "notas"]


def test_so_notas_emite_sem_venda_e_nao_abre_o_financeiro(base):
    api, plano, emitir, vender = base
    v = vender(prestado_em=str(HOJE)).json()
    plano("notas")
    assert emitir().json()["situacao"] == "autorizada"
    for c in ("/vendas", "/banco", "/margem", f"/financeiro/resumo?mes={MES}", f"/lancamentos?mes={MES}", "/nota-automatica"):
        assert api.get(f"/api{c}").status_code == 403, c
    assert vender().status_code == 403
    assert emitir(venda_id=v["id"]).status_code == 403
    assert "venda" not in alertas(api)


def test_so_financeiro_vende_sem_cobrar_nota(base):
    api, plano, emitir, vender = base
    antiga = emitir().json()
    plano("financeiro")
    v = vender(prestado_em=str(HOJE)).json()
    assert v["nota_devida"] is False
    api.post(f"/api/vendas/{v['id']}/recebimento", json={"data": str(HOJE)})
    assert api.get("/api/vendas?situacao=nota_devida").json() == []
    assert api.get(f"/api/financeiro/resumo?mes={MES}").json()["notas_devidas"]["quantidade"] == 0
    assert [x["nota"] for x in api.get(f"/api/financeiro/movimentacao?mes={MES}").json()] == [None]
    p = api.get("/api/painel").json()
    assert "nota" not in " ".join(p["alertas"]) and p["pendencias"] == []
    assert emitir().status_code == 403
    assert api.post("/api/notas/previa", json={"cliente_id": 1, "servico_id": 1, "valor": "1"}).status_code == 403
    assert api.put("/api/nota-automatica", json={"ligada": True}).status_code == 403
    # a nota já emitida é documento fiscal: continua acessível, e dá para corrigir e cancelar
    assert api.get("/api/eu").json()["tem_notas"]
    assert api.get(f"/api/notas/{antiga['id']}/xml").status_code == 200
    nova = api.post(f"/api/notas/{antiga['id']}/substituir", json={
        "cliente_id": antiga["cliente_id"], "servico_id": antiga["servico_id"], "valor": "150.00", "descricao": "Corrigida",
        "motivo": "Correção da descrição do serviço", "ciente_pendencias": True}).json()
    assert nova["situacao"] == "autorizada", nova
    r = api.post(f"/api/notas/{nova['id']}/cancelar", json={"codigo": "2", "motivo": "Serviço não foi prestado ao cliente"})
    assert r.json()["situacao"] == "cancelada", r.text


def test_financeiro_contratado_depois_vale_a_partir_da_contratacao(base):
    api, plano, emitir, _ = base
    plano("notas", crua=True)
    antes = emitir().json()
    plano("completo")
    nova = emitir(valor="200.00").json()
    r = api.post(f"/api/notas/{antes['id']}/substituir", json={
        "cliente_id": antes["cliente_id"], "servico_id": antes["servico_id"], "valor": "150.00", "descricao": "Corrigida",
        "motivo": "Correção da descrição do serviço", "ciente_pendencias": True}).json()
    # a substituta de uma nota antiga também é antiga
    assert {n["id"]: n["anterior"] for n in api.get("/api/vendas/notas-sem-venda").json()} == {r["id"]: True, nova["id"]: False}
    assert api.get("/api/vendas").json() == []                  # nada vira venda sozinho
    assert api.get(f"/api/financeiro/resumo?mes={MES}").json()["recebido"] == "0.00"
    v = api.post("/api/vendas/da-nota", json={"nota_id": r["id"]}).json()       # mas pode ser trazida, já com a nota
    assert v["nota"]["id"] == r["id"] and not v["nota_devida"]


def test_notas_contratadas_depois_nao_cobram_o_passado(base):
    api, plano, emitir, vender = base
    plano("financeiro", crua=True)
    antiga = vender(prestado_em=str(ONTEM)).json()
    plano("completo")
    nova = vender(prestado_em=str(HOJE)).json()
    assert not api.get(f"/api/vendas/{antiga['id']}").json()["nota_devida"] and nova["nota_devida"]
    assert [v["id"] for v in api.get("/api/vendas?situacao=nota_devida").json()] == [nova["id"]]
    assert "1 venda(s) com serviço prestado" in alertas(api)
    r = emitir(venda_id=antiga["id"], competencia=str(ONTEM))   # ainda dá para emitir à mão
    assert r.json()["situacao"] == "autorizada", r.text


def test_nota_automatica_nao_sai_para_servico_anterior(base, monkeypatch):
    from app import nota_automatica as N
    api, plano, _, vender = base
    plano("financeiro", crua=True)
    antiga = vender(prestado_em=str(ONTEM)).json()
    plano("completo")
    assert api.put("/api/nota-automatica", json={"ligada": True, "quando": "venda"}).json()["ligada"]
    api.put(f"/api/vendas/{antiga['id']}", json={**{k: antiga[k] for k in (
        "cliente_id", "servico_id", "descricao", "valor", "data", "vencimento", "prestado_em")}, "nota_quando": "venda"})
    vender(prestado_em=str(HOJE))
    plano("notas")
    with dbmod.Sessao() as db:
        assert N.rodada(db) == 0            # sem o financeiro, a fila não emite
    assert api.get("/api/notas").json() == []


def test_servico_sem_codigo_fiscal(base):
    api, plano, emitir, _ = base
    s = {"nome": "Consultoria", "descricao": "Consultoria mensal"}
    assert api.post("/api/servicos", json=s).status_code == 400
    plano("financeiro")
    novo = api.post("/api/servicos", json=s)
    assert novo.status_code == 200, novo.text
    assert all(not x["pendencias"] and not x["avisos_codigos"] for x in api.get("/api/servicos").json())
    plano("completo")
    r = emitir(servico_id=novo.json()["id"])
    assert r.status_code == 400 and "código de tributação" in r.text
    previa = api.post("/api/notas/previa", json={"cliente_id": 1, "servico_id": novo.json()["id"], "valor": "10"}).json()
    assert not previa["ok"] and "código de tributação" in previa["mensagens"][0]
    assert any(p["campo"] == "cod_trib_nac" for p in api.get("/api/painel").json()["pendencias"])


def test_banco_para_sem_o_financeiro(base, monkeypatch):
    from app import banco as B
    api, plano, _, _ = base
    with dbmod.Sessao() as db:
        db.add(m.ConexaoInter(empresa_id=1, client_id_cifrado=b"", segredo_cifrado=b"", certificado_cifrado=b"",
                              chave_cifrada=b"", validade=m.agora(), segredo_aviso="x", extrato_desde=HOJE))
        db.commit()
    lidas = []
    monkeypatch.setattr(B, "sincronizar", lambda db, con: lidas.append(con.empresa_id))
    plano("notas")
    with dbmod.Sessao() as db:
        B.rodada(db)
    assert lidas == [] and "Inter" not in alertas(api)
    plano("completo")
    with dbmod.Sessao() as db:
        B.rodada(db)
    assert lidas == [1]


def test_so_a_administracao_muda_planos(base, monkeypatch):
    api, *_ = base
    assert api.get("/api/admin/empresas").status_code == 403        # lista vazia: ninguém administra
    monkeypatch.setattr(config, "admin_cnpjs", "36.565.605/0001-77")
    assert api.get("/api/eu").json()["administrador"]
    dono = dict(api.headers)
    tok = api.post("/api/auth/cadastro", json={"aceite_termos": True, "nome": "Cliente", "email": "cliente@exemplo.com", "senha": "senha-forte-2"}).json()["token"]
    api.headers["Authorization"] = f"Bearer {tok}"
    api.put("/api/empresa", json={"cnpj": "11222333000181", "razao_social": "CLIENTE", "cod_municipio": "5300108", "op_simples": 3})
    assert api.get("/api/admin/empresas").status_code == 403
    assert api.put("/api/admin/empresas/2/plano", json={"plano": "completo"}).status_code == 403
    api.headers.update(dono)
    assert api.put("/api/admin/empresas/2/plano", json={"plano": "notas"}).json()["plano"] == "notas"
    assert api.put("/api/admin/empresas/1/plano", json={"plano": "notas"}).status_code == 400     # a própria empresa
    assert api.put("/api/admin/empresas/2/plano", json={"plano": "outro"}).status_code == 422
    assert {e["cnpj"]: e["plano"] for e in api.get("/api/admin/empresas").json()} == {
        "36565605000177": "completo", "11222333000181": "notas"}


def test_empresa_que_administra_tem_sempre_os_dois(base, monkeypatch):
    api, plano, *_ = base
    plano("notas", crua=True)
    monkeypatch.setattr(config, "admin_cnpjs", "36565605000177")
    assert api.get("/api/eu").json()["plano"] == "completo"
