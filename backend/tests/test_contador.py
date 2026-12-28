"""Contador convidado: convite, acesso só de consulta e conferência dos códigos de cada serviço."""
import datetime as dt

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import codigos_fiscais as K
from app import db as dbmod
from app import models as m
from app.main import app
from test_contas import caixa, link  # noqa: F401

CONTADOR = "contadora@exemplo.com"


def dono(api):
    with dbmod.Sessao() as s:
        s.scalar(select(m.Usuario).where(m.Usuario.email == "teste@exemplo.com")).email_confirmado_em = m.agora()
        s.commit()
    return api


def conta(email, nome="Contadora"):
    c = TestClient(app)
    r = c.post("/api/auth/cadastro", json={"aceite_termos": True, "nome": nome, "email": email, "senha": "senha-forte-9"})
    c.headers["Authorization"] = f"Bearer {r.json()['token']}"
    return c


def convidar(api, caixa, email=CONTADOR):  # noqa: F811
    r = api.post("/api/contador/convites", json={"email": email})
    assert r.status_code == 200, r.text
    return link(next(x for x in reversed(caixa) if x["To"] == email.lower()), "/convite")


@pytest.fixture
def com_contador(empresa_pronta, caixa):  # noqa: F811
    api, cli, srv = empresa_pronta
    segredo = convidar(dono(api), caixa)
    c = conta(CONTADOR)
    r = c.post("/api/convite/aceitar", json={"link": segredo, "crc": "crc df 012345/o-1"})
    assert r.status_code == 200, r.text
    return api, c, cli, srv


def servico(c):
    return c.get("/api/servicos").json()[0]


def responder(c, resultado="conferido", observacao=None, impressao=None):
    s = servico(c)
    return c.post(f"/api/servicos/{s['id']}/conferencia", json={
        "resultado": resultado, "observacao": observacao, "impressao": impressao or s["conferencia"]["impressao"]})


# ------------------------------------------------------------------ convite
def test_convite_so_serve_para_o_email_convidado_e_uma_vez(empresa_pronta, caixa):  # noqa: F811
    api, *_ = empresa_pronta
    segredo = convidar(dono(api), caixa, "Contadora@Exemplo.com")
    texto = next(x for x in caixa if x["To"] == CONTADOR).get_content()
    assert "EMPRESA TESTE LTDA" in texto and "36565605000177" in texto
    visto = TestClient(app).post("/api/convite/ver", json={"link": segredo}).json()
    assert visto["empresa"] == "EMPRESA TESTE LTDA" and visto["email"] == CONTADOR
    intruso, c = conta("outro@exemplo.com"), conta(CONTADOR)
    assert intruso.post("/api/convite/aceitar", json={"link": segredo, "crc": "DF-012345/O-1"}).status_code == 403
    assert c.post("/api/convite/aceitar", json={"link": segredo, "crc": "12"}).status_code == 400
    assert c.post("/api/convite/aceitar", json={"link": segredo, "crc": "DF-012345/O-1"}).status_code == 200
    assert c.post("/api/convite/aceitar", json={"link": segredo, "crc": "DF-012345/O-1"}).status_code == 400
    eu = c.get("/api/eu").json()
    assert eu["perfil"] == "contador" and eu["tem_empresa"] and not eu["falta_confirmar_email"]
    lista = api.get("/api/contador").json()
    assert lista["convites"] == [] and lista["contadores"][0]["crc"] == "DF-012345/O-1"
    with dbmod.Sessao() as s:
        assert all(segredo not in (x.resumo, x.email) for x in s.scalars(select(m.Convite)))


def test_convite_novo_cancela_o_anterior_e_vencido_ou_cancelado_nao_abre(empresa_pronta, caixa):  # noqa: F811
    api, *_ = empresa_pronta
    velho, novo = convidar(dono(api), caixa), convidar(api, caixa)
    ver = lambda x: api.post("/api/convite/ver", json={"link": x}).status_code  # noqa: E731
    assert (ver(velho), ver(novo), ver("inventado")) == (400, 200, 400)
    with dbmod.Sessao() as s:
        s.scalar(select(m.Convite).where(m.Convite.encerrado_em.is_(None))).expira_em = m.agora() - dt.timedelta(seconds=1)
        s.commit()
    assert ver(novo) == 400 and api.get("/api/contador").json()["convites"][0]["vencido"]
    outro = convidar(api, caixa)
    aberto, = api.get("/api/contador").json()["convites"]
    assert api.delete(f"/api/contador/convites/{aberto['id']}").status_code == 200
    assert ver(outro) == 400


