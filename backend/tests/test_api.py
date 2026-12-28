def emitir(api, cli, srv, valor="1.00"):
    return api.post("/api/notas", json={"cliente_id": cli["id"], "servico_id": srv["id"], "valor": valor})


def test_fluxo_completo(empresa_pronta, sefin):
    api, cli, srv = empresa_pronta
    previa = api.post("/api/notas/previa", json={"cliente_id": cli["id"], "servico_id": srv["id"],
                                                 "valor": "180.00"}).json()
    assert previa["ok"] and previa["numero_dps"] == 10 and previa["aliquota_informada"] is False

    r = emitir(api, cli, srv, "180.00")
    assert r.status_code == 200, r.text
    nota = r.json()
    assert nota["situacao"] == "autorizada" and len(nota["chave"]) == 50 and nota["numero_dps"] == 10

    pdf = api.get(f"/api/notas/{nota['id']}/pdf")
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
    assert api.get(f"/api/notas/{nota['id']}/xml").status_code == 200

    painel = api.get("/api/painel").json()
    assert painel["mes"]["quantidade"] == 1 and painel["mes"]["total"] in ("180.00", "180")

    # substituição
    r = api.post(f"/api/notas/{nota['id']}/substituir", json={
        "cliente_id": cli["id"], "servico_id": srv["id"], "valor": "180.00",
        "motivo": "Valor informado errado na nota"})
    assert r.status_code == 200, r.text
    nova = r.json()
    assert nova["substitui_id"] == nota["id"] and nova["numero_dps"] == 11
    assert api.get(f"/api/notas/{nota['id']}").json()["situacao"] == "substituida"

    # cancelamento
    r = api.post(f"/api/notas/{nova['id']}/cancelar", json={"motivo": "Servico nao foi prestado ao cliente"})
    assert r.status_code == 200, r.text
    assert r.json()["situacao"] == "cancelada" and len(sefin.eventos) == 1
    assert api.get(f"/api/notas/{nova['id']}/pdf").content[:4] == b"%PDF"

    assert len(api.get("/api/notas").json()) == 2
    z = api.get("/api/exportar", params={"inicio": "2000-01-01", "fim": "2100-01-01"})
    assert z.status_code == 200 and z.content[:2] == b"PK"


def test_e999_tenta_de_novo_sem_duplicar(empresa_pronta, sefin):
    api, cli, srv = empresa_pronta
    sefin.roteiro = ["E999", "E999"]
    nota = emitir(api, cli, srv).json()
    assert nota["situacao"] == "autorizada" and nota["tentativas"] == 3
    assert len(sefin.notas) == 1


def test_timeout_confere_antes_de_reenviar(empresa_pronta, sefin):
    api, cli, srv = empresa_pronta
    sefin.roteiro = ["TIMEOUT_DEPOIS_DE_AUTORIZAR"]
    nota = emitir(api, cli, srv).json()
    # a primeira chegou na Sefin; o app descobre pelo GET /dps e não reenvia
    assert nota["situacao"] == "autorizada" and len(sefin.envios) == 1


def test_instabilidade_persistente_vira_pendente(empresa_pronta, sefin):
    api, cli, srv = empresa_pronta
    sefin.roteiro = ["E999"] * 4
    nota = emitir(api, cli, srv).json()
    assert nota["situacao"] == "pendente"
    r = api.post(f"/api/notas/{nota['id']}/atualizar").json()
    assert r["situacao"] == "autorizada"


def test_rejeicao_traduzida(empresa_pronta, sefin):
    api, cli, srv = empresa_pronta
    sefin.roteiro = ["E0625"]
    nota = emitir(api, cli, srv).json()
    assert nota["situacao"] == "rejeitada"
    assert "alíquota" in nota["erros"][0]["mensagem"]


