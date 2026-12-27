"""Banco Inter: conexão, boletos e extrato, com um banco simulado (nenhum teste fala com o Inter)."""
import datetime as dt
import io
import zipfile

import pytest
import requests
from cryptography.hazmat.primitives import serialization as S
from cryptography.hazmat.primitives.serialization import pkcs12

from app import banco as B
from app import models as m
from app.motor.inter import PERMISSOES, Inter
from app.motor.inter_simulado import InterFalso
from app.motor.simulador import Resp, gerar_pfx
from app.pendencias import hoje

HOJE = hoje()
MES = f"{HOJE:%Y-%m}"


def par(dias=365):
    chave, cert, _ = pkcs12.load_key_and_certificates(gerar_pfx(dias=dias), b"senha-teste")
    return (cert.public_bytes(S.Encoding.PEM),
            chave.private_bytes(S.Encoding.PEM, S.PrivateFormat.TraditionalOpenSSL, S.NoEncryption()))


CERT, CHAVE = par()


def msg(r):
    return " ".join(r.json()["detail"]["mensagens"])


@pytest.fixture
def base(empresa_pronta, monkeypatch):
    api, cli, srv = empresa_pronta
    inter = InterFalso()
    monkeypatch.setattr(B, "criar_inter", lambda *a: Inter(*a, sessao=inter))
    monkeypatch.setattr(B.config, "url_publica", "https://drux.exemplo")
    corpo = {k: cli[k] for k in ("nome", "documento", "cod_municipio", "cep", "logradouro", "numero", "bairro")}
    api.put(f"/api/clientes/{cli['id']}", json={**corpo, "cidade": "Brasília", "uf": "DF"}).raise_for_status()

    def vender(**k):
        r = api.post("/api/vendas", json={"cliente_id": cli["id"], "servico_id": srv["id"], "descricao": "ECNPJ A1",
                                          "valor": "150.00", "data": str(HOJE), "vencimento": str(HOJE), **k})
        assert r.status_code == 200, r.text
        return r.json()
    return api, inter, vender


def conectar(api, arquivos=None, **k):
    arquivos = arquivos or [("i.crt", CERT), ("i.key", CHAVE)]
    return api.post("/api/banco", files=[("arquivos", a) for a in arquivos], data={
        "client_id": "cliente-123", "segredo": "segredo-123", "consentimento": "true",
        "desde": str(HOJE - dt.timedelta(days=60)), **k})


@pytest.fixture
def ligado(base):
    r = conectar(base[0])
    assert r.status_code == 200, r.text
    return base


def boleto(api, v, **k):
    return api.post(f"/api/vendas/{v['id']}/boletos", json={"vencimento": str(HOJE + dt.timedelta(days=5)), **k})


def sincronizar():
    with abrir_sessao() as db:
        for con in db.scalars(B.select(m.ConexaoInter)):
            B.sincronizar(db, con)


def abrir_sessao():
    from app.db import Sessao
    return Sessao()


# ------------------------------------------------------------------ conexão
def test_conexao_guarda_cifrado_e_pede_so_extrato_e_cobranca(base):
    api, inter, _ = base
    assert api.get("/api/banco").json() == {"conectado": False}
    r = conectar(api)
    assert r.status_code == 200 and r.json()["conectado"] and r.json()["saldo"] == "10000.00", r.text
    assert "segredo-123" not in r.text and "cliente-123" not in r.text
    assert set(inter.escopos) == {PERMISSOES} == {"extrato.read boleto-cobranca.read boleto-cobranca.write"}
    with abrir_sessao() as db:
        con = db.scalar(B.select(m.ConexaoInter))
        guardado = con.client_id_cifrado + con.segredo_cifrado + con.certificado_cifrado + con.chave_cifrada
        assert b"segredo-123" not in guardado and b"PRIVATE KEY" not in guardado
        assert inter.aviso == f"https://drux.exemplo/api/inter/aviso/{con.segredo_aviso}" and con.aviso_ligado
    assert api.delete("/api/banco").json() == {"conectado": False}
    with abrir_sessao() as db:
        assert db.scalar(B.select(m.ConexaoInter)) is None


