"""
Base para notas recorrentes, planilha e IA: camada única de operações, várias empresas
por usuário com perfil, aprovação humana antes do envio e chave única por pedido.
"""
from decimal import Decimal

import pytest

from conftest import SENHA_PFX, gerar_pfx

EMPRESA2 = {"cnpj": "60.779.342/0001-83", "razao_social": "SEGUNDA EMPRESA LTDA", "cod_municipio": "5300108",
            "uf": "DF", "op_simples": 3, "reg_ap_trib_sn": 1, "p_tot_trib_sn": "6.00"}


def corpo(cli, srv, valor="1.00", **extra):
    return {"cliente_id": cli["id"], "servico_id": srv["id"], "valor": valor, **extra}


def sessao():
    from app.db import Sessao
    return Sessao()


# ------------------------------------------------------------------ várias empresas
def test_usuario_com_duas_empresas(empresa_pronta):
    api, cli, srv = empresa_pronta
    primeira = api.get("/api/eu").json()["empresa_id"]
    assert api.get("/api/eu").json()["perfil"] == "dono"

    r = api.post("/api/empresas", json=EMPRESA2)
    assert r.status_code == 200, r.text
    empresas = api.get("/api/empresas").json()
    assert len(empresas) == 2 and all(x["perfil"] == "dono" for x in empresas)
    segunda = next(x for x in empresas if x["ativa"])["id"]
    assert segunda != primeira

    # a segunda empresa não enxerga os clientes da primeira
    assert api.get("/api/clientes").json() == []
    assert api.post("/api/notas", json=corpo(cli, srv)).status_code == 404

    r = api.put("/api/empresa/ativa", json={"empresa_id": primeira})
    assert r.status_code == 200 and r.json()["perfil"] == "dono"
    assert len(api.get("/api/clientes").json()) == 1


def test_nao_troca_para_empresa_de_outra_conta(empresa_pronta):
    api, _, _ = empresa_pronta
    minha = api.get("/api/eu").json()["empresa_id"]
    from fastapi.testclient import TestClient
    from app.main import app
    outro = TestClient(app)
    tok = outro.post("/api/auth/cadastro", json={"aceite_termos": True, "nome": "Outra", "email": "outra@exemplo.com",
                                                 "senha": "senha-forte-2"}).json()["token"]
    outro.headers["Authorization"] = f"Bearer {tok}"
    assert outro.put("/api/empresa/ativa", json={"empresa_id": minha}).status_code == 404


def _usuario_com_perfil(api, perfil):
    """Cria outro usuário ligado à empresa atual com o perfil pedido."""
    from fastapi.testclient import TestClient
    from app import models as m
    from app.main import app
    empresa_id = api.get("/api/eu").json()["empresa_id"]
    c = TestClient(app)
    tok = c.post("/api/auth/cadastro", json={"aceite_termos": True, "nome": perfil, "email": f"{perfil}@exemplo.com",
                                             "senha": "senha-forte-3"}).json()["token"]
    c.headers["Authorization"] = f"Bearer {tok}"
    with sessao() as db:
        u = db.query(m.Usuario).filter_by(email=f"{perfil}@exemplo.com").one()
        db.add(m.Vinculo(usuario_id=u.id, empresa_id=empresa_id, perfil=perfil))
        db.commit()
    assert c.put("/api/empresa/ativa", json={"empresa_id": empresa_id}).status_code == 200
    return c


def test_perfil_contador_so_consulta(empresa_pronta, sefin):
    api, cli, srv = empresa_pronta
    assert api.post("/api/notas", json=corpo(cli, srv)).json()["situacao"] == "autorizada"
    contador = _usuario_com_perfil(api, "contador")
    assert len(contador.get("/api/notas").json()) == 1
    r = contador.post("/api/notas", json=corpo(cli, srv))
    assert r.status_code == 403 and "contador" in r.json()["detail"]["mensagens"][0]
    assert contador.put("/api/empresa/ambiente", json={"ambiente": "restrita"}).status_code == 403
    assert contador.post("/api/certificado", files={"arquivo": ("a1.pfx", gerar_pfx())},
                         data={"senha": SENHA_PFX, "consentimento": "true"}).status_code == 403
    assert len(sefin.notas) == 1


