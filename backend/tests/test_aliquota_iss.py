"""Alíquota do ISS pela cidade: consulta no portal, tabela oficial e regras do pAliq."""
import datetime as dt
from decimal import Decimal

import pytest

from app import parametros_municipais as P
from app.motor import dps as D
from app.motor.simulador import RespHtml

NS = "{%s}" % D.NS
BSB, SSA, GYN = "5300108", "2927408", "5208707"
COD, COD_API = "010302", "01.03.02.000"


def vig(aliq, ini="2026-01-01T00:00:00", fim=None, inc="SIM"):
    return {"Incidencia": inc, "Aliq": aliq, "DtIni": ini, "DtFim": fim}


@pytest.fixture
def cenario(empresa_pronta, sefin):
    """Troca o regime da empresa pronta e devolve atalhos para consultar e emitir."""
    api, cli, srv = empresa_pronta

    def empresa(**kw):
        dados = {"cnpj": "36565605000177", "razao_social": "EMPRESA TESTE LTDA", "cod_municipio": BSB, "uf": "DF",
                 "op_simples": 1, **kw}
        assert api.put("/api/empresa", json=dados).status_code == 200

    def servico(**kw):
        campos = {**srv, "aliquota_iss": None, **kw}
        r = api.put(f"/api/servicos/{srv['id']}", json=campos)
        assert r.status_code == 200, r.text

    def corpo(**kw):
        return {"cliente_id": cli["id"], "servico_id": srv["id"], "valor": "1000.00", "ciente_pendencias": True, **kw}

    def consulta(**kw):
        r = api.get("/api/aliquota-iss", params={"cod_trib_nac": COD, "cliente_id": cli["id"], **kw})
        assert r.status_code == 200, r.text
        return r.json()
    return type("C", (), dict(api=api, sefin=sefin, empresa=staticmethod(empresa), servico=staticmethod(servico),
                              corpo=staticmethod(corpo), consulta=staticmethod(consulta)))


def paliq(xml):
    from lxml import etree
    el = etree.fromstring(xml).find(f".//{NS}pAliq")
    return None if el is None else el.text


# ------------------------------------------------------------------ regras puras
def serv(cod=COD, local=BSB, **kw):
    return D.Servico(cod_trib_nac=cod, descricao="x", valor=Decimal(100), cod_local_prestacao=local, **kw)


def test_cidade_que_recebe_o_iss():
    inc = D.municipio_incidencia
    assert inc(BSB, serv(local=SSA), GYN) == BSB                       # regra geral: prestador
    assert inc(BSB, serv("070202", SSA), GYN) == SSA                   # obra: local da prestação
    assert inc(BSB, serv("170501", SSA), GYN) == GYN                   # mão de obra: tomador
    assert inc(BSB, serv("070202", SSA, cod_pais_prestacao="US"), GYN) is None
    assert inc(BSB, serv("110301", SSA), GYN) is None                  # norma contraditória: não arrisca
    assert inc(BSB, serv("110301", BSB), GYN) == BSB


@pytest.mark.parametrize("op, reg, esp, trib, ret, ativo, esperado", [
    (D.MEI, None, 0, 1, 2, True, False),           # E0600
    (D.NAO_OPTANTE, None, 0, 3, 1, False, False),  # E0602
    (D.NAO_OPTANTE, None, 6, 1, 1, False, False),  # E0604
    (D.NAO_OPTANTE, None, 0, 1, 2, True, False),   # E0617
    (D.NAO_OPTANTE, None, 0, 1, 1, False, True),   # E0619
    (D.NAO_OPTANTE, None, 0, 1, 1, None, None),
    (D.ME_EPP, 1, 0, 1, 2, True, True),            # E0621
    (D.ME_EPP, 1, 0, 1, 1, True, False),           # E0625
    (D.ME_EPP, 1, 0, 1, 2, False, True),           # E0628
    (D.ME_EPP, 1, 0, 1, 1, False, False),          # E0631
    (D.ME_EPP, 2, 0, 1, 2, True, False),           # E0635
    (D.ME_EPP, 3, 0, 1, 1, False, True),           # E0640
])
def test_quando_a_aliquota_vai_na_nota(op, reg, esp, trib, ret, ativo, esperado):
    p = D.Prestador("36565605000177", BSB, op, reg, reg_esp_trib=esp)
    s = serv(trib_issqn=trib, tp_ret_issqn=ret, convenio_iss_ativo=ativo, aliquota_iss=Decimal(2))
    assert D.aliquota_obrigatoria(p, s) is esperado
    assert D.deve_informar_aliquota(p, s) is (esperado is not False)