def test_pre_validacao_bloqueia_antes_de_enviar(empresa_pronta, sefin):
    api, cli, srv = empresa_pronta
    api.put(f"/api/clientes/{cli['id']}", json={**{k: v for k, v in cli.items() if k != "id"}, "cep": "123"})
    r = emitir(api, cli, srv)
    assert r.status_code == 400 and "CEP" in r.json()["detail"]["mensagens"][0]
    assert sefin.envios == []


def test_certificado_de_outro_cnpj_recusado(api):
    from conftest import SENHA_PFX, gerar_pfx
    api.put("/api/empresa", json={"cnpj": "36565605000177", "razao_social": "X", "cod_municipio": "5300108",
                                  "op_simples": 2})
    r = api.post("/api/certificado", files={"arquivo": ("a1.pfx", gerar_pfx("11222333000181"))},
                 data={"senha": SENHA_PFX, "consentimento": "true"})
    assert r.status_code == 400 and "diferente" in r.json()["detail"]["mensagens"][0]
    r = api.post("/api/certificado", files={"arquivo": ("a1.pfx", gerar_pfx())},
                 data={"senha": "errada", "consentimento": "true"})
    assert r.status_code == 400 and "Senha" in r.json()["detail"]["mensagens"][0]


def test_isolamento_entre_empresas(empresa_pronta):
    api, cli, srv = empresa_pronta
    tok = api.post("/api/auth/cadastro", json={"aceite_termos": True, "nome": "Outro", "email": "outro@exemplo.com",
                                               "senha": "senha-forte-2"}).json()["token"]
    api.put("/api/empresa", json={"cnpj": "11222333000181", "razao_social": "OUTRA", "cod_municipio": "3550308",
                                  "op_simples": 2}, headers={"Authorization": f"Bearer {tok}"})
    r = api.get(f"/api/clientes/{cli['id']}", headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code in (404, 405)
    r = api.put(f"/api/clientes/{cli['id']}", json={"nome": "invasor"}, headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 404


def test_importar_xml_de_nota_emitida(empresa_pronta, sefin):
    api, cli, srv = empresa_pronta
    nota = emitir(api, cli, srv, "180.00").json()
    xml = api.get(f"/api/notas/{nota['id']}/xml").content
    r = api.post("/api/importar-xml", files={"arquivo": ("nota.xml", xml)})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["servico"]["cod_trib_nac"] == "010302" and d["servico"]["cod_nbs"] == "115090000"
    assert d["servico"]["valor_padrao"] == "180.00" and d["cliente"]["documento"] == "60779342000183"
    assert d["outro_prestador"] is False
    assert api.post("/api/importar-xml", files={"arquivo": ("x.xml", b"<a/>")}).status_code == 400
    bomba = b'<?xml version="1.0"?><!DOCTYPE a [<!ENTITY x SYSTEM "file:///etc/passwd">]><a>&x;</a>'
    assert api.post("/api/importar-xml", files={"arquivo": ("x.xml", bomba)}).status_code == 400


def test_painel_mostra_passos(empresa_pronta):
    api, _, _ = empresa_pronta
    p = api.get("/api/painel").json()["passos"]
    assert p == {"empresa": True, "certificado": True, "cliente": True, "servico": True}


def _nota_externa(sefin, serie, numero):
    """Simula uma nota emitida fora do app (Emissor Web, outro sistema)."""
    from decimal import Decimal
    from app.motor import dps as D
    from app.motor.assinatura import assinar
    from app.motor.certificado import Certificado
    from conftest import CNPJ, SENHA_PFX, gerar_pfx
    d = D.DadosDPS(tp_amb=2, serie=serie, numero=numero, prestador=D.Prestador(CNPJ, "5300108", 3, 1),
                   tomador=D.Tomador("X", "60779342000183", cod_municipio="5300108", cep="70307901",
                                     logradouro="R", bairro="B"),
                   servico=D.Servico("010302", "S", Decimal("1"), "5300108"))
    raiz, ident = D.montar_dps_v102(d)
    sefin._autorizar(assinar(raiz, ident, Certificado(gerar_pfx(), SENHA_PFX)))


def test_descobre_numeracao_nos_portais(empresa_pronta, sefin):
    api, cli, srv = empresa_pronta     # série do Drux: 1
    for n in (1, 2, 3, 5, 8):          # buracos = DPS rejeitadas
        _nota_externa(sefin, "1", n)
    _nota_externa(sefin, "70001", 565)  # nota do sistema da prefeitura
    _nota_externa(sefin, "7", 40)       # outro programa, em outra série
    sefin.xmls = sefin.xmls[:4] + sefin.xmls[5:]   # o ADN ainda não distribuiu a nº 8 (atraso)
    r = api.post("/api/empresa/descobrir-numeracao").json()
    series = {s["serie"]: s for s in r["series"]}
    assert series["1"]["ultimo"] == 8 and series["1"]["do_drux"]    # a Sefin achou o 8
    assert not series["70001"]["do_drux"] and not series["7"]["do_drux"]
    assert (r["serie"], r["proximo"]) == ("1", 9)       # não pula para a série 7 nem para a 70001
    assert r["empresa"]["serie"] == "1" and r["empresa"]["numero_inicial"] == 9   # já aplicado
    assert r["resumo"]["ultima_nfse"] == "7"
    assert any("outros canais" in a for a in r["avisos"])


def test_adn_recebe_o_cnpj_mesmo_com_certificado_da_propria_empresa(empresa_pronta, sefin):
    api, _, _ = empresa_pronta     # sem cnpjConsulta o ADN recusa (HTTP 400) desde 03/11/2026
    _nota_externa(sefin, "1", 3)
    r = api.post("/api/empresa/descobrir-numeracao").json()
    assert r["fonte"] == "adn" and r["confirmada"] and r["resumo"]["documentos"] == 1 and r["proximo"] == 4


def _responder(sefin, trecho, status):
    from app.motor.simulador import Resp
    real = sefin.get
    sefin.get = lambda url, **k: Resp(status, {"StatusProcessamento": "REJEICAO", "Erros": []}) \
        if trecho in url else real(url, **k)


def test_lista_do_portal_fora_nao_atrapalha_nem_mostra_texto_tecnico(empresa_pronta, sefin):
    api, _, _ = empresa_pronta
    _nota_externa(sefin, "1", 1)
    _responder(sefin, "/DFe/", 400)
    r = api.post("/api/empresa/descobrir-numeracao").json()
    assert r["fonte"] == "sefin" and r["confirmada"] and r["proximo"] == 2
    assert "não impede a emissão" in r["avisos"][0]
    assert not any("HTTP" in a or "{" in a for a in r["avisos"])


def test_falha_da_sefin_nao_vira_numero_livre(empresa_pronta, sefin):
    api, _, _ = empresa_pronta     # começa no número 10
    for status in (400, 403, 503):
        _responder(sefin, "/dps/", status)
        r = api.post("/api/empresa/descobrir-numeracao").json()
        assert not r["confirmada"] and not r["aplicado"] and r["empresa"]["numero_inicial"] == 10
        assert any("mantivemos o número" in a for a in r["avisos"])


def test_trocar_ambiente_na_hora(empresa_pronta):
    api, _, _ = empresa_pronta
    r = api.put("/api/empresa/ambiente", json={"ambiente": "producao"}).json()
    assert r["ambiente"] == "producao" and r["serie"] == "1" and r["numero_inicial"] == 1
    r = api.put("/api/empresa/ambiente", json={"ambiente": "restrita"}).json()
    assert r["numero_inicial"] == 10


def test_serie_fora_da_faixa_do_app(empresa_pronta):
    api, _, _ = empresa_pronta
    base = {k: v for k, v in api.get("/api/empresa").json().items() if k != "proximo_numero"}
    assert api.put("/api/empresa", json={**base, "serie": "70000"}).status_code == 422


def test_pula_numero_ja_usado_fora_do_app(empresa_pronta, sefin):
    api, cli, srv = empresa_pronta     # empresa começa no número 10

    real = sefin.post

    def post(url, json=None, timeout=None):
        import base64
        import gzip
        from lxml import etree
        if url.endswith("/nfse"):
            xml = gzip.decompress(base64.b64decode(json["dpsXmlGZipB64"]))
            ident = etree.fromstring(xml)[0].get("Id")
            if ident in sefin.notas:
                from app.motor.simulador import Resp
                return Resp(400, {"erros": [{"Codigo": "E0014", "Descricao": "DPS ja utilizada"}]})
        return real(url, json=json, timeout=timeout)
    sefin.post = post
    _nota_externa(sefin, "1", 10)
    _nota_externa(sefin, "1", 11)
    nota = emitir(api, cli, srv).json()
    assert nota["situacao"] == "autorizada" and nota["numero_dps"] == 12


def test_numeracao_separada_por_ambiente(empresa_pronta):
    api, _, _ = empresa_pronta
    base = {k: v for k, v in api.get("/api/empresa").json().items() if k not in ("proximo_numero",)}
    assert base["numero_inicial"] == 10
    r = api.put("/api/empresa", json={**base, "ambiente": "producao"}).json()
    assert r["trocou_ambiente"] and r["serie"] == "1" and r["numero_inicial"] == 1
    r = api.put("/api/empresa", json={**r, "numero_inicial": 50}).json()
    assert not r["trocou_ambiente"]
    r = api.put("/api/empresa", json={**r, "ambiente": "restrita"}).json()
    assert r["numero_inicial"] == 10      # voltou a numeração de testes
    r = api.put("/api/empresa", json={**r, "ambiente": "producao"}).json()
    assert r["numero_inicial"] == 50


def test_migracao_cria_coluna_nova(tmp_path):
    from sqlalchemy import create_engine, inspect, text
    from app.db import completar_colunas
    motor = create_engine(f"sqlite:///{tmp_path}/velho.db")
    with motor.begin() as c:
        c.execute(text("CREATE TABLE empresas (id INTEGER PRIMARY KEY, cnpj VARCHAR(14))"))
    completar_colunas(motor)
    assert "numeracao_ambientes" in {c["name"] for c in inspect(motor).get_columns("empresas")}


def test_email_minusculo_e_cliente_que_retem_iss(empresa_pronta):
    api, cli, srv = empresa_pronta
    dados = {**{k: v for k, v in cli.items() if k != "id"}, "email": " Fulano@Exemplo.COM ", "retem_iss": True}
    r = api.put(f"/api/clientes/{cli['id']}", json=dados)
    assert r.status_code == 200, r.text
    assert r.json()["email"] == "fulano@exemplo.com" and r.json()["retem_iss"] is True
    # cliente substituto tributário: ISS sai retido pelo tomador, com alíquota
    previa = api.post("/api/notas/previa", json={"cliente_id": cli["id"], "servico_id": srv["id"], "valor": "10.00",
                                                   "retencoes": {"aliquota_iss": "2.79"}}).json()
    assert previa["ok"] and previa["iss_retido"] and previa["aliquota_informada"]


def test_reenviar_nota_recusada_e_todas(empresa_pronta, sefin):
    api, cli, srv = empresa_pronta
    sefin.roteiro = ["E1235"]
    r = emitir(api, cli, srv, "50.00").json()
    assert r["situacao"] == "rejeitada"
    numero = r["numero_dps"]
    n = api.post(f"/api/notas/{r['id']}/reenviar")
    assert n.status_code == 200, n.text
    assert n.json()["situacao"] == "autorizada" and n.json()["numero_dps"] == numero
    assert api.post("/api/notas/reenviar").json()["emitidas"] == 0
    assert api.post(f"/api/notas/{n.json()['id']}/reenviar").status_code == 400


def test_substituicao_simples_trava_valor_e_competencia(empresa_pronta, sefin):
    api, cli, srv = empresa_pronta
    nota = emitir(api, cli, srv, "100.00").json()
    assert api.get(f"/api/notas/{nota['id']}").json()["substituicao_restrita"] is True
    base = {"cliente_id": cli["id"], "servico_id": srv["id"], "motivo": "Descricao do servico estava errada"}
    r = api.post(f"/api/notas/{nota['id']}/substituir", json={**base, "valor": "90.00"})
    assert r.status_code == 400 and "E0063" in r.text and "cancele" in r.text
    r = api.post(f"/api/notas/{nota['id']}/substituir", json={**base, "valor": "100.00", "descricao": "Nova descricao"})
    assert r.status_code == 200, r.text
    assert r.json()["competencia"] == nota["competencia"]


def test_rascunho_de_substituicao_recusado_pode_ser_corrigido_ou_excluido(empresa_pronta, sefin):
    api, cli, srv = empresa_pronta
    orig = emitir(api, cli, srv, "180.00").json()
    sefin.roteiro = ["E1235"]
    sub = api.post(f"/api/notas/{orig['id']}/substituir", json={
        "cliente_id": cli["id"], "servico_id": srv["id"], "valor": "180.00",
        "descricao": "Descricao corrigida", "motivo": "Descricao do servico estava errada"}).json()
    assert sub["situacao"] == "rejeitada"
    det = api.get(f"/api/notas/{sub['id']}").json()
    assert det["substitui"]["id"] == orig["id"] and det["substituicao_restrita"] is True
    assert api.get("/api/notas").json()[0]["substitui_numero"] == orig["numero_nfse"]
    # valor diferente: bloqueado pela regra E0063
    r = api.post(f"/api/notas/{sub['id']}/reenviar", json={"valor": "190.00"})
    assert r.status_code == 400 and "E0063" in r.text
    # corrigindo só a descrição: emite e marca a original como substituída
    r = api.post(f"/api/notas/{sub['id']}/reenviar", json={"descricao": "Descricao certa"})
    assert r.status_code == 200 and r.json()["situacao"] == "autorizada", r.text
    assert api.get(f"/api/notas/{orig['id']}").json()["situacao"] == "substituida"
    # excluir: só recusadas
    assert api.delete(f"/api/notas/{orig['id']}").status_code == 400
    sefin.roteiro = ["E1235"]
    rec = emitir(api, cli, srv, "5.00").json()
    assert api.delete(f"/api/notas/{rec['id']}").status_code == 200
    assert api.get(f"/api/notas/{rec['id']}").status_code == 404


def test_403_do_servidor_nao_e_recusa(empresa_pronta, sefin):
    api, cli, srv = empresa_pronta
    sefin.roteiro = ["403"]
    antes = len(sefin.envios)
    nota = emitir(api, cli, srv).json()
    assert nota["situacao"] == "pendente" and len(sefin.envios) == antes + 1   # sem insistir
    e = nota["erros"][0]
    assert e["codigo"] == "ACESSO_NEGADO" and "<" not in e["mensagem"] and "Nada foi emitido" in e["mensagem"]
    assert e["descricao"] == "HTTP 403: 403 - Forbidden: Access is denied."
    # depois de liberado, "Conferir no portal" emite sem duplicar
    r = api.post(f"/api/notas/{nota['id']}/atualizar").json()
    assert r["situacao"] == "autorizada"


def test_erro_403_antigo_aparece_traduzido():
    from app.api.rotas import _erro_atual
    antigo = {"codigo": "403", "descricao": "{'_texto': '<!DOCTYPE html>\\r\\n<html><head><title>403 - Forbidden: Access is denied.",
              "mensagem": "O portal recusou a nota (403): ..."}
    novo = _erro_atual(antigo)
    assert novo["codigo"] == "ACESSO_NEGADO" and "Forbidden" in novo["descricao"] and "<" not in novo["descricao"]


def test_substituta_que_ficou_aguardando_marca_original_como_substituida(empresa_pronta, sefin):
    api, cli, srv = empresa_pronta
    orig = emitir(api, cli, srv, "180.00").json()
    sefin.roteiro = ["403"]
    sub = api.post(f"/api/notas/{orig['id']}/substituir", json={
        "cliente_id": cli["id"], "servico_id": srv["id"], "valor": "180.00",
        "descricao": "Descricao corrigida", "motivo": "Descricao do servico estava errada"}).json()
    assert sub["situacao"] == "pendente"
    assert api.post(f"/api/notas/{sub['id']}/atualizar").json()["situacao"] == "autorizada"
    o = api.get(f"/api/notas/{orig['id']}").json()
    assert o["situacao"] == "substituida" and o["eventos"][-1]["tipo"] == "substituicao"


def test_conserto_de_substituicoes_antigas(empresa_pronta, sefin):
    from app import models as m
    from app.db import Sessao
    from app.emissao import corrigir_substituicoes
    api, cli, srv = empresa_pronta
    orig = emitir(api, cli, srv, "180.00").json()
    sub = api.post(f"/api/notas/{orig['id']}/substituir", json={
        "cliente_id": cli["id"], "servico_id": srv["id"], "valor": "180.00",
        "descricao": "Outra", "motivo": "Descricao do servico estava errada"}).json()
    with Sessao() as db:   # simula o defeito antigo
        db.get(m.Nota, orig["id"]).situacao = "autorizada"
        db.commit()
        assert corrigir_substituicoes(db) == 1
    assert api.get(f"/api/notas/{orig['id']}").json()["situacao"] == "substituida"


def test_conserto_quando_a_substituta_ja_foi_substituida(empresa_pronta, sefin):
    from app import models as m
    from app.db import Sessao
    from app.emissao import corrigir_substituicoes
    api, cli, srv = empresa_pronta
    base = {"cliente_id": cli["id"], "servico_id": srv["id"], "valor": "180.00", "motivo": "Descricao do servico estava errada"}
    a = emitir(api, cli, srv, "180.00").json()
    b = api.post(f"/api/notas/{a['id']}/substituir", json={**base, "descricao": "B"}).json()
    api.post(f"/api/notas/{b['id']}/substituir", json={**base, "descricao": "C"})
    with Sessao() as db:   # defeito antigo: a primeira ficou "autorizada"
        db.get(m.Nota, a["id"]).situacao = "autorizada"
        db.commit()
        assert corrigir_substituicoes(db) == 1
    assert api.get(f"/api/notas/{a['id']}").json()["situacao"] == "substituida"


def test_emissao_com_retencoes_na_nota(empresa_pronta, sefin):
    api, cli, srv = empresa_pronta
    corpo = {"cliente_id": cli["id"], "servico_id": srv["id"], "valor": "1000.00",
             "retencoes": {"tp_ret_issqn": 2, "aliquota_iss": "2.00", "irrf": "15.00", "cp": "110.00"}}
    previa = api.post("/api/notas/previa", json=corpo).json()
    assert previa["ok"] and previa["valor_liquido"] == "855.00" and previa["iss_retido"]
    nota = api.post("/api/notas", json=corpo).json()
    assert nota["situacao"] == "autorizada" and nota["retencoes"]["irrf"] == "15.00"
    xml = sefin.envios[-1].decode()
    assert "<vRetIRRF>15.00</vRetIRRF>" in xml and "<tpRetISSQN>2</tpRetISSQN>" in xml and "<pAliq>2.00</pAliq>" in xml


def test_emissao_com_desconto_outra_cidade_e_info(empresa_pronta, sefin):
    api, cli, srv = empresa_pronta
    corpo = {"cliente_id": cli["id"], "servico_id": srv["id"], "valor": "1000.00",
             "extras": {"desc_incond": "100.00", "info_compl": "Contrato 45/2026", "local": "municipio",
                        "cod_municipio_prest": "3550308"}}
    previa = api.post("/api/notas/previa", json=corpo).json()
    assert previa["ok"] and previa["valor_liquido"] == "900.00" and previa["local_prestacao"] == "3550308"
    nota = api.post("/api/notas", json=corpo).json()
    assert nota["situacao"] == "autorizada" and nota["extras"]["info_compl"] == "Contrato 45/2026"
    xml = sefin.envios[-1].decode()
    assert "<cLocPrestacao>3550308</cLocPrestacao>" in xml and "<xInfComp>Contrato 45/2026</xInfComp>" in xml
    assert "<vDescIncond>100.00</vDescIncond>" in xml


def test_e0715_revogacao_indisponivel_vira_aguardando(empresa_pronta, sefin, monkeypatch):
    from app.motor import simulador
    api, cli, srv = empresa_pronta
    orig = simulador.SefinFalsa.post if hasattr(simulador.SefinFalsa, "post") else None
    chamadas = {"n": 0}

    def post(self, url, json=None, timeout=None):
        if url.endswith("/nfse") and chamadas["n"] < 4:
            chamadas["n"] += 1
            return simulador.Resp(400, {"erros": [{"Codigo": "E0715", "Descricao": "Certificado Digital da assinatura inválido.",
                                                   "Complemento": "Status RevocationStatusUnknown"}]})
        return orig(self, url, json=json, timeout=timeout)
    if orig is None:
        import pytest
        pytest.skip("simulador sem post")
    monkeypatch.setattr(simulador.SefinFalsa, "post", post)
    nota = emitir(api, cli, srv).json()
    assert nota["situacao"] == "pendente" and "falha do próprio portal" in nota["erros"][0]["mensagem"]


def test_reenvio_automatico_de_pendente(empresa_pronta, sefin, monkeypatch):
    import datetime as dt
    from app import models as m
    from app.db import Sessao
    from app.motor import simulador
    from app.reenvio_automatico import rodada
    api, cli, srv = empresa_pronta
    orig = simulador.SefinFalsa.post
    estado = {"falhar": True}

    def post(self, url, json=None, timeout=None):
        if url.endswith("/nfse") and estado["falhar"]:
            return simulador.Resp(400, {"erros": [{"Codigo": "E0715", "Descricao": "Certificado Digital da assinatura inválido.",
                                                   "Complemento": "Status RevocationStatusUnknown"}]})
        return orig(self, url, json=json, timeout=timeout)
    monkeypatch.setattr(simulador.SefinFalsa, "post", post)
    nota = emitir(api, cli, srv).json()
    assert nota["situacao"] == "pendente"
    agora = dt.datetime.now(dt.timezone.utc)
    with Sessao() as db:
        assert rodada(db, agora)["tentadas"] == 0          # 1ª passada só agenda
        assert db.get(m.Nota, nota["id"]).proxima_tentativa is not None
        assert rodada(db, agora + dt.timedelta(minutes=1))["tentadas"] == 0   # ainda não é hora
        r = rodada(db, agora + dt.timedelta(minutes=6))
        assert r["tentadas"] == 1 and r["autorizadas"] == 0
        assert db.get(m.Nota, nota["id"]).tentativas_auto == 1
        estado["falhar"] = False
        r = rodada(db, agora + dt.timedelta(minutes=20))
        assert r["autorizadas"] == 1
        n = db.get(m.Nota, nota["id"])
        assert n.situacao == "autorizada" and n.proxima_tentativa is None


def test_email_da_nota_ao_cliente(empresa_pronta, sefin, monkeypatch):
    from app import email_nota
    from app.config import config
    monkeypatch.setattr(config, "email_simulado", True)
    from app.db import Sessao
    api, cli, srv = empresa_pronta
    from app import models as m
    with Sessao() as db:
        db.get(m.Cliente, cli["id"] if isinstance(cli, dict) else cli).email = "cliente@exemplo.com"
        db.commit()
    email_nota.ENVIADOS.clear()
    nota = emitir(api, cli, srv).json()
    assert nota["situacao"] == "autorizada" and nota["email_situacao"] == "pendente"
    with Sessao() as db:
        email_nota.enviar_pendentes(db)
    n = api.get(f"/api/notas/{nota['id']}").json()
    assert n["email_situacao"] == "enviado" and n["email_para"] == "cliente@exemplo.com"
    if True:
        msg = email_nota.ENVIADOS[-1]
        assert "ambiente de testes" in msg["Subject"]
        assert {p.get_filename() for p in msg.iter_attachments()} == {f"{n['chave']}.pdf", f"{n['chave']}.xml"}
    r = api.post(f"/api/notas/{nota['id']}/email", json={"para": "Outro@Exemplo.com"})
    assert r.status_code == 200, r.text
    assert r.json()["email_para"] == "outro@exemplo.com" and email_nota.ENVIADOS[-1]["To"] == "outro@exemplo.com"
    assert api.post(f"/api/notas/{nota['id']}/email", json={"para": "invalido"}).status_code == 400


def test_email_recusado_explica_o_motivo_e_tenta_de_novo(empresa_pronta, sefin, monkeypatch):
    import datetime as dt
    import smtplib
    from app import email_nota, models as m
    from app.config import config
    from app.db import Sessao
    monkeypatch.setattr(config, "email_simulado", True)
    api, cli, srv = empresa_pronta
    with Sessao() as db:
        db.get(m.Cliente, cli["id"] if isinstance(cli, dict) else cli).email = "cliente@exemplo.com"
        db.commit()
    id_ = emitir(api, cli, srv).json()["id"]
    ver = lambda: api.get(f"/api/notas/{id_}").json()
    mandar_ok = email_nota._mandar

    def bloqueado(msg):
        raise smtplib.SMTPAuthenticationError(525, b"5.7.1 Unauthorized IP address")
    monkeypatch.setattr(email_nota, "_mandar", bloqueado)
    agora = dt.datetime.now(dt.timezone.utc)
    with Sessao() as db:
        assert email_nota.enviar_pendentes(db, agora) == 0
    n = ver()
    assert n["email_situacao"] == "erro" and "Authorized IPs" in n["email_motivo"] and n["email_proxima"]
    r = api.post(f"/api/notas/{id_}/email", json={})
    assert r.status_code == 400 and "Authorized IPs" in r.text

    # o serviço foi liberado: só sai quando chega a hora, e uma vez só
    monkeypatch.setattr(email_nota, "_mandar", mandar_ok)
    with Sessao() as db:
        assert email_nota.enviar_pendentes(db, agora + dt.timedelta(minutes=1)) == 0
        assert email_nota.enviar_pendentes(db, agora + dt.timedelta(minutes=6)) == 1
        assert email_nota.enviar_pendentes(db, agora + dt.timedelta(hours=1)) == 0
    assert ver()["email_situacao"] == "enviado" and ver()["email_proxima"] is None

    # falha antiga (sem próxima tentativa) e endereço recusado não são repetidos
    def recusado(msg):
        raise smtplib.SMTPRecipientsRefused({"x@y.com": (550, b"no such user")})
    monkeypatch.setattr(email_nota, "_mandar", recusado)
    with Sessao() as db:
        nota = db.get(m.Nota, id_)
        nota.email_situacao, nota.email_erro = "erro", "(525, b'5.7.1 Unauthorized IP address')"
        db.commit()
        assert "Authorized IPs" in ver()["email_motivo"]
        assert email_nota.enviar_pendentes(db, agora + dt.timedelta(hours=2)) == 0 and nota.email_tentativas == 1
        nota.email_situacao = "pendente"
        db.commit()
        email_nota.enviar_pendentes(db, agora)
    n = ver()
    assert n["email_proxima"] is None and "endereço do cliente" in n["email_motivo"]
