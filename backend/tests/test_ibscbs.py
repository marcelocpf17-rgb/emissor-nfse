"""IBS/CBS: desde quando é obrigatório e leitura do formato novo (CST/cClassTrib direto em trib)."""
import datetime as dt
from decimal import Decimal

import pytest
from lxml import etree

from app.importar import ler_xml_nfse
from app.motor import danfse
from app.motor import dps as D
from app.motor.ibscbs import obrigatorio_desde, problemas_cindop
from app.motor.sefin import AMBIENTES
from app.motor.simulador import SefinFalsa
from conftest import CNPJ


@pytest.mark.parametrize("regime,codigo,data", [
    (D.ME_EPP, "010701", dt.date(2027, 3, 1)),
    (D.MEI, "010701", dt.date(2027, 3, 1)),
    (D.NAO_OPTANTE, "010701", dt.date(2026, 10, 1)),
    (D.NAO_OPTANTE, "010302", dt.date(2027, 3, 1)),     # 1.03
    (D.NAO_OPTANTE, "160101", dt.date(2027, 3, 1)),
    (D.NAO_OPTANTE, "990101", dt.date(2027, 1, 1)),
    (D.NAO_OPTANTE, "990401", dt.date(2027, 3, 1)),
])
def test_data_da_obrigatoriedade(regime, codigo, data):
    assert obrigatorio_desde(regime, codigo) == data


def test_lista_de_servicos_traz_a_data(empresa_pronta):
    api, _, _ = empresa_pronta
    assert api.get("/api/servicos").json()[0]["ibscbs_desde"] == "2027-03-01"


@pytest.mark.parametrize("direto", [True, False])
def test_importador_e_danfse_leem_os_dois_formatos(direto, monkeypatch, tmp_path):
    d = D.DadosDPS(tp_amb=2, serie="1", numero=9, prestador=D.Prestador(CNPJ, "5300108", D.ME_EPP, 1),
                   tomador=D.Tomador("CLIENTE", "60779342000183", cod_municipio="5300108", cep="70307901",
                                     logradouro="RUA A", bairro="CENTRO"),
                   servico=D.Servico("010302", "Teste", Decimal("100"), "5300108", "115090000",
                                     ibscbs=D.IbsCbs("100301", "200", "200052")), ibscbs_trib_direto=direto)
    _, xml = SefinFalsa()._autorizar(etree.tostring(D.montar_dps_v102(d)[0]))
    s = ler_xml_nfse(xml)["servico"]
    assert (s["ibscbs_c_ind_op"], s["ibscbs_cst"], s["ibscbs_c_class_trib"]) == ("100301", "200", "200052")
    escritos, original = {}, danfse.Pagina.campos
    monkeypatch.setattr(danfse.Pagina, "campos", lambda self, itens, *a, **k: (
        escritos.update({i[0]: i[1] for i in itens}), original(self, itens, *a, **k))[1])
    (tmp_path / "n.xml").write_bytes(xml)
    danfse.gerar(tmp_path / "n.xml", tmp_path / "n.pdf")
    assert escritos["CST"] == "200" and escritos["Classificação tributária"] == "200052"


def test_producao_usa_o_endereco_do_leiaute_102():
    assert AMBIENTES["producao"] == ("https://sefin.nfse.gov.br/v2", 1)


@pytest.mark.parametrize("cst,ind_op,barra", [("000", "", True), ("200", "", True), ("000", "100301", False),
                                               ("410", "", False)])
def test_cindop_obrigatorio_quando_ha_tributacao(cst, ind_op, barra):
    d = D.DadosDPS(tp_amb=2, serie="1", numero=9, prestador=D.Prestador(CNPJ, "5300108", D.ME_EPP, 1),
                   tomador=D.Tomador("CLIENTE", "60779342000183", cod_municipio="5300108", cep="70307901",
                                     logradouro="RUA A", bairro="CENTRO"),
                   servico=D.Servico("010302", "Teste", Decimal("100"), "5300108", "115090000",
                                     ibscbs=D.IbsCbs(ind_op, cst, cst + "001")))
    assert any("E0860" in e for e in D.validar(d)) is barra


@pytest.mark.parametrize("ind_op,servico,erro", [
    ("100301", "010302", None), ("999999", "010302", "E0901"),
    ("080101", "010302", "E0901"),      # só da NFS-e Via
    ("020201", "010302", "E0932"), ("020201", "070201", None),
])
def test_cindop_conferido_na_tabela_oficial(ind_op, servico, erro):
    achados = problemas_cindop(ind_op, servico)
    assert (erro in achados[0]) if erro else achados == []


def test_lista_de_cindop(api):
    lista = api.get("/api/cindop").json()
    assert "100301" in [c["codigo"] for c in lista] and "110101" not in [c["codigo"] for c in lista]
