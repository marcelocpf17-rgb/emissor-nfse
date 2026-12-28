"""Vendas, recebimentos, despesas, resumo do mês e a ligação da venda com a nota."""
import datetime as dt

import pytest

from app import financeiro as F
from app.pendencias import hoje

HOJE = hoje()
MES = f"{HOJE:%Y-%m}"


@pytest.fixture
def base(empresa_pronta):
    api, cli, srv = empresa_pronta

    def vender(**k):
        r = api.post("/api/vendas", json={"cliente_id": cli["id"], "servico_id": srv["id"], "descricao": "ECNPJ A1",
                                          "valor": "150.00", "data": str(HOJE), "vencimento": str(HOJE), **k})
        assert r.status_code == 200, r.text
        return r.json()

    def emitir(v, **k):
        return api.post("/api/notas", json={"cliente_id": cli["id"], "servico_id": srv["id"], "valor": v["valor"],
                                            "descricao": v["descricao"], "venda_id": v["id"],
                                            "ciente_pendencias": True, **k})
    return api, vender, emitir


def msg(r):
    return " ".join(r.json()["detail"]["mensagens"])


def test_nota_devida_quando_prestado_mesmo_sem_pagamento(base):
    api, vender, emitir = base
    v = vender()
    assert not v["nota_devida"] and v["pagamento"] == "a_receber"
    r = emitir(v)
    assert r.status_code == 400 and "serviço foi prestado" in msg(r)
    v = api.post(f"/api/vendas/{v['id']}/prestado", json={"data": str(HOJE)}).json()
    assert v["nota_devida"] and v["recebido_em"] is None
    assert any("nota ainda não emitida" in a for a in api.get("/api/painel").json()["alertas"])
    n = emitir(v).json()
    assert n["situacao"] == "autorizada" and n["venda_id"] == v["id"] and n["competencia"] == str(HOJE)
    v = api.get(f"/api/vendas/{v['id']}").json()
    assert not v["nota_devida"] and v["nota"]["id"] == n["id"]
    assert api.get("/api/vendas?situacao=nota_devida").json() == []


def test_uma_venda_nao_gera_duas_notas(base):
    api, vender, emitir = base
    v = vender(prestado_em=str(HOJE))
    a, b = emitir(v, chave_pedido="tela-aaaaaaaa").json(), emitir(v, chave_pedido="tela-bbbbbbbb").json()
    assert a["id"] == b["id"] and len(api.get("/api/notas").json()) == 1
    r = emitir(v, valor="10.00")
    assert r.status_code == 400 and "iguais aos da venda" in msg(r)


def test_nota_trava_dados_fiscais_e_cancelamento_da_venda(base):
    api, vender, emitir = base
    v = vender(prestado_em=str(HOJE))
    n = emitir(v).json()
    corpo = {k: v[k] for k in ("cliente_id", "servico_id", "descricao", "valor", "data", "vencimento", "prestado_em")}
    assert api.put(f"/api/vendas/{v['id']}", json={**corpo, "valor": "99.00"}).status_code == 400
    assert api.put(f"/api/vendas/{v['id']}", json={**corpo, "numero_pedido": "P-1"}).json()["numero_pedido"] == "P-1"
    assert api.post(f"/api/vendas/{v['id']}/prestado", json={}).status_code == 400
    assert api.post(f"/api/vendas/{v['id']}/cancelar").status_code == 400
    r = api.post(f"/api/notas/{n['id']}/cancelar", json={"codigo": "1", "motivo": "Erro na emissão da nota"})
    assert r.json()["situacao"] == "cancelada", r.text
    v = api.get(f"/api/vendas/{v['id']}").json()
    assert v["nota_devida"] and v["nota"] is None
    assert emitir(v).json()["id"] != n["id"]        # depois de cancelada, pode emitir outra


def test_substituta_continua_ligada_a_venda(base):
    api, vender, emitir = base
    v = vender(prestado_em=str(HOJE))
    n = emitir(v).json()
    r = api.post(f"/api/notas/{n['id']}/substituir", json={
        "cliente_id": v["cliente_id"], "servico_id": v["servico_id"], "valor": v["valor"], "descricao": "Corrigida",
        "motivo": "Correção da descrição do serviço", "ciente_pendencias": True})
    assert r.json()["venda_id"] == v["id"], r.text
    assert api.get(f"/api/vendas/{v['id']}").json()["nota"]["id"] == r.json()["id"]


