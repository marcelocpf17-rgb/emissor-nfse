from decimal import Decimal

from lxml import etree

from app.motor import dps as D
from app.motor.assinatura import assinar
from app.motor.certificado import Certificado
from conftest import CNPJ, SENHA_PFX, gerar_pfx

N = "{%s}" % D.NS


def dados(**kw):
    base = dict(
        tp_amb=2, serie="1", numero=7,
        prestador=D.Prestador(CNPJ, "5300108", D.ME_EPP, 1, inscricao_municipal="123", informar_im=True),
        tomador=D.Tomador("CLIENTE", "60779342000183", cod_municipio="5300108", cep="70307901",
                          logradouro="RUA A", numero="1", bairro="CENTRO", inscricao_municipal="9"),
        servico=D.Servico("010302", "Hospedagem", Decimal("1"), "5300108", "115090000",
                          aliquota_iss=Decimal("5"), p_tot_trib_sn=Decimal("6")))
    base.update(kw)
    return D.DadosDPS(**base)


def filhos(el):
    return [c.tag.replace(N, "") for c in el]


def test_ordem_leiaute_102_e_regras_da_poc():
    raiz, ident = D.montar_dps_v102(dados())
    assert ident == "DPS53001082" + CNPJ + "00001" + "7".zfill(15)
    inf = raiz.find(N + "infDPS")
    assert raiz.get("versao") == "1.02"
    ordem = filhos(inf)
    # NT 009: finNFSe antes de cLocEmi; indDest logo após toma
    assert ordem.index("finNFSe") + 1 == ordem.index("cLocEmi")
    assert ordem.index("toma") + 1 == ordem.index("indDest")
    # DF: sem IM no prestador e no tomador (E0120)
    assert inf.find(f"{N}prest/{N}IM") is None
    assert inf.find(f"{N}toma/{N}IM") is None
    # Simples sem retenção: sem alíquota (E0625)
    assert inf.find(f".//{N}pAliq") is None
    # cNBS antes de xDescServ
    assert filhos(inf.find(f"{N}serv/{N}cServ")) == ["cTribNac", "cNBS", "xDescServ"]
    assert inf.find(f".//{N}pTotTribSN").text == "6.00"


def test_aliquota_vai_quando_ha_retencao():
    d = dados()
    d.servico.tp_ret_issqn = 2
    raiz, _ = D.montar_dps_v102(d)
    assert raiz.find(f".//{N}pAliq").text == "5.00"


def test_im_fora_do_df_quando_marcada():
    d = dados()
    d.prestador.cod_municipio = "3550308"
    raiz, _ = D.montar_dps_v102(d)
    assert raiz.find(f".//{N}prest/{N}IM").text == "123"


def test_substituicao_logo_apos_cloc_emi():
    d = dados(substituicao=D.Substituicao("A" * 50, "99", "Correcao do valor da nota"))
    inf = D.montar_dps_v102(d)[0].find(N + "infDPS")
    o = filhos(inf)
    assert o.index("cLocEmi") + 1 == o.index("subst")


def test_tomador_exterior():
    d = dados(tomador=D.Tomador("ACME INC", nif="123456789", cod_pais="US", cidade_ext="Austin",
                                logradouro="Main St", bairro="Downtown"))
    assert D.validar(d) == []
    toma = D.montar_dps_v102(d)[0].find(f".//{N}toma")
    assert filhos(toma)[0] == "NIF"
    assert toma.find(f".//{N}endExt/{N}cPais").text == "US"


def test_ibscbs():
    d = dados()
    d.servico.ibscbs = D.IbsCbs("100301", "000", "000001")
    g = D.montar_dps_v102(d)[0].find(f".//{N}IBSCBS")
    assert g.find(f"{N}cIndOp").text == "100301"
    assert g.find(f".//{N}cClassTrib").text == "000001"


def test_validacao_em_portugues():
    d = dados()
    d.tomador.cep = "123"
    d.servico.valor = Decimal("0")
    msgs = D.validar(d)
    assert any("CEP" in m for m in msgs) and any("valor" in m for m in msgs)


def test_assinatura_e_leitura_do_certificado():
    cert = Certificado(gerar_pfx(), SENHA_PFX)
    assert cert.info().cnpj == CNPJ
    raiz, ident = D.montar_dps_v102(dados())
    xml = assinar(raiz, ident, cert)
    doc = etree.fromstring(xml)
    sig = doc.find("{http://www.w3.org/2000/09/xmldsig#}Signature")
    assert sig is not None and sig.prefix is None
    assert sig.find(".//{http://www.w3.org/2000/09/xmldsig#}Reference").get("URI") == "#" + ident