def test_arquivos_da_integracao(base):
    api, _, _ = base
    z = io.BytesIO()
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("Inter API_Certificado.crt", CERT)
        f.writestr("Inter API_Chave.key", CHAVE)
    assert conectar(api, [("chaves.zip", z.getvalue())]).status_code == 200
    assert "dois arquivos" in msg(conectar(api, [("i.crt", CERT)]))
    assert "mesma integração" in msg(conectar(api, [("i.crt", par()[0]), ("i.key", CHAVE)]))
    vencido = par(dias=0)
    assert "venceu" in msg(conectar(api, [("i.crt", vencido[0]), ("i.key", vencido[1])]))
    assert "recusou as chaves" in msg(conectar(api, segredo="errado"))
    assert conectar(api, consentimento="false").status_code == 400


# ------------------------------------------------------------------ boletos
def test_boleto_pago_da_baixa_e_o_extrato_nao_conta_em_dobro(ligado):
    api, inter, vender = ligado
    v = vender(numero_pedido="P-9")
    b = boleto(api, v, encargos=True).json()
    assert b["situacao"] == "A_RECEBER" and b["linha_digitavel"] and b["pix"] and b["pdf"]
    codigo, c = next(iter(inter.cobrancas.items()))
    assert c["corpo"]["pagador"]["cpfCnpj"] == "60779342000183" and len(c["corpo"]["seuNumero"]) <= 15
    assert c["corpo"]["valorNominal"] == 150.0 and c["corpo"]["multa"]["taxa"] == 2
    assert api.get(f"/api/boletos/{b['id']}/pdf").content.startswith(b"%PDF")
    assert "já tem um boleto" in msg(boleto(api, v))

    inter.pagar(codigo, "153.00")
    sincronizar()
    v = api.get(f"/api/vendas/{v['id']}").json()
    assert (v["recebido_em"], v["valor_recebido"]) == (str(HOJE), "153.00")
    assert v["nota"] is None                       # pago antes do serviço: nenhuma nota sai sozinha
    x, = api.get(f"/api/banco/movimentos?mes={MES}").json()
    assert "P-9" in x["ligado"] and x["pelo_boleto"]
    sincronizar()
    assert len(api.get(f"/api/banco/movimentos?mes={MES}").json()) == 1
    assert api.get(f"/api/financeiro/resumo?mes={MES}").json()["recebido"] == "153.00"
    assert "não pode ser desfeita" in msg(api.post(f"/api/vendas/{v['id']}/recebimento", json={}))
    assert api.post(f"/api/banco/movimentos/{x['id']}/desfazer").status_code == 400


def test_aviso_so_dispara_a_consulta_ao_banco(ligado):
    api, inter, vender = ligado
    v = vender()
    boleto(api, v)
    codigo, = inter.cobrancas
    caminho = inter.aviso.removeprefix("https://drux.exemplo")
    aviso = [{"codigoSolicitacao": codigo, "situacao": "RECEBIDO", "valorTotalRecebido": "150.00"}]
    sem_login = {"Authorization": ""}
    assert api.post("/api/inter/aviso/errado", json=aviso, headers=sem_login).status_code == 404
    assert api.post(caminho, json=aviso, headers=sem_login).status_code == 200
    assert api.get(f"/api/vendas/{v['id']}").json()["recebido_em"] is None      # aviso falso: o banco diz que não
    inter.pagar(codigo)
    api.post(caminho, json=aviso, headers=sem_login)
    assert api.get(f"/api/vendas/{v['id']}").json()["recebido_em"] == str(HOJE)


