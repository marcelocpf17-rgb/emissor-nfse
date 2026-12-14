"""Regimes tributários sem certificado de cliente: MEI, lucro presumido e lucro real."""
from decimal import Decimal

from app.motor import dps as D
from conftest import CNPJ

N = "{%s}" % D.NS
TOMADOR = D.Tomador("CLIENTE", "60779342000183", cod_municipio="5300108", cep="70307901",
                    logradouro="RUA A", numero="1", bairro="CENTRO")


def servico(**kw):
    base = dict(cod_trib_nac="010302", descricao="Hospedagem", valor=Decimal("1000"),
                cod_local_prestacao="5300108", cod_nbs="115090000")
    base.update(kw)
    return D.Servico(**base)


def montar(op_simples, s):
    prest = D.Prestador(CNPJ, "5300108", op_simples, 1 if op_simples == D.ME_EPP else None)
    d = D.DadosDPS(tp_amb=2, serie="1", numero=9, prestador=prest,
                   tomador=TOMADOR, servico=s)
    return D.validar(d), D.montar_dps_v102(d)[0]


def texto(raiz, caminho):
    el = raiz.find(".//" + "/".join(N + p for p in caminho.split("/")))
    return None if el is None else el.text


def test_mei_sem_aliquota_e_com_carga_do_simples():
    erros, r = montar(D.MEI, servico(aliquota_iss=Decimal("5"), p_tot_trib_sn=Decimal("4")))
    assert erros == []
    assert texto(r, "regTrib/opSimpNac") == "2" and texto(r, "regApTribSN") is None
    assert texto(r, "pAliq") is None and texto(r, "pTotTribSN") == "4.00"


def _regime_normal(apuracao):
    pis, cofins = D.ALIQ_PISCOFINS[apuracao]
    s = servico(aliquota_iss=Decimal("5"), piscofins_cst="01", aliq_pis=pis, aliq_cofins=cofins,
                p_trib_fed=Decimal("13.45"), p_trib_est=Decimal("0"), p_trib_mun=Decimal("5"),
                v_ret_irrf=Decimal("15"), v_ret_pis=Decimal("6.5"), v_ret_cofins=Decimal("30"),
                v_ret_csll=Decimal("10"), ibscbs=D.IbsCbs("100301", "000", "000001"))
    erros, r = montar(D.NAO_OPTANTE, s)
    assert erros == []
    assert texto(r, "regTrib/opSimpNac") == "1" and texto(r, "pAliq") == "5.00"
    assert texto(r, "piscofins/vBCPisCofins") == "1000.00"
    assert texto(r, "tribFed/vRetCSLL") == "46.50"
    assert texto(r, "pTotTrib/pTotTribFed") == "13.45"
    return texto(r, "piscofins/vPis"), texto(r, "piscofins/vCofins")


def test_lucro_presumido():
    assert _regime_normal("presumido") == ("6.50", "30.00")


def test_lucro_real():
    assert _regime_normal("real") == ("16.50", "76.00")


def test_fora_do_simples_com_beneficio_municipal():
    erros, r = montar(D.NAO_OPTANTE, servico(aliquota_iss=Decimal("5"), bm_numero="53001080100001",
                                             bm_p_red=Decimal("40")))
    assert erros == []
    assert texto(r, "nBM") == "53001080100001" and texto(r, "pRedBCBM") == "40.00"


def test_cst_tributavel_sem_aliquota_e_barrado():
    erros, _ = montar(D.NAO_OPTANTE, servico(piscofins_cst="01"))
    assert any("PIS/COFINS tributável" in e for e in erros)
    # no Simples o CST 01 sem alíquota continua aceito (PIS/COFINS vão no DAS)
    assert montar(D.ME_EPP, servico(piscofins_cst="01", p_tot_trib_sn=Decimal("6")))[0] == []


def _empresa(api, **kw):
    dados = {"cnpj": "36565605000177", "razao_social": "X", "cod_municipio": "5300108", "op_simples": 1}
    dados.update(kw)
    return api.put("/api/empresa", json=dados)


def test_empresa_guarda_apuracao_do_lucro(api):
    r = _empresa(api, apuracao_lucro="real")
    assert r.status_code == 200 and r.json()["apuracao_lucro"] == "real"
    assert api.get("/api/empresa").json()["apuracao_lucro"] == "real"
    assert _empresa(api, apuracao_lucro="arbitrado").status_code in (400, 422)


def test_servico_fora_do_simples_exige_aliquotas_com_cst_tributavel(api):
    _empresa(api, apuracao_lucro="presumido")
    base = {"nome": "Consultoria", "descricao": "Consultoria", "cod_trib_nac": "010302", "piscofins_cst": "01"}
    r = api.post("/api/servicos", json=base)
    assert r.status_code == 400 and "alíquotas" in r.json()["detail"]["mensagens"][0]
    r = api.post("/api/servicos", json={**base, "aliq_pis": "0.65", "aliq_cofins": "3.00"})
    assert r.status_code == 200, r.text
    r = api.put(f"/api/servicos/{r.json()['id']}", json={**base, "aliq_pis": None, "aliq_cofins": None})
    assert r.status_code == 400