def test_recebimento_com_valor_diferente_e_desfazer(base):
    api, vender, _ = base
    v = vender()
    u = f"/api/vendas/{v['id']}/recebimento"
    assert api.post(u, json={"data": str(HOJE + dt.timedelta(days=1))}).status_code == 400
    v = api.post(u, json={"data": str(HOJE), "valor": "152.50"}).json()
    assert v["pagamento"] == "recebida" and v["valor_recebido"] == "152.50"
    s = api.get(f"/api/financeiro/resumo?mes={MES}").json()
    assert s["recebido"] == "152.50" and s["adiantamentos"]["quantidade"] == 1
    assert api.post(f"/api/vendas/{v['id']}/cancelar").status_code == 400
    assert api.post(u, json={}).json()["pagamento"] == "a_receber"
    assert api.post(f"/api/vendas/{v['id']}/cancelar").json()["pagamento"] == "cancelada"
    assert api.get(f"/api/financeiro/resumo?mes={MES}").json()["a_receber"]["quantidade"] == 0


def test_resumo_do_mes(base):
    api, vender, _ = base
    api.post(f"/api/vendas/{vender()['id']}/recebimento", json={"data": str(HOJE)})
    vender(vencimento=str(HOJE - dt.timedelta(days=1)), valor="80.00")

    def lancar(**k):
        r = api.post("/api/lancamentos", json={"tipo": "despesa", "descricao": "Conta", "categoria": "Aluguel",
                                               "valor": "100.10", "vencimento": str(HOJE), **k})
        assert r.status_code == 200, r.text
        return r.json()
    lancar(pago_em=str(HOJE))
    lancar(pago_em=str(HOJE), valor="0.20", categoria="Tarifas bancárias")
    aberta = lancar(valor="50.00", vencimento=str(HOJE - dt.timedelta(days=1)))
    lancar(tipo="receita", categoria="Rendimentos", valor="5.00", pago_em=str(HOJE))
    s = api.get(f"/api/financeiro/resumo?mes={MES}").json()
    assert (s["recebido"], s["recebido_vendas"], s["recebido_outras"]) == ("155.00", "150.00", "5.00")
    assert (s["pago"], s["resultado"]) == ("100.30", "54.70")
    assert s["a_receber"] == {"total": "80.00", "quantidade": 1, "vencido": "80.00", "vencidas": 1}
    assert s["a_pagar"]["vencido"] == "50.00"
    assert [c["categoria"] for c in s["categorias"]] == ["Aluguel", "Tarifas bancárias"]
    assert len(s["historico"]) == 6 and s["historico"][-1] == {"mes": MES, "entradas": "155.00", "saidas": "100.30"}
    assert api.post(f"/api/lancamentos/{aberta['id']}/pago", json={"data": str(HOJE)}).json()["situacao"] == "pago"
    assert api.delete(f"/api/lancamentos/{aberta['id']}").json() == {"ok": True}


def test_conta_que_se_repete(base):
    api, *_ = base
    api.post("/api/lancamentos", json={"tipo": "despesa", "descricao": "Aluguel", "categoria": "Aluguel",
                                       "valor": "900", "vencimento": "2027-01-31", "repetir": 3})
    assert [api.get(f"/api/lancamentos?mes=2027-0{i}").json()[-1]["vencimento"] for i in (1, 2, 3)] == [
        "2027-01-31", "2027-02-28", "2027-03-31"]
    assert F.somar_meses(dt.date(2026, 12, 31), 2) == dt.date(2027, 2, 28)


def test_nota_avulsa_vira_venda(base, empresa_pronta):
    api, *_ = base
    _, cli, srv = empresa_pronta
    n = api.post("/api/notas", json={"cliente_id": cli["id"], "servico_id": srv["id"], "valor": "70.00",
                                     "ciente_pendencias": True}).json()
    assert [x["id"] for x in api.get("/api/vendas/notas-sem-venda").json()] == [n["id"]]
    v = api.post("/api/vendas/da-nota", json={"nota_id": n["id"], "recebido_em": str(HOJE)}).json()
    assert v["pagamento"] == "recebida" and v["nota"]["id"] == n["id"] and not v["nota_devida"]
    assert api.get("/api/vendas/notas-sem-venda").json() == []
    assert api.post("/api/vendas/da-nota", json={"nota_id": n["id"]}).status_code == 400