def test_boleto_aberto_trava_a_venda_ate_ser_cancelado(ligado):
    api, inter, vender = ligado
    v = vender()
    b = boleto(api, v).json()
    v = api.get(f"/api/vendas/{v['id']}").json()
    assert v["vencimento"] == b["vencimento"]
    assert "boleto em aberto" in msg(api.post(f"/api/vendas/{v['id']}/recebimento", json={"data": str(HOJE)}))
    assert "boleto em aberto" in msg(api.post(f"/api/vendas/{v['id']}/cancelar"))
    corpo = {k: v[k] for k in ("cliente_id", "servico_id", "descricao", "valor", "data", "vencimento")}
    assert api.put(f"/api/vendas/{v['id']}", json={**corpo, "valor": "99.00"}).status_code == 400
    assert api.put(f"/api/vendas/{v['id']}", json={**corpo, "numero_pedido": "P-1"}).status_code == 200
    assert api.post(f"/api/vendas/{v['id']}/prestado", json={"data": str(HOJE)}).status_code == 200
    assert api.post(f"/api/boletos/{b['id']}/cancelar").json()["situacao"] == "CANCELADO"
    assert api.post(f"/api/vendas/{v['id']}/recebimento", json={"data": str(HOJE)}).status_code == 200


def test_excluir_venda_respeita_boleto_e_extrato(ligado):
    api, inter, vender = ligado
    aberto, pago, extrato = vender(), vender(), vender(valor="90.00")
    b = boleto(api, aberto).json()
    assert "boleto em aberto" in msg(api.delete(f"/api/vendas/{aberto['id']}"))
    with abrir_sessao() as db:                  # sem conexão, o boleto continua pagável no banco
        con = db.scalar(B.select(m.ConexaoInter))
        con.empresa_id, empresa = 999, con.empresa_id
        db.commit()
        assert "boleto em aberto" in msg(api.delete(f"/api/vendas/{aberto['id']}"))
        con.empresa_id = empresa
        db.commit()
    api.post(f"/api/boletos/{b['id']}/cancelar")
    assert api.delete(f"/api/vendas/{aberto['id']}").status_code == 200
    boleto(api, pago)
    inter.pagar(list(inter.cobrancas)[-1])
    inter.movimentar("C", "90.00", "Pix recebido")
    sincronizar()
    assert "pagamento do boleto" in msg(api.delete(f"/api/vendas/{pago['id']}"))
    x = movimento(api, "Pix recebido")
    api.post(f"/api/banco/movimentos/{x['id']}/ligar", json={"venda_id": extrato["id"]})
    assert "Desvincule" in msg(api.delete(f"/api/vendas/{extrato['id']}"))
    api.post(f"/api/vendas/{extrato['id']}/recebimento", json={})
    assert api.delete(f"/api/vendas/{extrato['id']}").status_code == 200
    assert movimento(api, "Pix recebido")["id"] == x["id"]          # o dinheiro volta a esperar identificação
    assert api.get(f"/api/banco/movimentos/{x['id']}/opcoes").json() == []


def resumo(api):
    return api.get(f"/api/financeiro/resumo?mes={MES}").json()


def dados(v, **k):
    return {c: v[c] for c in ("cliente_id", "servico_id", "descricao", "valor", "data", "vencimento", "prestado_em")} | k


def test_recebimento_passa_para_a_venda_corrigida(ligado):
    api, inter, vender = ligado
    v = vender(prestado_em=str(HOJE))
    n = api.post("/api/notas", json={"cliente_id": v["cliente_id"], "servico_id": v["servico_id"], "valor": v["valor"],
                                     "descricao": v["descricao"], "venda_id": v["id"], "ciente_pendencias": True}).json()
    pagar(api, inter, v)
    assert api.put("/api/nota-automatica", json={"ligada": True, "quando": "recebimento"}).status_code == 200
    assert "ainda tem nota" in msg(api.post(f"/api/vendas/{v['id']}/corrigir", json=dados(v, valor="180.00")))
    api.post(f"/api/notas/{n['id']}/cancelar", json={"codigo": "1", "motivo": "Erro na emissão da nota"})
    r = api.post(f"/api/vendas/{v['id']}/corrigir", json=dados(v, valor="180.00", nota_quando="recebimento"))
    assert r.status_code == 200, r.text
    nova, antiga = r.json(), venda(api, v)
    assert (nova["valor"], nova["valor_recebido"], nova["confirmada_por"]) == ("180.00", "150.00", "boleto")
    assert (antiga["pagamento"], antiga["recebimento_em"], antiga["confirmada_por"]) == ("cancelada", nova["id"], None)
    assert resumo(api)["recebido"] == "150.00"                      # o dinheiro não some nem conta em dobro
    x, = api.get(f"/api/banco/movimentos?mes={MES}").json()
    assert x["ligado"] and x["pelo_boleto"]
    assert rodar() == 0 and nova["nota_quando"] == "manual"         # a nota nova depende da pessoa
    assert len(api.get("/api/notas").json()) == 1
    n2 = api.post("/api/notas", json={"cliente_id": nova["cliente_id"], "servico_id": nova["servico_id"], "valor": "180.00",
                                      "descricao": nova["descricao"], "venda_id": nova["id"], "ciente_pendencias": True})
    assert n2.json()["situacao"] == "autorizada"
    assert "cancelada" in msg(api.post(f"/api/vendas/{v['id']}/corrigir", json=dados(v)))