def test_leiaute_desconhecido():
    import pytest
    with pytest.raises(ValueError):
        D.leiaute("9.99")


def test_busca_na_sefin_atravessa_dps_recusadas_no_inicio():
    """Na prova de conceito as DPS 1 a 4 foram recusadas e a 5 virou a primeira nota."""
    from app import numeracao as N
    from app.motor.sefin import Sefin
    from app.motor.simulador import SefinFalsa
    f = SefinFalsa()
    for n in (5, 8, 9, 10):
        f.notas[D.id_dps("5300108", CNPJ, "1", n)] = "chave"
    assert N.pela_sefin(Sefin("restrita", sessao=f), "5300108", CNPJ, "1") == 10


def test_adn_aceita_xml_em_base64_sem_gzip():
    import base64
    from app.motor.sefin import _decodificar_xml
    assert _decodificar_xml(base64.b64encode(b"<a/>").decode()) == b"<a/>"
    assert _decodificar_xml("<a/>") == b"<a/>"
    assert _decodificar_xml("nao-e-xml") is None


def test_adn_tenta_sem_lote_quando_400():
    from app.motor.sefin import Adn
    from app.motor.simulador import Resp

    class Http:
        def __init__(self):
            self.chamadas = []

        def get(self, url, params=None, timeout=None):
            self.chamadas.append((url, dict(params or {})))
            if "lote" in (params or {}):
                return Resp(400, {"erros": [{"Codigo": "E2", "Descricao": "Parâmetro inválido"}]})
            return Resp(404, {})

    h = Http()
    adn = Adn("restrita", sessao=h, pausa=0)
    assert adn.lote(0, CNPJ) == ([], True)
    assert adn.lote(5, CNPJ) == ([], True)
    assert h.chamadas[-1][1] == {"cnpjConsulta": CNPJ}  # lembrou a variação que funcionou


def test_e1235_mostra_o_campo():
    from app.motor.erros import traduzir
    msg = traduzir("E1235", "Falha (The element 'cServ' in namespace 'x' has invalid child element 'cNBS'.)")
    assert "cServ" in msg or "NBS" in msg
    assert "equipe" not in msg


def test_ibscbs_conforme_leiaute_do_ambiente():
    for direto, caminho in ((True, ["valores", "trib", "CST"]), (False, ["valores", "trib", "gIBSCBS", "CST"])):
        d = dados(ibscbs_trib_direto=direto)
        d.servico.ibscbs = D.IbsCbs("100301", "000", "000001")
        g = D.montar_dps_v102(d)[0].find(f".//{N}IBSCBS")
        assert g.find("/".join(N + c for c in caminho)) is not None, caminho
        assert (g.find(f"{N}valores/{N}trib/{N}gIBSCBS") is None) == direto


def test_retencoes_federais_no_xml():
    d = dados()
    d.servico.v_ret_irrf = Decimal("15")
    d.servico.v_ret_cp = Decimal("110")
    d.servico.v_ret_pis = Decimal("6.5")
    d.servico.v_ret_cofins = Decimal("30")
    d.servico.v_ret_csll = Decimal("10")
    d.servico.valor = Decimal("1000")
    fed = D.montar_dps_v102(d)[0].find(f".//{N}tribFed")
    assert [c.tag.replace(N, "") for c in fed] == ["piscofins", "vRetCP", "vRetIRRF", "vRetCSLL"]
    assert fed.find(f"{N}piscofins/{N}tpRetPisCofins").text == "3"
    assert fed.find(f"{N}vRetCSLL").text == "46.50"     # NT 007: PIS + COFINS + CSLL
    assert D.codigo_ret_piscofins(False, False, True) == 8
    d.servico.v_ret_cp = Decimal("2000")
    assert any("total retido" in e for e in D.validar(d))


def test_descontos_local_exterior_e_info_complementar():
    d = dados()
    s = d.servico
    s.valor, s.desc_incond, s.desc_cond = Decimal("100"), Decimal("10"), Decimal("5")
    s.info_compl = "Pedido 123"
    s.cod_pais_prestacao = "US"
    s.com_ext = D.ComExt(md_prestacao=1, tp_moeda="220", n_fatura="123", v_fatura=Decimal("20"))
    assert D.validar(d) == []
    raiz = D.montar_dps_v102(d)[0]
    serv = raiz.find(f".//{N}serv")
    assert [c.tag.replace(N, "") for c in serv] == ["locPrest", "cServ", "comExt", "infoCompl"]
    assert serv.find(f"{N}locPrest/{N}cPaisPrestacao").text == "US"
    val = raiz.find(f".//{N}valores")
    assert [c.tag.replace(N, "") for c in val][:2] == ["vServPrest", "vDescCondIncond"]
    assert val.find(f"{N}vDescCondIncond/{N}vDescIncond").text == "10.00"
    s.com_ext = None
    assert any("comércio exterior" in e for e in D.validar(d))