def test_tabela_oficial():
    dia = dt.date(2026, 12, 24)
    assert P.na_tabela("1100015", COD, dia) == 5                       # Alta Floresta D'Oeste
    assert P.na_tabela(BSB, COD, dia) is None                          # Brasília não está no arquivo
    assert P.na_tabela("1100015", COD, dt.date(2020, 1, 1)) is None    # antes do início da vigência
    assert P.na_tabela("1100015", "999999", dia) is None


# ------------------------------------------------------------------ emissão
def test_fora_do_simples_cidade_ativa_nao_envia_e_usa_a_do_portal(cenario):
    c = cenario
    c.empresa()
    c.servico(aliquota_iss="5.00")
    c.sefin.convenios[BSB] = 1
    c.sefin.aliquotas[BSB, COD_API] = [vig(5, "2025-01-01T00:00:00", "2025-12-31T00:00:00"), vig(2)]
    r = c.api.post("/api/notas/previa", json=c.corpo(retencoes={"tp_ret_issqn": 2})).json()
    assert r["ok"], r
    assert Decimal(r["aliquota_iss"]) == 2 and r["aliquota_informada"] is False
    assert r["valor_liquido"] == "980.00"
    n = c.api.post("/api/notas", json=c.corpo(retencoes={"tp_ret_issqn": 2})).json()
    assert n["situacao"] == "autorizada" and paliq(c.sefin.envios[-1]) is None


def test_fora_do_simples_cidade_inativa_envia_sozinho(cenario):
    c = cenario
    c.empresa()
    c.servico()
    c.sefin.convenios[BSB] = 0
    c.sefin.aliquotas[BSB, COD_API] = [vig(2.5)]
    assert c.api.post("/api/notas", json=c.corpo()).json()["situacao"] == "autorizada"
    assert paliq(c.sefin.envios[-1]) == "2.50"
    c.servico(aliquota_iss="3.00")              # o que a pessoa cadastrou tem preferência
    c.api.post("/api/notas", json=c.corpo())
    assert paliq(c.sefin.envios[-1]) == "3.00"


def test_cidade_inativa_sem_aliquota_e_barrada_antes_do_envio(cenario):
    c = cenario
    c.empresa()
    c.servico()
    r = c.api.post("/api/notas/previa", json=c.corpo()).json()
    assert not r["ok"] and any("E0619" in x for x in r["mensagens"])
    assert not c.sefin.envios


def test_simples_nao_envia_nem_consulta_ao_emitir(cenario):
    c = cenario
    assert c.api.post("/api/notas", json=c.corpo()).json()["situacao"] == "autorizada"
    assert paliq(c.sefin.envios[-1]) is None and not c.sefin.consultas_parametros


def test_portal_fora_do_ar_nao_trava_e_nao_insiste(cenario):
    c = cenario
    c.empresa()
    c.servico(aliquota_iss="4.00")
    c.sefin.parametros_fora = True
    for _ in range(3):
        assert c.api.post("/api/notas/previa", json=c.corpo()).json()["ok"]
    assert len(c.sefin.consultas_parametros) == 1


def test_recusa_do_portal_ensina_a_situacao_da_cidade(cenario):
    c = cenario
    c.empresa()
    c.servico(aliquota_iss="4.00")
    c.sefin.parametros_fora = True
    c.sefin.roteiro = ["E0617"]
    n = c.api.post("/api/notas", json=c.corpo()).json()
    assert n["situacao"] == "rejeitada" and paliq(c.sefin.envios[-1]) == "4.00"
    assert c.api.post("/api/notas", json=c.corpo()).json()["situacao"] == "autorizada"
    assert paliq(c.sefin.envios[-1]) is None