def test_recebimento_passa_antes_de_o_extrato_chegar_e_para_venda_ja_lancada(ligado):
    api, inter, vender = ligado
    v, certa, paga, com_boleto = vender(), vender(valor="90.00"), vender(), vender()
    passar = lambda destino: api.post(f"/api/vendas/{v['id']}/passar-recebimento", json={"venda_id": destino["id"]})  # noqa: E731
    assert "não confirmou" in msg(passar(certa))
    boleto(api, v)
    inter.pagar(list(inter.cobrancas)[-1])
    guardadas, inter.transacoes[:] = list(inter.transacoes), []     # o extrato ainda não mostra o boleto pago
    sincronizar()
    api.post(f"/api/vendas/{paga['id']}/recebimento", json={"data": str(HOJE)})
    boleto(api, com_boleto)
    assert "a receber" in msg(passar(paga)) and "a receber" in msg(passar(v))
    assert "boleto em aberto" in msg(passar(com_boleto))
    assert venda(api, v)["confirmada_por"] == "boleto"
    assert passar(certa).json()["valor_recebido"] == "150.00"
    inter.transacoes[:] = guardadas
    sincronizar()
    x, = api.get(f"/api/banco/movimentos?mes={MES}").json()
    assert x["ligado"] and resumo(api)["recebido"] == "300.00"
    assert api.delete(f"/api/vendas/{v['id']}").status_code == 200


def test_corrigir_venda_ligada_ao_extrato(ligado):
    api, inter, vender = ligado
    v = vender()
    inter.movimentar("C", "150.00", "Pix recebido")
    sincronizar()
    x = movimento(api, "Pix recebido")
    api.post(f"/api/banco/movimentos/{x['id']}/ligar", json={"venda_id": v["id"]})
    r = api.post(f"/api/vendas/{v['id']}/corrigir", json=dados(v, cliente_id=99999))
    assert r.status_code == 404 and venda(api, v)["confirmada_por"] == "extrato"     # erro nos dados não muda nada
    nova = api.post(f"/api/vendas/{v['id']}/corrigir", json=dados(v, valor="160.00")).json()
    assert nova["confirmada_por"] == "extrato"
    api.post(f"/api/vendas/{nova['id']}/recebimento", json={})
    assert venda(api, nova)["pagamento"] == "a_receber" and movimento(api, "Pix recebido")["id"] == x["id"]


def test_nota_automatica_na_fila_segura_a_correcao(ligado):
    api, inter, vender = ligado
    v = vender()
    pagar(api, inter, v)
    api.put("/api/nota-automatica", json={"ligada": True, "quando": "recebimento"})
    api.post(f"/api/vendas/{v['id']}/prestado", json={"data": str(HOJE)})
    assert venda(api, v)["nota_auto"] == "pendente"
    assert "cerca de um minuto" in msg(api.post(f"/api/vendas/{v['id']}/corrigir", json=dados(v)))
    api.post(f"/api/vendas/{v['id']}/prestado", json={})
    assert api.post(f"/api/vendas/{v['id']}/corrigir", json=dados(v)).status_code == 200


def test_cancelar_boleto_que_acabou_de_ser_pago(ligado):
    api, inter, vender = ligado
    v = vender()
    b = boleto(api, v).json()
    inter.pagar(*inter.cobrancas)
    assert api.post(f"/api/boletos/{b['id']}/cancelar").json()["situacao"] == "RECEBIDO"
    assert api.get(f"/api/vendas/{v['id']}").json()["pagamento"] == "recebida"