def test_quem_pode_convidar(empresa_pronta, caixa):  # noqa: F811
    api, *_ = empresa_pronta
    assert api.post("/api/contador/convites", json={"email": CONTADOR}).status_code == 403      # e-mail por confirmar
    dono(api)
    assert api.post("/api/contador/convites", json={"email": "teste@exemplo.com"}).status_code == 400   # ele mesmo
    for i in range(10):
        convidar(api, caixa, f"c{i}@exemplo.com")
    assert api.post("/api/contador/convites", json={"email": CONTADOR}).status_code == 400


def test_falha_no_envio_nao_deixa_convite_aberto(empresa_pronta, caixa, monkeypatch):  # noqa: F811
    from app import contas
    api, *_ = empresa_pronta
    monkeypatch.setattr(contas, "enviar", lambda msg: "Não deu.")
    assert dono(api).post("/api/contador/convites", json={"email": CONTADOR}).status_code == 502
    assert api.get("/api/contador").json()["convites"] == []


@pytest.mark.parametrize("texto,certo", [("DF-012345/O-1", "DF-012345/O-1"), ("crc sp 123456/O", "SP-123456/O"),
                                         ("1SP123456/O-8", "1SP-123456/O-8"), ("XX-012345", None), ("012345", None), ("MG-98765", "MG-98765")])
def test_formato_do_crc(texto, certo):
    from app.contador import crc_valido
    assert crc_valido(texto) == certo


# ------------------------------------------------------------------ acesso
def test_contador_ve_mas_nao_muda_nada(com_contador):
    api, c, cli, srv = com_contador
    for rota in ("/empresa", "/clientes", "/servicos", "/notas", "/painel", "/certificado"):
        assert c.get(f"/api{rota}").status_code == 200, rota
    novo = {k: v for k, v in srv.items() if k != "id"}
    empresa = api.get("/api/empresa").json()
    for metodo, rota, corpo in [("post", "/clientes", {"nome": "Novo"}), ("put", f"/clientes/{cli['id']}", {"nome": "Trocado"}),
                                ("delete", f"/clientes/{cli['id']}", None), ("post", "/servicos", novo),
                                ("put", f"/servicos/{srv['id']}", novo), ("delete", f"/servicos/{srv['id']}", None),
                                ("post", "/notas/1/email", {}), ("put", "/empresa", empresa), ("get", "/contador", None),
                                ("post", "/contador/convites", {"email": "x@exemplo.com"})]:
        r = c.request(metodo.upper(), f"/api{rota}", json=corpo)
        assert r.status_code == 403, (rota, r.text)
    assert api.get("/api/clientes").json()[0]["nome"] == cli["nome"]


def test_tirar_o_acesso_vale_na_hora_e_mantem_o_historico(com_contador):
    api, c, *_ = com_contador
    responder(c)
    pessoa = api.get("/api/contador").json()["contadores"][0]
    assert api.delete(f"/api/contador/{pessoa['id']}").status_code == 200
    assert c.get("/api/servicos").status_code == 409 and c.get("/api/empresa").json() is None
    assert c.get("/api/eu").json()["tem_empresa"] is False
    assert servico(api)["conferencia"]["situacao"] == "conferido"
    dono_id = api.get("/api/empresas").json() and _id("teste@exemplo.com")
    assert api.delete(f"/api/contador/{dono_id}").status_code == 404           # não serve para tirar o dono


def _id(email):
    with dbmod.Sessao() as s:
        return s.scalar(select(m.Usuario.id).where(m.Usuario.email == email))


def test_contador_sai_e_volta_para_a_empresa_dele(com_contador):
    api, c, *_ = com_contador
    propria = c.post("/api/empresas", json={"cnpj": "11222333000181", "razao_social": "ESCRITORIO", "cod_municipio": "5300108",
                                            "op_simples": 3}).json()
    assert propria["razao_social"] == "ESCRITORIO"
    lista = {e["razao_social"]: e for e in c.get("/api/empresas").json()}
    assert lista["EMPRESA TESTE LTDA"]["perfil"] == "contador" and lista["ESCRITORIO"]["perfil"] == "dono"
    c.put("/api/empresa/ativa", json={"empresa_id": lista["EMPRESA TESTE LTDA"]["id"]})
    assert c.delete("/api/contador/eu").status_code == 200
    assert c.get("/api/empresa").json()["razao_social"] == "ESCRITORIO"
    assert api.delete("/api/contador/eu").status_code == 404                   # o dono não sai por aqui