def test_perfis_e_isolamento_entre_empresas(base):
    from sqlalchemy import select
    from app import models as m
    from app.db import Sessao
    api, vender, _ = base
    v = vender()
    with Sessao() as db:
        db.scalar(select(m.Vinculo)).perfil = "emissor"
        db.commit()
    assert api.get(f"/api/financeiro/resumo?mes={MES}").status_code == 403
    assert api.post(f"/api/vendas/{v['id']}/recebimento", json={"data": str(HOJE)}).status_code == 403
    assert vender()["id"]
    outro = api.post("/api/auth/cadastro", json={"aceite_termos": True, "nome": "Outra", "email": "o@exemplo.com", "senha": "senha-forte-1"})
    api.headers["Authorization"] = f"Bearer {outro.json()['token']}"
    api.put("/api/empresa", json={"cnpj": "11222333000181", "razao_social": "OUTRA", "cod_municipio": "5300108",
                                  "op_simples": 3})
    assert api.get("/api/vendas").json() == []
    assert api.get(f"/api/vendas/{v['id']}").status_code == 404


def test_excluir_venda(base):
    api, vender, emitir = base
    a, b, c = vender(), vender(), vender(prestado_em=str(HOJE))
    api.post(f"/api/vendas/{b['id']}/cancelar")
    api.post(f"/api/vendas/{c['id']}/recebimento", json={"data": str(HOJE)})
    for v in (a, b, c):
        assert api.delete(f"/api/vendas/{v['id']}").status_code == 200
        assert api.get(f"/api/vendas/{v['id']}").status_code == 404
        assert api.delete(f"/api/vendas/{v['id']}").status_code == 404
    assert api.get("/api/vendas").json() == [] and emitir(c).status_code == 400
    r = api.get(f"/api/financeiro/resumo?mes={MES}").json()
    assert (r["recebido"], r["a_receber"]["quantidade"], r["notas_devidas"]["quantidade"]) == ("0.00", 0, 0)
    assert vender()["id"] > c["id"]             # o número da venda excluída não volta a ser usado


def test_venda_com_nota_nao_e_excluida(base):
    from app import models as m
    from app.db import Sessao
    api, vender, emitir = base
    v = vender(prestado_em=str(HOJE))
    n = emitir(v).json()
    assert "tem nota" in msg(api.delete(f"/api/vendas/{v['id']}"))
    api.post(f"/api/notas/{n['id']}/cancelar", json={"codigo": "1", "motivo": "Erro na emissão da nota"})
    with Sessao() as db:                        # nota real cancelada continua sendo documento fiscal
        db.get(m.Nota, n["id"]).ambiente = "producao"
        db.commit()
    assert "já teve nota" in msg(api.delete(f"/api/vendas/{v['id']}"))
    with Sessao() as db:
        db.get(m.Nota, n["id"]).ambiente = "homologacao"
        db.commit()
    assert api.delete(f"/api/vendas/{v['id']}").status_code == 200      # nota de teste cancelada não prende
    assert api.get("/api/vendas/notas-sem-venda").json() == []


def test_excluir_venda_recebida_pede_perfil_do_financeiro(base):
    from sqlalchemy import select
    from app import models as m
    from app.db import Sessao
    api, vender, _ = base
    paga, aberta = vender(), vender()
    api.post(f"/api/vendas/{paga['id']}/recebimento", json={"data": str(HOJE)})
    with Sessao() as db:
        db.scalar(select(m.Vinculo)).perfil = "emissor"
        db.commit()
    assert api.delete(f"/api/vendas/{paga['id']}").status_code == 403
    assert api.delete(f"/api/vendas/{aberta['id']}").status_code == 200