def test_resposta_perdida_nao_gera_segundo_boleto(ligado):
    api, inter, vender = ligado
    v = vender()
    inter.falhar = [requests.ReadTimeout()]
    assert boleto(api, v).json()["situacao"] == "CONFIRMANDO"
    assert "já tem um boleto" in msg(boleto(api, v)) and len(inter.cobrancas) == 1
    sincronizar()
    b, = api.get(f"/api/vendas/{v['id']}/boletos").json()
    assert b["situacao"] == "A_RECEBER" and b["linha_digitavel"]


def test_boleto_recusado_mostra_o_motivo_e_libera_a_venda(ligado):
    api, inter, vender = ligado
    v = vender()
    inter.falhar = [Resp(400, {"title": "Erro", "violacoes": [{"propriedade": "pagador.cep", "razao": "CEP inválido"}]})]
    assert "CEP inválido" in msg(boleto(api, v))
    v2 = api.get(f"/api/vendas/{v['id']}").json()
    assert v2["vencimento"] == v["vencimento"]
    assert boleto(api, v).json()["situacao"] == "A_RECEBER"
    assert "valor do boleto" in msg(boleto(api, vender(), valor="151.00"))
    assert "passado" in msg(boleto(api, vender(), vencimento=str(HOJE - dt.timedelta(days=1))))


def test_marcado_como_recebido_a_mao_pede_confirmacao(ligado):
    api, inter, vender = ligado
    v = vender()
    boleto(api, v)
    inter.pagar(*inter.cobrancas, situacao="MARCADO_RECEBIDO")
    sincronizar()
    assert api.get(f"/api/vendas/{v['id']}").json()["recebido_em"] is None
    assert any("à mão no Inter" in a for a in api.get("/api/painel").json()["alertas"])


# ------------------------------------------------------------------ extrato
def movimento(api, titulo):
    return next(x for x in api.get(f"/api/banco/movimentos?mes={MES}&pendentes=true").json() if x["titulo"] == titulo)


def test_extrato_confirma_venda_e_desfaz(ligado):
    api, inter, vender = ligado
    outra, v = vender(valor="90.00"), vender()
    inter.movimentar("C", "150.00", "Pix recebido", detalhes={"nomePagador": "Fulano", "cpfCnpjPagador": "1"})
    sincronizar()
    assert api.get("/api/banco").json()["a_identificar"] == 1
    assert api.get(f"/api/financeiro/resumo?mes={MES}").json()["recebido"] == "0.00"   # extrato sozinho não soma
    x = movimento(api, "Pix recebido")
    ops = api.get(f"/api/banco/movimentos/{x['id']}/opcoes").json()
    assert [(o["id"], o["provavel"]) for o in ops] == [(v["id"], True), (outra["id"], False)]
    assert api.post(f"/api/banco/movimentos/{x['id']}/ligar", json={"venda_id": v["id"]}).json()["ligado"]
    y, = api.get(f"/api/banco/movimentos?mes={MES}").json()
    assert (y["venda_id"], y["nota"]["situacao"]) == (v["id"], "aguarda_servico")
    assert api.get(f"/api/vendas/{v['id']}").json()["valor_recebido"] == "150.00"
    assert api.post(f"/api/banco/movimentos/{x['id']}/ignorar").status_code == 400
    api.post(f"/api/banco/movimentos/{x['id']}/desfazer")
    assert api.get(f"/api/vendas/{v['id']}").json()["recebido_em"] is None
    api.post(f"/api/banco/movimentos/{x['id']}/ligar", json={"venda_id": v["id"]})
    api.post(f"/api/vendas/{v['id']}/recebimento", json={})        # desfeito pela venda: o extrato acompanha
    assert movimento(api, "Pix recebido")["ligado"] is None