def test_imunidade_exigibilidade_bm_ajuste_obra_evento_intermediario():
    import datetime as dt
    d = dados()
    s = d.servico
    s.exig_susp_tipo, s.exig_susp_processo = 1, "00012345620268070001"
    s.bm_numero, s.bm_p_red = "53001080400001", Decimal("10")
    s.ajuste_bc_v = Decimal("0.20")
    s.cod_trib_nac = "070201"     # construção civil: dedução permitida para ME/EPP
    s.obra_cno = "900012345678"
    d.intermediario = D.Tomador("AGENCIA", "11222333000181", cod_municipio="5300108", cep="70000000",
                                logradouro="RUA B", bairro="CENTRO")
    assert D.validar(d) == []
    raiz = D.montar_dps_v102(d)[0]
    inf = raiz.find(f"{N}infDPS")
    tags = [c.tag.replace(N, "") for c in inf]
    assert tags.index("indDest") == tags.index("toma") + 1 and tags.index("interm") == tags.index("indDest") + 1
    tm = raiz.find(f".//{N}tribMun")
    assert [c.tag.replace(N, "") for c in tm][:4] == ["tribISSQN", "exigSusp", "BM", "tpRetISSQN"]
    assert [c.tag.replace(N, "") for c in raiz.find(f".//{N}serv")] == ["locPrest", "cServ", "obra"]
    assert raiz.find(f".//{N}exigSusp/{N}nProcesso").text == "0" * 10 + "00012345620268070001"   # 30 dígitos
    s.evento = D.Evento("Feira X", dt.date(2026, 12, 1), dt.date(2026, 12, 3), id_evento="EVT1")
    assert any("E0392" in e for e in D.validar(d))          # evento não vale em construção civil
    s.cod_trib_nac, s.obra_cno, s.ajuste_bc_v = "171001", None, None
    assert D.validar(d) == []
    assert [c.tag.replace(N, "") for c in D.montar_dps_v102(d)[0].find(f".//{N}serv")] == ["locPrest", "cServ", "atvEvento"]
    s.cod_trib_nac, s.obra_cno = "010302", "900012345678"
    assert any("E0372" in e for e in D.validar(d))
    assert raiz.find(f".//{N}vAjusteBC/{N}vAjusteBCISSQN").text == "0.20"
    s.cod_trib_nac, s.obra_cno, s.evento, s.ajuste_bc_v = "070201", None, None, Decimal("0.20")
    s.trib_issqn = 2
    erros = D.validar(d)
    assert any("imunidade" in e for e in erros) and any("Dedução" in e for e in erros)


def test_e0455_deducao_simples_so_em_alguns_servicos():
    d = dados()
    d.servico.ajuste_bc_p = Decimal("10")
    assert any("E0455" in e for e in D.validar(d))       # 010302 não permite
    d.prestador.op_simples = D.NAO_OPTANTE if hasattr(D, "NAO_OPTANTE") else 1
    assert not any("E0455" in e for e in D.validar(d))


def test_piscofins_proprio_e_tributos_aproximados_fora_do_simples():
    d = dados()
    d.prestador.op_simples = D.NAO_OPTANTE
    s = d.servico
    s.valor, s.piscofins_cst = Decimal("1000"), "01"
    s.aliq_pis, s.aliq_cofins = Decimal("0.65"), Decimal("3")
    s.p_trib_fed, s.p_trib_est, s.p_trib_mun = Decimal("13.45"), Decimal("0"), Decimal("5")
    raiz = D.montar_dps_v102(d)[0]
    pc = raiz.find(f".//{N}piscofins")
    assert [c.tag.replace(N, "") for c in pc] == ["CST", "vBCPisCofins", "pAliqPis", "pAliqCofins", "vPis", "vCofins", "tpRetPisCofins"]
    assert pc.find(f"{N}vPis").text == "6.50" and pc.find(f"{N}vCofins").text == "30.00"
    assert raiz.find(f".//{N}totTrib/{N}pTotTrib/{N}pTotTribMun").text == "5.00"