def test_movimentacao_bate_com_o_resumo_e_mostra_a_nota(base):
    api, vender, emitir = base
    paga, aberta, cancelada = vender(prestado_em=str(HOJE)), vender(valor="80.00", vencimento=str(HOJE - dt.timedelta(days=40))), vender()
    futura = vender(vencimento=str(F.somar_meses(HOJE, 2)))
    n = emitir(paga).json()
    api.post(f"/api/vendas/{paga['id']}/recebimento", json={"data": str(HOJE), "valor": "149.00"})
    api.post(f"/api/vendas/{cancelada['id']}/cancelar")
    for k in ({"pago_em": str(HOJE)}, {"valor": "20.00"}, {"tipo": "receita", "valor": "5.00", "pago_em": str(HOJE)}):
        api.post("/api/lancamentos", json={"tipo": "despesa", "descricao": "Conta", "categoria": "Aluguel", "valor": "100.00",
                                           "vencimento": str(HOJE), **k}).raise_for_status()
    linhas = api.get(f"/api/financeiro/movimentacao?mes={MES}").json()
    vendas = {x["id"]: x for x in linhas if x["origem"] == "venda"}
    assert set(vendas) == {paga["id"], aberta["id"]} and futura["id"] not in vendas
    assert (vendas[paga["id"]]["nota"], vendas[paga["id"]]["valor"]) == (
        {"id": n["id"], "numero_nfse": n["numero_nfse"], "situacao": "autorizada"}, "149.00")
    assert vendas[aberta["id"]]["nota"]["situacao"] == "aguarda_servico" and linhas[0]["id"] == aberta["id"]
    r = api.get(f"/api/financeiro/resumo?mes={MES}").json()
    soma = lambda entrada, paga: str(sum(F.Decimal(x["valor"]) for x in linhas if (x["entrada"], bool(x["pago_em"])) == (entrada, paga)))  # noqa: E731
    assert (soma(True, True), soma(False, True)) == (r["recebido"], r["pago"]) == ("154.00", "100.00")
    assert (soma(True, False), soma(False, False)) == (r["a_receber"]["total"], r["a_pagar"]["total"]) == ("80.00", "20.00")
    assert [x["total"] for x in r["origens"]] == ["149.00", "5.00"]


def test_totais_de_cada_aba_e_relatorio(base):
    api, vender, emitir = base
    ontem = str(HOJE - dt.timedelta(days=1))

    def total(aba, busca=""):
        return api.get("/api/vendas/totais", params={"situacao": aba, "busca": busca}).json()

    assert total("todas")["total"] == "0.00" and total("todas")["quantidade"] == 0
    vender(valor="100.10")
    vender(valor="50.20", vencimento=ontem, numero_pedido="P-77", prestado_em=str(HOJE))
    paga = vender(valor="200.00", prestado_em=str(HOJE))
    api.post(f"/api/vendas/{paga['id']}/recebimento", json={"data": str(HOJE), "valor": "190.00"})
    api.post(f"/api/vendas/{vender(valor='999.00')['id']}/cancelar")
    api.delete(f"/api/vendas/{vender(valor='888.00')['id']}")

    t = total("todas")
    assert (t["total"], t["quantidade"], t["canceladas"]) == ("350.30", 3, 1)
    assert (t["recebido"], t["a_receber"], t["vencido"]) == ("190.00", "150.30", "50.20")
    assert (total("a_receber")["total"], total("a_receber")["quantidade"]) == ("150.30", 2)
    assert (total("vencidas")["total"], total("vencidas")["quantidade"]) == ("50.20", 1)
    assert (total("recebidas")["total"], total("recebidas")["vendido"]) == ("190.00", "200.00")     # vale o que entrou
    assert (total("nota_devida")["total"], total("nota_devida")["quantidade"]) == ("250.20", 2)
    assert total("todas", "P-77")["total"] == "50.20"
    emitir(paga)
    assert total("nota_devida")["total"] == "50.20"

    r = api.get("/api/vendas/nota-devida/pdf")
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf" and r.content.startswith(b"%PDF")
    assert api.get("/api/vendas/nota-devida/pdf?busca=nada-aqui").content.startswith(b"%PDF")


def test_total_soma_alem_do_limite_da_lista(base):
    from app import db as dbmod
    from app import models as m
    api, vender, _ = base
    v = vender(valor="1.00")
    with dbmod.Sessao() as s:
        s.add_all([m.Venda(empresa_id=s.get(m.Venda, v["id"]).empresa_id, cliente_id=v["cliente_id"], servico_id=v["servico_id"],
                           descricao="ECNPJ A1", valor=1, data=HOJE, vencimento=HOJE) for _ in range(504)])
        s.commit()
    t = api.get("/api/vendas/totais").json()
    assert len(api.get("/api/vendas").json()) == 500 and (t["total"], t["quantidade"]) == ("505.00", 505)