def test_extrato_confirma_cria_e_ignora_despesas(ligado):
    api, inter, _ = ligado
    luz = api.post("/api/lancamentos", json={"tipo": "despesa", "descricao": "Luz", "categoria": "Água, luz e telefone",
                                             "valor": "100.00", "vencimento": str(HOJE)}).json()
    for t, v in (("Conta de luz", "102.50"), ("Tarifa", "8.00"), ("Transferência", "500.00")):
        inter.movimentar("D", v, t)
    sincronizar()
    a, b, c = (movimento(api, t)["id"] for t in ("Conta de luz", "Tarifa", "Transferência"))
    assert api.post(f"/api/banco/movimentos/{a}/ligar", json={"lancamento_id": luz["id"]}).status_code == 200
    assert api.post(f"/api/banco/movimentos/{b}/lancar", json={"descricao": "Tarifa do banco", "categoria": "Tarifas bancárias"}).status_code == 200
    assert api.post(f"/api/banco/movimentos/{c}/ignorar").json()["ignorado"]
    assert api.get(f"/api/financeiro/resumo?mes={MES}").json()["pago"] == "110.50"
    assert api.get("/api/banco").json()["a_identificar"] == 0
    for i in (a, b, c):
        api.post(f"/api/banco/movimentos/{i}/desfazer")
    x, = api.get(f"/api/lancamentos?mes={MES}").json()
    assert (x["descricao"], x["valor"], x["pago_em"]) == ("Luz", "100.00", None)
    assert api.get("/api/banco").json()["a_identificar"] == 3


def test_banco_fora_do_ar_nao_perde_nada(ligado, monkeypatch):
    api, inter, vender = ligado
    boleto(api, vender())
    monkeypatch.setattr(inter, "request", lambda *a, **k: Resp(503, {}))
    sincronizar()
    assert "indisponível" in api.get("/api/banco").json()["erro"]
    assert api.get("/api/vendas").json()[0]["pagamento"] == "a_receber"


def test_contador_ve_o_extrato_mas_nao_mexe(ligado):
    api, inter, vender = ligado
    inter.movimentar("D", "8.00", "Tarifa")
    sincronizar()
    x = movimento(api, "Tarifa")
    v = vender()
    with abrir_sessao() as db:
        db.scalar(B.select(m.Vinculo)).perfil = "contador"
        db.commit()
    assert api.get("/api/banco").json()["a_identificar"] == 1
    for caminho in (f"/api/banco/movimentos/{x['id']}/ignorar", f"/api/vendas/{v['id']}/boletos"):
        r = api.post(caminho, json={"vencimento": str(HOJE)})
        assert r.status_code == 403
    assert conectar(api).status_code == 403 and api.delete("/api/banco").status_code == 403



# ------------------------------------------------------------------ nota automática
def rodar():
    from app.nota_automatica import rodada
    with abrir_sessao() as db:
        return rodada(db)


def pagar(api, inter, v, valor=None):
    boleto(api, v)
    inter.pagar(list(inter.cobrancas)[-1], valor)
    sincronizar()


def venda(api, v):
    return api.get(f"/api/vendas/{v['id']}").json()


def test_nota_automatica_so_com_boleto_pago_e_servico_prestado(ligado):
    api, inter, vender = ligado
    antiga = vender(prestado_em=str(HOJE))
    pagar(api, inter, antiga)
    assert rodar() == 0 and venda(api, antiga)["nota"] is None            # nasce desligada
    assert api.put("/api/nota-automatica", json={"ligada": True}).json()["ligada"]
    assert rodar() == 0                                                    # e não é retroativa

    so_prestada, so_paga = vender(prestado_em=str(HOJE)), vender()
    pagar(api, inter, so_paga)
    assert rodar() == 0
    ontem = str(HOJE - dt.timedelta(days=1))
    api.post(f"/api/vendas/{so_paga['id']}/prestado", json={"data": ontem})
    assert venda(api, so_paga)["nota_auto"] == "pendente"
    assert rodar() == 1
    n = venda(api, so_paga)["nota"]
    assert n["situacao"] == "autorizada"
    assert api.get(f"/api/notas/{n['id']}").json()["competencia"] == ontem
    pagar(api, inter, so_prestada)
    assert rodar() == 1 and rodar() == 0
    assert len(api.get("/api/notas").json()) == 2