def test_contador_nao_muda_cadastros_nem_envia_email(empresa_pronta):
    api, cli, srv = empresa_pronta
    contador, conferente = _usuario_com_perfil(api, "contador"), _usuario_com_perfil(api, "conferente")
    novo = {k: v for k, v in srv.items() if k != "id"}
    for metodo, rota, dados in [("POST", "/clientes", {"nome": "Novo"}), ("PUT", f"/clientes/{cli['id']}", {"nome": "Trocado"}),
                                ("DELETE", f"/clientes/{cli['id']}", None), ("POST", "/servicos", novo),
                                ("PUT", f"/servicos/{srv['id']}", novo), ("DELETE", f"/servicos/{srv['id']}", None),
                                ("POST", "/notas/1/email", {})]:
        assert contador.request(metodo, f"/api{rota}", json=dados).status_code == 403, rota
    assert contador.get("/api/clientes").json()[0]["nome"] == cli["nome"] and len(contador.get("/api/servicos").json()) == 1
    assert conferente.post("/api/clientes", json={"nome": "Novo"}).status_code == 200


def test_aba_aberta_em_outra_empresa_nao_grava_na_errada(empresa_pronta):
    api, *_ = empresa_pronta
    primeira, dados = api.get("/api/eu").json()["empresa_id"], api.get("/api/empresa").json()
    api.post("/api/empresas", json={"cnpj": "11222333000181", "razao_social": "SEGUNDA", "cod_municipio": "5300108", "op_simples": 3})
    velha = {"X-Empresa": str(primeira)}
    assert api.post("/api/clientes", json={"nome": "Novo"}, headers=velha).status_code == 412
    assert api.put("/api/empresa", json=dados, headers=velha).status_code == 412
    assert api.get("/api/empresa").json()["razao_social"] == "SEGUNDA" and api.get("/api/clientes").json() == []
    assert api.put("/api/empresa/ativa", json={"empresa_id": primeira}, headers=velha).status_code == 200


def test_conferente_prepara_e_dono_aprova(empresa_pronta, sefin):
    api, cli, srv = empresa_pronta
    conferente = _usuario_com_perfil(api, "conferente")
    assert conferente.post("/api/notas", json=corpo(cli, srv)).status_code == 403
    prep = conferente.post("/api/notas", json=corpo(cli, srv, aguardar_aprovacao=True))
    assert prep.status_code == 200 and prep.json()["situacao"] == "em_aprovacao"
    assert conferente.post(f"/api/notas/{prep.json()['id']}/aprovar").status_code == 403
    r = api.post(f"/api/notas/{prep.json()['id']}/aprovar")
    assert r.status_code == 200 and r.json()["situacao"] == "autorizada"


def test_conta_antiga_sem_vinculo_continua_funcionando(empresa_pronta):
    api, _, _ = empresa_pronta
    from app import models as m
    with sessao() as db:
        db.query(m.Vinculo).delete()
        db.commit()
    assert api.get("/api/clientes").status_code == 200
    with sessao() as db:
        assert db.query(m.Vinculo).one().perfil == "dono"


# ------------------------------------------------------------------ aprovação antes do envio
def test_nota_preparada_so_vai_para_a_sefin_depois_de_aprovada(empresa_pronta, sefin):
    api, cli, srv = empresa_pronta
    prep = api.post("/api/notas", json=corpo(cli, srv, "50.00", aguardar_aprovacao=True)).json()
    assert prep["situacao"] == "em_aprovacao" and prep["numero_dps"] is None
    assert len(sefin.envios) == 0

    # outra nota emitida no meio usa o próximo número normal: a preparada não reserva número
    direta = api.post("/api/notas", json=corpo(cli, srv)).json()
    assert direta["numero_dps"] == 10 and direta["aprovado_via"] == "tela"

    r = api.post(f"/api/notas/{prep['id']}/aprovar")
    assert r.status_code == 200, r.text
    nota = r.json()
    assert nota["situacao"] == "autorizada" and nota["numero_dps"] == 11 and nota["valor"] == "50.00"
    assert nota["aprovado_em"] and nota["aprovado_via"] == "tela"
    assert len(sefin.notas) == 2
    # a preparada virou a nota emitida: não sobra nada esperando
    assert api.get("/api/notas", params={"situacao": "em_aprovacao"}).json() == []


def test_preparada_pode_ser_descartada(empresa_pronta, sefin):
    api, cli, srv = empresa_pronta
    prep = api.post("/api/notas", json=corpo(cli, srv, aguardar_aprovacao=True)).json()
    assert api.delete(f"/api/notas/{prep['id']}").status_code == 200
    assert api.get("/api/notas").json() == [] and len(sefin.envios) == 0


