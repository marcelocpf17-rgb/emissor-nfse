"""
Confere contra o XSD oficial do leiaute 1.02 (pacote de 08/12/2026) as DPS de todos os regimes
tributários e situações, sem precisar de certificado nem do portal.
Regras de negócio do portal (cadastro do Simples, parâmetros da prefeitura) não entram aqui.
"""
import datetime as dt
from decimal import Decimal
from pathlib import Path

import pytest
from lxml import etree

from app.motor import dps as D

XSD = Path(__file__).resolve().parents[1] / "app" / "motor" / "xsd" / "1.02" / "DPS_v1.02.xsd"
CNPJ = "36565605000177"


@pytest.fixture(scope="module")
def esquema():
    return etree.XMLSchema(etree.parse(str(XSD)))


def dados(op=D.ME_EPP, **serv):
    reg_ap = 1 if op == D.ME_EPP else None
    s = D.Servico("010302", "Serviço de teste", Decimal("1000"), "5300108", "115090000",
                  aliquota_iss=Decimal("5"), p_tot_trib_sn=Decimal("6") if op != D.NAO_OPTANTE else None)
    for k, v in serv.items():
        setattr(s, k, v)
    return D.DadosDPS(tp_amb=2, serie="1", numero=7,
                      prestador=D.Prestador(CNPJ, "5300108", op, reg_ap),
                      tomador=D.Tomador("CLIENTE", "60779342000183", cod_municipio="5300108", cep="70307901",
                                        logradouro="RUA A", numero="1", bairro="CENTRO"),
                      servico=s)


def ibs():
    return D.IbsCbs("100301", "000", "000001")


CENARIOS = {
    # regime do prestador
    "mei": dict(op=D.MEI),
    "me_epp": dict(op=D.ME_EPP),
    "lucro_presumido_pis_cofins_cumulativo": dict(op=D.NAO_OPTANTE, piscofins_cst="01", aliq_pis=Decimal("0.65"),
                                                  aliq_cofins=Decimal("3.00"), p_trib_fed=Decimal("13.45"),
                                                  p_trib_est=Decimal("0"), p_trib_mun=Decimal("5")),
    "lucro_real_pis_cofins_nao_cumulativo": dict(op=D.NAO_OPTANTE, piscofins_cst="01", aliq_pis=Decimal("1.65"),
                                                 aliq_cofins=Decimal("7.60"), p_trib_fed=Decimal("16.33"),
                                                 p_trib_est=Decimal("0"), p_trib_mun=Decimal("5")),
    "nao_optante_sem_tributos_aproximados": dict(op=D.NAO_OPTANTE, piscofins_cst="01", aliq_pis=Decimal("0.65"),
                                                 aliq_cofins=Decimal("3.00")),
    "nao_optante_retencoes_federais": dict(op=D.NAO_OPTANTE, piscofins_cst="01", aliq_pis=Decimal("0.65"),
                                           aliq_cofins=Decimal("3.00"), v_ret_irrf=Decimal("15"),
                                           v_ret_cp=Decimal("110"), v_ret_csll=Decimal("10"),
                                           v_ret_pis=Decimal("6.5"), v_ret_cofins=Decimal("30")),
    "nao_optante_iss_retido": dict(op=D.NAO_OPTANTE, tp_ret_issqn=2, piscofins_cst="01",
                                   aliq_pis=Decimal("1.65"), aliq_cofins=Decimal("7.60")),
    # situações do ISS
    "imunidade": dict(trib_issqn=2, tp_imunidade=1),
    "exportacao": dict(trib_issqn=3, cod_pais_prestacao="US",
                       com_ext=D.ComExt(md_prestacao=1, n_fatura="2026001", v_fatura=Decimal("200"))),
    "nao_incidencia": dict(trib_issqn=4),
    "exigibilidade_suspensa": dict(exig_susp_tipo=1, exig_susp_processo="00012345620268070001"),
    "beneficio_municipal_percentual": dict(op=D.NAO_OPTANTE, bm_numero="53001080400001", bm_p_red=Decimal("10")),
    "beneficio_municipal_valor": dict(op=D.NAO_OPTANTE, bm_numero="53001080400001", bm_v_red=Decimal("50")),
    "deducao_construcao": dict(cod_trib_nac="070201", ajuste_bc_v=Decimal("100"), obra_cno="123456789012"),
    "evento": dict(cod_trib_nac="171001", evento=D.Evento("Feira", dt.date(2026, 12, 1), dt.date(2026, 12, 2),
                                                          id_evento="EVT1")),
    "descontos_info": dict(desc_incond=Decimal("10"), desc_cond=Decimal("5"), info_compl="Pedido 1"),
    "com_ibs_cbs": dict(ibscbs=ibs()),
    "nao_optante_com_ibs_cbs": dict(op=D.NAO_OPTANTE, piscofins_cst="01", aliq_pis=Decimal("0.65"),
                                    aliq_cofins=Decimal("3.00"), ibscbs=ibs()),
}


@pytest.mark.parametrize("nome", CENARIOS)
def test_dps_de_cada_regime_e_situacao_valida_no_xsd(nome, esquema):
    kw = dict(CENARIOS[nome])
    op = kw.pop("op", D.ME_EPP)
    d = dados(op, **kw)
    assert D.validar(d) == [], D.validar(d)
    raiz = D.montar_dps_v102(d)[0]
    ok = esquema.validate(raiz)
    assert ok, "\n".join(str(e) for e in esquema.error_log)