def test_nota_automatica_para_quando_precisa_de_decisao(ligado):
    api, inter, vender = ligado
    api.put("/api/nota-automatica", json={"ligada": True})
    v = vender(prestado_em=str(HOJE))
    pagar(api, inter, v, "153.00")
    rodar()
    assert "valor pago é diferente" in venda(api, v)["nota_auto_erro"] and venda(api, v)["nota"] is None
    assert any("dependem de você" in a for a in api.get("/api/painel").json()["alertas"])
    with abrir_sessao() as db:
        db.scalar(B.select(m.Servico)).ibscbs_cst = None
        db.commit()
    v = vender(prestado_em=str(HOJE))
    pagar(api, inter, v)
    rodar()
    assert "IBS/CBS" in venda(api, v)["nota_auto_erro"] and api.get("/api/notas").json() == []


def test_nota_automatica_respeita_ambiente_desligar_e_desfazer(ligado):
    api, inter, vender = ligado
    api.put("/api/nota-automatica", json={"ligada": True})
    v = vender()
    pagar(api, inter, v)
    api.post(f"/api/vendas/{v['id']}/prestado", json={"data": str(HOJE)})
    api.post(f"/api/vendas/{v['id']}/prestado", json={})
    assert rodar() == 0
    api.post(f"/api/vendas/{v['id']}/prestado", json={"data": str(HOJE)})
    with abrir_sessao() as db:
        db.scalar(B.select(m.Empresa)).ambiente = "producao"
        db.commit()
    assert not api.get("/api/nota-automatica").json()["ligada"]           # ligada nos testes não vale na produção
    assert rodar() == 0
    assert api.put("/api/nota-automatica", json={"ligada": True}).status_code == 400


def test_nota_no_dia_da_venda_sem_esperar_o_pagamento(ligado):
    api, inter, vender = ligado
    assert api.put("/api/nota-automatica", json={"ligada": True, "quando": "venda"}).json()["quando"] == "venda"
    sem_servico, a_mao = vender(), vender(prestado_em=str(HOJE), nota_quando="manual")
    antiga = vender(prestado_em=str(HOJE.replace(day=1) - dt.timedelta(days=1)))
    pronta = vender(prestado_em=str(HOJE))
    no_pagamento = vender(prestado_em=str(HOJE), nota_quando="recebimento")
    rodar()
    assert venda(api, pronta)["nota"]["situacao"] == "autorizada" and venda(api, pronta)["recebido_em"] is None
    assert not any(venda(api, v)["nota"] for v in (sem_servico, a_mao, antiga, no_pagamento))
    assert "outro mês" in venda(api, antiga)["nota_auto_erro"]
    pagar(api, inter, no_pagamento)
    rodar()
    assert venda(api, no_pagamento)["nota"]
    pagar(api, inter, pronta)                    # o pagamento depois da nota não gera outra
    rodar()
    assert len(api.get("/api/notas").json()) == 2


def test_nota_no_recebimento_identificado_no_extrato_mas_nao_na_baixa_a_mao(ligado):
    api, inter, vender = ligado
    api.put("/api/nota-automatica", json={"ligada": True})
    por_pix, a_mao = vender(prestado_em=str(HOJE)), vender(prestado_em=str(HOJE))
    api.post(f"/api/vendas/{a_mao['id']}/recebimento", json={"data": str(HOJE)})
    inter.movimentar("C", "150.00", "Pix recebido")
    sincronizar()
    api.post(f"/api/banco/movimentos/{movimento(api, 'Pix recebido')['id']}/ligar", json={"venda_id": por_pix["id"]})
    rodar()
    assert venda(api, por_pix)["nota"] and venda(api, a_mao)["nota"] is None