# ------------------------------------------------------------------ o que a tela mostra
def test_tela_simples_com_retencao_nao_preenche_a_aliquota_da_cidade(cenario):
    c = cenario
    c.sefin.aliquotas[BSB, COD_API] = [vig(5)]
    r = c.consulta(tp_ret_issqn=2)
    assert Decimal(r["aliquota"]) == 5 and r["fonte"] == "portal"
    assert r["automatica"] is False and r["editavel"] and any("LC 123" in t for t in r["textos"])
    r = c.consulta()
    assert not r["automatica"] and any("só referência" in t for t in r["textos"])


def test_tela_fora_do_simples(cenario):
    c = cenario
    c.empresa()
    c.sefin.convenios[BSB] = 1
    c.sefin.aliquotas[BSB, COD_API] = [vig(2)]
    r = c.consulta(tp_ret_issqn=2)
    assert r["automatica"] and not r["editavel"] and r["cod_municipio"] == BSB
    # obra em Salvador: vale Salvador, que veio da tabela oficial
    r = c.consulta(cod_trib_nac="070202", local="municipio", cod_municipio_prest=SSA)
    assert r["cod_municipio"] == SSA and r["fonte"] == "tabela" and r["convenio_ativo"] is False


def test_tela_sem_resposta_e_servico_sem_incidencia(cenario):
    c = cenario
    c.empresa()
    r = c.consulta()
    assert r["aliquota"] is None and r["atencao"] and "Não encontramos" in r["textos"][0]
    P._memoria.clear()
    c.sefin.aliquotas[BSB, COD_API] = [vig(None, inc="NAO")]
    assert any("E0540" in t for t in c.consulta()["textos"])
    assert c.consulta(trib_issqn=2)["aplicavel"] is False


def test_pagina_html_do_portal_nao_vira_cidade_sem_convenio(cenario, monkeypatch):
    c = cenario
    c.empresa()
    monkeypatch.setattr(c.sefin, "_parametros", lambda url: RespHtml(404, "<html><title>404</title></html>"))
    assert c.consulta()["convenio_ativo"] is None


# ------------------------------------------------------------------ campo conforme o regime
def test_simples_com_retencao_ignora_o_cadastro_e_exige_a_efetiva_na_nota(cenario):
    c = cenario                                 # empresa do Simples; serviço com 5% no cadastro
    r = c.api.post("/api/notas/previa", json=c.corpo(retencoes={"tp_ret_issqn": 2})).json()
    assert not r["ok"] and any("alíquota efetiva" in x for x in r["mensagens"])
    n = c.api.post("/api/notas", json=c.corpo(retencoes={"tp_ret_issqn": 2, "aliquota_iss": "2.79"})).json()
    assert n["situacao"] == "autorizada" and paliq(c.sefin.envios[-1]) == "2.79"


def test_iss_em_outra_cidade_nao_usa_a_aliquota_do_cadastro(cenario):
    c = cenario
    c.empresa()
    c.servico(aliquota_iss="5.00", cod_trib_nac="070202", ibscbs_cst=None, ibscbs_c_class_trib=None, ibscbs_c_ind_op=None)
    c.sefin.convenios[SSA] = 0
    c.sefin.aliquotas[SSA, "07.02.02.000"] = [vig(3)]
    fora = {"local": "municipio", "cod_municipio_prest": SSA}
    assert c.api.post("/api/notas", json=c.corpo(extras=fora)).json()["situacao"] == "autorizada"
    assert paliq(c.sefin.envios[-1]) == "3.00"
    c.api.post("/api/notas", json=c.corpo(extras=fora, retencoes={"aliquota_iss": "4.00"}))
    assert paliq(c.sefin.envios[-1]) == "4.00"  # a digitada na nota vale