def test_aba_aberta_em_outra_empresa_nao_grava_na_errada(empresa_pronta):
    api, *_ = empresa_pronta
    primeira = api.get("/api/eu").json()["empresa_id"]
    dados = api.get("/api/empresa").json()
    api.post("/api/empresas", json={"cnpj": "11222333000181", "razao_social": "SEGUNDA", "cod_municipio": "5300108", "op_simples": 3})
    velha = {"X-Empresa": str(primeira)}
    assert api.post("/api/clientes", json={"nome": "Novo"}, headers=velha).status_code == 412
    assert api.put("/api/empresa", json=dados, headers=velha).status_code == 412
    assert api.get("/api/empresa").json()["razao_social"] == "SEGUNDA" and api.get("/api/clientes").json() == []
    assert api.put("/api/empresa/ativa", json={"empresa_id": primeira}, headers=velha).status_code == 200


# ------------------------------------------------------------------ conferência
def test_confirma_e_qualquer_mudanca_fiscal_pede_nova_conferencia(com_contador):
    api, c, _, srv = com_contador
    assert servico(api)["conferencia"]["situacao"] == "sem"
    assert any("Esperam a sua conferência" in a for a in c.get("/api/painel").json()["alertas"])
    assert responder(api).status_code == 403                                   # a empresa não confirma por ele
    r = responder(c).json()
    assert r["situacao"] == "conferido" and r["nome"] == "Contadora" and r["crc"] == "DF-012345/O-1"
    assert not any("conferência" in a for a in c.get("/api/painel").json()["alertas"])
    novo = {k: v for k, v in srv.items() if k != "id"}
    editar = lambda **d: api.put(f"/api/servicos/{srv['id']}", json={**novo, **d})  # noqa: E731
    editar(nome="Outro nome", valor_padrao="99.90")
    assert servico(api)["conferencia"]["situacao"] == "conferido"              # nome e preço não são fiscais
    editar(aliquota_iss="2.00")
    assert servico(api)["conferencia"]["situacao"] == "rever"
    assert any("nova conferência" in a for a in api.get("/api/painel").json()["alertas"])
    editar()
    assert servico(api)["conferencia"]["situacao"] == "conferido"              # voltou ao que ele viu
    api.put("/api/empresa", json={**api.get("/api/empresa").json(), "op_simples": 1, "apuracao_lucro": "presumido"})
    assert servico(api)["conferencia"]["situacao"] == "rever"                  # o regime muda a tributação


def test_nao_confirma_o_que_mudou_enquanto_ele_olhava(com_contador):
    api, c, _, srv = com_contador
    vista = servico(c)["conferencia"]["impressao"]
    api.put(f"/api/servicos/{srv['id']}", json={**{k: v for k, v in srv.items() if k != "id"}, "cod_nbs": "115022000"})
    assert responder(c, impressao=vista).status_code == 409
    assert servico(api)["conferencia"]["situacao"] == "sem"


def test_pede_correcao_e_a_empresa_ve_o_recado(com_contador):
    api, c, _, srv = com_contador
    assert responder(c, "corrigir", "  ").status_code == 400
    assert responder(c, "corrigir", "Usar outro NBS.").status_code == 200
    assert servico(api)["conferencia"]["observacao"] == "Usar outro NBS."
    assert any("pediu correção" in a for a in api.get("/api/painel").json()["alertas"])
    api.put(f"/api/servicos/{srv['id']}", json={**{k: v for k, v in srv.items() if k != "id"}, "cod_nbs": "115022000"})
    assert servico(c)["conferencia"]["situacao"] == "rever"
    assert not any("pediu correção" in a for a in api.get("/api/painel").json()["alertas"])


def test_mudanca_na_tabela_oficial_pede_nova_conferencia(com_contador):
    api, c, _, srv = com_contador
    responder(c)
    with dbmod.Sessao() as s:
        r = K.registro(s)
        r.removidas = {f"010302|{srv['cod_nbs']}|c|000001": (m.agora() + dt.timedelta(seconds=1)).isoformat()}
        s.commit()
    assert "tabela oficial" in servico(api)["conferencia"]["motivo"]


def test_nao_confirma_codigo_que_o_portal_recusa(com_contador):
    api, c, _, srv = com_contador
    with dbmod.Sessao() as s:
        s.get(m.Servico, srv["id"]).cod_nbs = "999999999"
        s.commit()
    r = responder(c)
    assert r.status_code == 400 and "E0316" in " ".join(r.json()["detail"]["mensagens"])
    assert responder(c, "corrigir", "NBS não existe.").status_code == 200


def test_servico_de_outra_empresa(com_contador):
    api, c, _, srv = com_contador
    vista = servico(c)["conferencia"]["impressao"]
    c.post("/api/empresas", json={"cnpj": "11222333000181", "razao_social": "ESCRITORIO", "cod_municipio": "5300108", "op_simples": 3})
    r = c.post(f"/api/servicos/{srv['id']}/conferencia", json={"resultado": "conferido", "impressao": vista})
    assert r.status_code == 404
