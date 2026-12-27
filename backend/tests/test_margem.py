"""Custo da venda, valor mínimo e margem."""
from decimal import Decimal

import pytest

from app.margem import minimo
from app.models import Empresa
from app.pendencias import hoje

HOJE = str(hoje())


@pytest.fixture
def base(empresa_pronta):
    api, cli, srv = empresa_pronta

    def vender(**k):
        r = api.post("/api/vendas", json={"cliente_id": cli["id"], "servico_id": srv["id"], "descricao": "ECNPJ A1",
                                          "valor": "150.00", "data": HOJE, "vencimento": HOJE, **k})
        assert r.status_code == 200, r.text
        return r.json()

    def custar(custo):
        r = api.put(f"/api/servicos/{srv['id']}", json={**srv, "custo": custo})
        assert r.status_code == 200, r.text
    return api, cli, srv, vender, custar


@pytest.mark.parametrize("tipo, margem, imposto, esperado", [
    (None, None, None, "50.00"),
    ("percentual", "30", "6", "78.13"),       # 50 / 0,64 = 78,125: arredonda para cima
    ("reais", "40", "6", "95.75"),            # 90 / 0,94 = 95,744…
    ("percentual", "0", "0", "50.00"),
])
def test_valor_minimo(tipo, margem, imposto, esperado):
    e = Empresa(margem_tipo=tipo, margem_minima=margem and Decimal(margem), imposto_estimado=imposto and Decimal(imposto))
    assert minimo(e, Decimal("50")) == Decimal(esperado)
    assert minimo(e, None) is None


def test_imposto_vem_da_carga_do_simples_ate_ser_informado():
    e = Empresa(p_tot_trib_sn=Decimal("6"))
    assert minimo(e, Decimal("94")) == Decimal("100.00")
    e.imposto_estimado = Decimal("0")
    assert minimo(e, Decimal("94")) == Decimal("94.00")


def test_configuracao_e_previa(base):
    api, *_ = base
    assert api.get("/api/margem").json()["tipo"] is None
    r = api.put("/api/margem", json={"tipo": "percentual", "margem": "95", "imposto": "6"})
    assert r.status_code == 400 and "abaixo de 100%" in r.json()["detail"]["mensagens"][0]
    assert api.put("/api/margem", json={"tipo": "reais", "margem": "-1", "imposto": "6"}).status_code == 422
    r = api.put("/api/margem", json={"tipo": "percentual", "margem": "30.00", "imposto": "6.00"}).json()
    assert r == {"tipo": "percentual", "margem": "30.00", "imposto": "6.00", "imposto_do_cadastro": False}
    assert api.get("/api/margem/calcular?custo=50&valor=100").json() == {
        "minimo": "78.13", "sobra": "44.00", "margem_definida": True}


def test_venda_copia_o_custo_e_guarda_o_historico(base):
    api, cli, srv, vender, custar = base
    antiga = vender()
    assert antiga["custo"] is None and antiga["sobra"] is None and antiga["valor_minimo"] is None
    custar("50.00")
    assert api.get(f"/api/vendas/{antiga['id']}").json()["custo"] == "50.00"     # a que estava sem custo é preenchida
    propria = vender(custo="35.00")
    assert vender()["custo"] == "50.00" and vender(custo=None)["custo"] is None
    custar("60.00")
    assert api.get(f"/api/vendas/{antiga['id']}").json()["custo"] == "50.00"     # o histórico não muda
    assert api.get(f"/api/vendas/{propria['id']}").json()["custo"] == "35.00"
    s = {k: v for k, v in srv.items() if k != "custo"}
    api.put(f"/api/servicos/{srv['id']}", json=s)                               # tela antiga, sem o campo: não apaga
    assert Decimal(str(api.get("/api/servicos").json()[0]["custo"])) == 60


def test_custo_muda_mesmo_com_nota_e_recebimento(base):
    api, cli, srv, vender, custar = base
    v = vender(prestado_em=HOJE)
    n = api.post("/api/notas", json={"cliente_id": cli["id"], "servico_id": srv["id"], "valor": "150.00",
                                     "descricao": "ECNPJ A1", "venda_id": v["id"], "ciente_pendencias": True}).json()
    assert n["situacao"] == "autorizada"
    corpo = {k: v[k] for k in ("cliente_id", "servico_id", "descricao", "valor", "data", "vencimento", "prestado_em")}
    r = api.put(f"/api/vendas/{v['id']}", json={**corpo, "custo": "70.00"})
    assert r.status_code == 200 and r.json()["custo"] == "70.00"
    assert api.put(f"/api/vendas/{v['id']}", json=corpo).json()["custo"] == "70.00"          # não enviado: fica
    assert "custo" not in str(api.get(f"/api/notas/{n['id']}").json())


def test_margem_do_mes_nao_conta_o_custo_como_despesa(base):
    api, cli, srv, vender, custar = base
    api.put("/api/margem", json={"tipo": "percentual", "margem": "30", "imposto": "10"})
    for k in ({"custo": "50.00"}, {"custo": "30.00"}, {}):
        v = vender(**k)
        api.post(f"/api/vendas/{v['id']}/recebimento", json={"data": HOJE, "valor": "100.00"})
    vender(custo="10.00")                                                      # a receber: ainda não entra
    r = api.get(f"/api/financeiro/resumo?mes={HOJE[:7]}").json()
    assert r["margem"] == {"vendas": 2, "sem_custo": 1, "receita": "200.00", "custo": "80.00", "imposto": "20.00",
                           "sobra": "100.00"}
    assert r["pago"] == "0.00" and r["recebido"] == "300.00"
    assert api.get("/api/vendas?situacao=recebidas").json()[-1]["sobra"] == "40.00"   # sobre o que entrou, não sobre 150