def test_regra_do_extrato_lanca_as_iguais_e_as_proximas(ligado):
    api, inter, _ = ligado
    api.post("/api/lancamentos", json={"tipo": "despesa", "descricao": "Recarga já digitada", "categoria": "X1",
                                       "valor": "70.00", "vencimento": str(HOJE)})
    for v in ("50.00", "60.00", "70.00"):
        inter.movimentar("D", v, "Pix enviado", detalhes={"nomeRecebedor": "SAFE2PAY INSTITUICAO"})
    inter.movimentar("C", "50.00", "Pix recebido", detalhes={"nomePagador": "Safe2Pay"})
    sincronizar()
    pendentes = lambda: api.get(f"/api/banco/movimentos?mes={MES}&pendentes=true").json()  # noqa: E731
    x = next(p for p in pendentes() if p["valor"] == "50.00" and not p["entrada"])
    corpo = {"descricao": "Recarga Safe2Pay", "categoria": "Recarga de certificados digitais", "sempre": "safe2pay"}
    assert api.post(f"/api/banco/movimentos/{x['id']}/lancar", json={**corpo, "sempre": "outro"}).status_code == 400
    assert api.post(f"/api/banco/movimentos/{x['id']}/lancar", json=corpo).status_code == 200
    assert {(p["valor"], p["entrada"]) for p in pendentes()} == {("70.00", False), ("50.00", True)}
    inter.movimentar("D", "80.00", "Pix enviado", detalhes={"nomeRecebedor": "Safe2Pay"})
    sincronizar()
    r = api.get(f"/api/financeiro/resumo?mes={MES}").json()
    assert r["categorias"] == [{"categoria": "Recarga de certificados digitais", "total": "190.00"}]
    regra, = api.get("/api/banco/regras").json()
    assert api.delete(f"/api/banco/regras/{regra['id']}").status_code == 200 and api.get("/api/banco/regras").json() == []


def test_pdf_e_pedido_ao_banco_assim_que_o_boleto_e_registrado(ligado):
    api, inter, vender = ligado
    boleto(api, vender())
    sincronizar()
    assert len([p for _, p in inter.pedidos if p.endswith("/pdf")]) == 1


def editar(api, v, **k):
    v = venda(api, v)
    campos = ("cliente_id", "servico_id", "numero_pedido", "descricao", "valor", "data", "vencimento", "prestado_em", "observacao")
    return api.put(f"/api/vendas/{v['id']}", json={c: v[c] for c in campos} | k)


def test_recebimento_confirmado_no_extrato_trava_a_venda_ate_desvincular(ligado):
    api, inter, vender = ligado
    v = vender()
    inter.movimentar("C", "150.00", "Pix recebido")
    sincronizar()
    x = movimento(api, "Pix recebido")
    api.post(f"/api/banco/movimentos/{x['id']}/ligar", json={"venda_id": v["id"]})
    assert api.get("/api/vendas").json()[0]["confirmada_por"] == "extrato"
    assert "travados" in msg(editar(api, v, valor="99.00"))
    assert editar(api, v, vencimento="2030-01-01").status_code == 400
    assert api.post(f"/api/vendas/{v['id']}/recebimento", json={"data": str(HOJE), "valor": "1.00"}).status_code == 400
    assert editar(api, v, observacao="ok", prestado_em=str(HOJE)).status_code == 200
    api.post(f"/api/vendas/{v['id']}/recebimento", json={})
    assert editar(api, v, valor="99.00").json()["valor"] == "99.00"
    assert movimento(api, "Pix recebido")["ligado"] is None


def test_boleto_pago_trava_a_venda_de_vez(ligado):
    api, inter, vender = ligado
    v = vender()
    pagar(api, inter, v)
    assert venda(api, v)["confirmada_por"] == "boleto"
    assert "do boleto" in msg(editar(api, v, valor="99.00"))
    assert editar(api, v, prestado_em=str(HOJE)).status_code == 200


def test_lancamento_ligado_ao_extrato_trava_valor_e_data(ligado):
    api, inter, _ = ligado
    inter.movimentar("D", "8.00", "Tarifa")
    sincronizar()
    api.post(f"/api/banco/movimentos/{movimento(api, 'Tarifa')['id']}/lancar", json={"descricao": "Tarifa", "categoria": "Outras"})
    y, = api.get(f"/api/lancamentos?mes={MES}").json()
    assert y["no_extrato"]
    corpo = {c: y[c] for c in ("tipo", "descricao", "categoria", "valor", "vencimento", "pago_em")}
    assert api.put(f"/api/lancamentos/{y['id']}", json=corpo | {"valor": "9.00"}).status_code == 400
    assert api.put(f"/api/lancamentos/{y['id']}", json=corpo | {"categoria": "Tarifas bancárias"}).status_code == 200
