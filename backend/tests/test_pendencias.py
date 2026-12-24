"""Informações fiscais que faltam: alerta com confirmação enquanto é opcional, bloqueio quando é obrigatório."""
import datetime as dt
from decimal import Decimal

import pytest

from app import models as m
from app import pendencias as P

DEZ, MAR = dt.date(2026, 12, 24), dt.date(2027, 3, 1)


def niveis(regime, competencia, codigo="010701", empresa=None, **servico):
    e = m.Empresa(op_simples=regime, **(empresa or {}))
    s = m.Servico(cod_trib_nac=codigo, cod_nbs="115090000", **servico)
    return {p["campo"]: p["nivel"] for p in P.pendencias(e, s, competencia)}


IBS = dict(ibscbs_cst="000", ibscbs_c_class_trib="000001", ibscbs_c_ind_op="100301")
CARGA = dict(p_tot_trib_sn=Decimal("6"))


@pytest.mark.parametrize("regime,competencia,nivel", [
    (3, DEZ, "opcional"), (3, dt.date(2027, 2, 28), "opcional"), (3, MAR, "obrigatoria"),
    (2, DEZ, "opcional"), (2, MAR, "opcional"),          # MEI: sem data própria nas normas
    (1, dt.date(2026, 9, 30), "opcional"), (1, DEZ, "declarar"), (1, MAR, "obrigatoria"),
])
def test_ibscbs_por_regime_e_data(regime, competencia, nivel):
    assert niveis(regime, competencia, empresa=CARGA)["ibscbs"] == nivel


def test_nota_completa_nao_tem_pendencia():
    assert niveis(3, MAR, empresa=CARGA, **IBS) == {}
    assert niveis(1, DEZ, p_trib_fed=Decimal("13"), piscofins_cst="01", **IBS) == {}


def test_outros_campos_por_regime():
    assert set(niveis(3, DEZ, **IBS)) == {"p_tot_trib_sn"}
    assert set(niveis(1, DEZ, piscofins_cst="00", **IBS)) == {"p_trib", "piscofins"}
    assert set(niveis(1, MAR, piscofins_cst="00", **IBS)) == {"p_trib"}      # PIS/COFINS dá lugar à CBS


@pytest.fixture
def incompleta(empresa_pronta):
    api, cli, srv = empresa_pronta
    r = api.put(f"/api/servicos/{srv['id']}", json={**srv, "ibscbs_cst": None, "ibscbs_c_class_trib": None,
                                                    "ibscbs_c_ind_op": None})
    assert r.status_code == 200, r.text
    return api, {"cliente_id": cli["id"], "servico_id": srv["id"], "valor": "100.00"}


def test_emitir_pede_confirmacao_enquanto_opcional(incompleta, sefin):
    api, corpo = incompleta
    corpo["competencia"] = DEZ.isoformat()
    assert [p["campo"] for p in api.post("/api/notas/previa", json=corpo).json()["pendencias"]] == ["ibscbs"]
    r = api.post("/api/notas", json=corpo)
    assert r.status_code == 428 and "01/03/2027" in r.json()["detail"]["mensagens"][0]
    assert not sefin.envios
    assert api.post("/api/notas", json={**corpo, "ciente_pendencias": True}).json()["situacao"] == "autorizada"


def test_obrigatorio_nao_emite_nem_com_confirmacao(incompleta, sefin):
    api, corpo = incompleta
    r = api.post("/api/notas", json={**corpo, "competencia": "2027-03-01", "ciente_pendencias": True})
    assert r.status_code == 400 and "obrigatório desde 01/03/2027" in r.json()["detail"]["mensagens"][0]
    assert not sefin.envios


def test_aprovacao_tambem_confere(incompleta, sefin):
    api, corpo = incompleta
    n = api.post("/api/notas", json={**corpo, "competencia": DEZ.isoformat(), "aguardar_aprovacao": True}).json()
    assert n["situacao"] == "em_aprovacao"
    assert api.post(f"/api/notas/{n['id']}/aprovar").status_code == 428
    r = api.post(f"/api/notas/{n['id']}/aprovar", json={"ciente_pendencias": True})
    assert r.json()["situacao"] == "autorizada", r.text


def test_painel_e_lista_mostram_o_que_falta(incompleta):
    api, _ = incompleta
    (p,) = api.get("/api/painel").json()["pendencias"]
    assert p["campo"] == "ibscbs" and p["servicos"] == ["Certificado A1"]
    assert api.get("/api/servicos").json()[0]["pendencias"][0]["campo"] == "ibscbs"