def test_aprovacao_sem_certificado_mantem_a_preparada(empresa_pronta, sefin):
    api, cli, srv = empresa_pronta
    prep = api.post("/api/notas", json=corpo(cli, srv, aguardar_aprovacao=True)).json()
    from app import models as m
    with sessao() as db:
        for c in db.query(m.Certificado):
            c.ativo = False
        db.commit()
    r = api.post(f"/api/notas/{prep['id']}/aprovar")
    assert r.status_code == 400
    assert api.get(f"/api/notas/{prep['id']}").json()["situacao"] == "em_aprovacao"


def test_pedido_de_ia_sempre_espera_uma_pessoa(empresa_pronta, sefin):
    api, cli, srv = empresa_pronta
    from app import models as m
    from app import operacoes as O
    with sessao() as db:
        u = db.query(m.Usuario).filter_by(email="teste@exemplo.com").one()
        e = db.get(m.Empresa, u.empresa_id)
        ia = O.Contexto(db=db, empresa=e, usuario=u, perfil="dono", origem="ia")
        n = O.emitir(ia, O.Pedido(cli["id"], srv["id"], Decimal("10.00")))
        assert n.situacao == "em_aprovacao" and n.origem == "ia" and len(sefin.envios) == 0
        with pytest.raises(O.ErroPermissao):
            O.aprovar(ia, n)
        with pytest.raises(O.ErroPermissao):
            O.cancelar(ia, n, "1", "Pedido de cancelamento feito pela IA")
        nid = n.id
    nota = api.post(f"/api/notas/{nid}/aprovar").json()
    assert nota["situacao"] == "autorizada" and nota["origem"] == "ia" and nota["aprovado_via"] == "tela"


# ------------------------------------------------------------------ chave única por pedido
def test_mesma_chave_nao_duplica_nota(empresa_pronta, sefin):
    api, cli, srv = empresa_pronta
    a = api.post("/api/notas", json=corpo(cli, srv, chave_pedido="pedido-2026-12-001")).json()
    b = api.post("/api/notas", json=corpo(cli, srv, chave_pedido="pedido-2026-12-001")).json()
    assert a["id"] == b["id"] and a["situacao"] == "autorizada" and len(sefin.notas) == 1

    # pelo cabeçalho padrão Idempotency-Key também
    c = api.post("/api/notas", json=corpo(cli, srv), headers={"Idempotency-Key": "pedido-2026-12-002"}).json()
    d = api.post("/api/notas", json=corpo(cli, srv), headers={"Idempotency-Key": "pedido-2026-12-002"}).json()
    assert c["id"] == d["id"] and len(sefin.notas) == 2


def test_mesma_chave_com_outro_valor_e_recusada(empresa_pronta, sefin):
    api, cli, srv = empresa_pronta
    api.post("/api/notas", json=corpo(cli, srv, chave_pedido="pedido-2026-12-003"))
    r = api.post("/api/notas", json=corpo(cli, srv, "2.00", chave_pedido="pedido-2026-12-003"))
    assert r.status_code == 409 and len(sefin.notas) == 1


def test_chave_vale_tambem_para_preparada(empresa_pronta, sefin):
    api, cli, srv = empresa_pronta
    a = api.post("/api/notas", json=corpo(cli, srv, chave_pedido="recorrencia-7-2026-12",
                                          aguardar_aprovacao=True)).json()
    b = api.post("/api/notas", json=corpo(cli, srv, chave_pedido="recorrencia-7-2026-12",
                                          aguardar_aprovacao=True)).json()
    assert a["id"] == b["id"]
    aprovada = api.post(f"/api/notas/{a['id']}/aprovar").json()
    assert aprovada["chave_pedido"] == "recorrencia-7-2026-12"
    # repetir o pedido depois de aprovado devolve a nota emitida
    c = api.post("/api/notas", json=corpo(cli, srv, chave_pedido="recorrencia-7-2026-12")).json()
    assert c["id"] == aprovada["id"] and len(sefin.notas) == 1


def test_chave_mantida_no_reenvio_de_recusada(empresa_pronta, sefin):
    api, cli, srv = empresa_pronta
    sefin.roteiro = ["E0625"]
    n = api.post("/api/notas", json=corpo(cli, srv, chave_pedido="pedido-2026-12-004")).json()
    assert n["situacao"] == "rejeitada"
    r = api.post(f"/api/notas/{n['id']}/reenviar").json()
    assert r["situacao"] == "autorizada" and r["chave_pedido"] == "pedido-2026-12-004"
