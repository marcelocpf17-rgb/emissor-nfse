"""Histórico de antes do Drux: planilha de controle + extrato OFX. Todos os nomes e números aqui são fictícios."""
import datetime as dt
import io
import json

import openpyxl
import pytest

from app import historico as H
from app import models as m
from app.db import Sessao

T = ["Cliente", "CNPJ/CPF", "Modelo", "Valor", "Recebimento", "Forma de Pagamento", "NFS", "Nº e Data NFS"]
D = dt.datetime
PADARIA, OFICINA, ESCOLA = "11.222.333/0001-81", "22.333.444/0001-81", "33.444.555/0001-81"


def planilha(*linhas):
    wb = openpyxl.Workbook()
    wb.active.append([])
    wb.active.append([None, *T])
    for x in linhas:
        wb.active.append([None, *x])
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def ofx(*trans):
    corpo = "".join(f"<STMTTRN>\n<TRNTYPE>X</TRNTYPE>\n<DTPOSTED>{d}</DTPOSTED>\n<TRNAMT>{v}</TRNAMT>\n<FITID>{d}{i}</FITID>\n"
                    f"<CHECKNUM>077</CHECKNUM>\n<MEMO>{t}: \"{n}\"</MEMO>\n<NAME>{n}</NAME>\n</STMTTRN>\n" for i, (d, v, t, n) in enumerate(trans))
    return f"OFXHEADER:100\n<OFX><BANKTRANLIST>\n{corpo}</BANKTRANLIST></OFX>".encode()


VENDAS = (
    ["PADARIA MODELO LTDA", PADARIA, "A1 - PJ", 180, D(2026, 2, 10), "BOLETO", "EMITIDA", "452 - 10/02/2026"],
    ["OFICINA CENTRAL LTDA", OFICINA, "A1 - PJ", 180, D(2026, 3, 24), "PIX", "EMITIDA", "475 - 23/03/2026"],
    ["MARIA OFICINA CENTRAL", "111.444.777-35", "A1 - PF", 170, D(2026, 3, 24), "PIX", "EMITIDA", "475 - 23/03/2026"],
    ["ESCOLA AZUL LTDA", ESCOLA, "A1 - PJ", 180, D(2026, 4, 5), "DINHEIRO", None, "SEM NOTA"],
    ["PRESENTE LTDA", ESCOLA, "A1 - PJ", 180, "CORTESIA", None, None, None],
    ["SEM DATA LTDA", ESCOLA, "A1 - PJ", 180, None, "BOLETO", None, None])
EXTRATO = (
    ("20260210", "183.96", "Boleto de cobranca recebido", "PADARIA MODELO LTDA"),
    ("20260324", "350.00", "Pix recebido", "Oficina Central"),
    ("20260301", "90.00", "Pix recebido", "Fulano de Tal"),
    ("20260302", "-200.00", "Pix enviado", "Safe2pay"),
    ("20260303", "-1000.00", "Aplicacao", "Cdb Banco"))


@pytest.fixture
def base(empresa_pronta):
    api, cli, srv = empresa_pronta

    def enviar(rota, vendas=VENDAS, extrato=EXTRATO, status=200, **k):
        r = api.post(f"/api/historico/{rota}", files={"planilha": ("p.xlsx", planilha(*vendas)), "extrato": ("e.ofx", ofx(*extrato))}, **k)
        assert r.status_code == status, r.text
        return r.json()

    def gravar(fora=(), saidas=None, status=200, **k):
        return enviar("gravar", status=status, data={"escolhas": json.dumps({
            "servicos": {"A1 - PJ": srv["id"], "A1 - PF": srv["id"]}, "fora": list(fora),
            "saidas": saidas or {"Safe2pay": "Recarga de certificados digitais", "Cdb Banco": "ignorar"}})}, **k)
    return api, cli, srv, enviar, gravar


def resumo(api, mes):
    return api.get(f"/api/financeiro/resumo?mes={mes}").json()


def test_cruza_a_planilha_com_o_extrato(base):
    _, _, _, enviar, _ = base
    d = enviar("ler")
    a, b, c, dinheiro, cortesia, sem_data = d["linhas"]
    assert a["como"] == "nome" and a["valor"] == "180.00" and a["valor_recebido"] == "183.96"
    assert b["como"] == c["como"] == "juntas" and (b["valor_recebido"], c["valor_recebido"]) == ("180.00", "170.00")
    assert dinheiro["situacao"] == "novo" and not dinheiro["avisos"] and dinheiro["nota"] is None
    assert cortesia["situacao"] == "cortesia" and sem_data["situacao"] == "sem_data"
    assert [x["pessoa"] for x in d["entradas_livres"]] == ["Fulano de Tal"]
    assert {x["nome"]: x["sugestao"] for x in d["saidas"]} == {"Safe2pay": "Recarga de certificados digitais", "Cdb Banco": "ignorar"}


def test_grava_sem_emitir_nota_e_nao_repete(base, sefin):
    api, _, _, enviar, gravar = base
    r = gravar()
    assert (r["vendas"], r["extrato"], r["a_identificar"]) == (4, 5, 1)
    assert resumo(api, "2026-02")["recebido"] == "183.96" and resumo(api, "2026-03")["recebido"] == "350.00"
    assert resumo(api, "2026-03")["pago"] == "200.00"          # a aplicação não é despesa
    assert not sefin.envios and api.get("/api/vendas?situacao=nota_devida").json() == []
    v = {x["cliente"]: x for x in api.get("/api/vendas").json()}
    assert v["PADARIA MODELO LTDA"]["nota_externa"] == {"numero": "452", "em": "2026-02-10"} and v["PADARIA MODELO LTDA"]["nota_quando"] == "manual"
    assert v["ESCOLA AZUL LTDA"]["prestado_em"] is None and v["ESCOLA AZUL LTDA"]["nota_externa"] is None
    # sem nota: só fica devendo depois que a pessoa informa a data do serviço
    api.post(f"/api/vendas/{v['ESCOLA AZUL LTDA']['id']}/prestado", json={"data": "2026-04-05"}).raise_for_status()
    assert [x["cliente"] for x in api.get("/api/vendas?situacao=nota_devida").json()] == ["ESCOLA AZUL LTDA"]
    d = enviar("ler")
    assert [x["situacao"] for x in d["linhas"]][:4] == ["existente"] * 4 and d["extrato"]["novos"] == 0
    gravar(status=400)


def test_venda_com_nota_de_fora_nao_emite_outra(base, sefin):
    api, _, srv, _, gravar = base
    gravar()
    v = next(x for x in api.get("/api/vendas").json() if x["nota_externa"])
    r = api.post("/api/notas", json={"cliente_id": v["cliente_id"], "servico_id": srv["id"], "valor": v["valor"], "descricao": v["descricao"], "venda_id": v["id"]})
    assert r.status_code == 400 and "emitida fora do Drux" in r.text
    assert not sefin.envios


def test_desfazer_volta_ao_que_era(base):
    api, cli, _, _, gravar = base
    lote = gravar()["lote"]
    assert api.get("/api/historico").json()[0]["vendas"] == 4
    api.delete(f"/api/historico/{lote}").raise_for_status()
    assert api.get("/api/vendas").json() == [] and [c["id"] for c in api.get("/api/clientes").json()] == [cli["id"]]
    with Sessao() as db:
        assert not db.query(m.Movimento).count() and not db.query(m.Lancamento).count()
    gravar()


def test_nao_desfaz_depois_de_nota_no_drux(base):
    api, _, _, _, gravar = base
    lote = gravar()["lote"]
    with Sessao() as db:
        v = db.query(m.Venda).filter(m.Venda.nota_externa.is_(None)).one()
        db.add(m.Nota(empresa_id=v.empresa_id, cliente_id=v.cliente_id, servico_id=v.servico_id, venda_id=v.id, ambiente="producao", leiaute="x",
                      serie="1", numero_dps=1, id_dps="x", descricao="x", valor=v.valor, competencia=v.data, snapshot={}))
        db.commit()
    r = api.delete(f"/api/historico/{lote}")
    assert r.status_code == 400 and "não pode mais" in r.text


def test_venda_que_ja_estava_no_drux_nao_duplica(base):
    api, _, srv, enviar, _ = base
    c = api.post("/api/clientes", json={"nome": "PADARIA MODELO", "documento": PADARIA}).json()
    v = api.post("/api/vendas", json={"cliente_id": c["id"], "servico_id": srv["id"], "descricao": "ECNPJ A1", "valor": "180.00",
                                      "data": "2026-02-08", "vencimento": "2026-02-08"}).json()
    a = enviar("ler")["linhas"][0]
    assert a["situacao"] == "existente" and a["venda_id"] == v["id"]


def test_linha_repetida_sem_nota_fica_de_fora(base):
    _, _, _, enviar, _ = base
    copia = [*VENDAS[0][:6], None, None]
    assert enviar("ler", vendas=(copia, VENDAS[0]))["linhas"][0]["situacao"] == "repetida"


def test_extrato_da_conexao_nao_conta_em_dobro(base):
    """O mesmo movimento, trazido por arquivo e depois pela API do Inter com outro identificador."""
    from app import banco as B
    _, _, _, _, gravar = base
    gravar()

    class Api:
        def extrato(self, a, b):
            base = {"tipoOperacao": "C", "titulo": "Pix recebido"}
            return [{**base, "idTransacao": "a", "dataTransacao": "2026-03-24", "valor": "350.00"},
                    {**base, "idTransacao": "b", "dataTransacao": "2026-03-25", "valor": "350.00"}]

        def saldo(self):
            return {"disponivel": 1}
    with Sessao() as db:
        con = m.ConexaoInter(empresa_id=1, extrato_desde=dt.date(2026, 3, 20))
        antes = db.query(m.Movimento).count()
        B._ler_extrato(db, Api(), con)
        assert db.query(m.Movimento).count() == antes + 1


NOTA = """<NFSe xmlns="http://www.sped.fazenda.gov.br/nfse"><infNFSe><nNFSe>{n}</nNFSe><ambGer>1</ambGer><DPS><infDPS>
<dhEmi>2026-02-10T10:00:00-03:00</dhEmi><dCompet>2026-02-10</dCompet><prest><CNPJ>{p}</CNPJ></prest><toma><CNPJ>{t}</CNPJ><xNome>PADARIA MODELO COMPLETA LTDA</xNome>
<end><endNac><cMun>5300108</cMun><CEP>70000000</CEP></endNac><xLgr>Rua A</xLgr><nro>1</nro><xBairro>Centro</xBairro></end></toma>
<valores><vServPrest><vServ>180.00</vServ></vServPrest></valores></infDPS></DPS></infNFSe></NFSe>"""


def test_confere_as_notas_no_portal(base, sefin):
    api, _, _, enviar, gravar = base
    doc = PADARIA.translate(str.maketrans("", "", "./-"))
    sefin.xmls = [("C1", NOTA.format(n=452, p="36565605000177", t=doc).encode()), ("C2", NOTA.format(n=9, p=doc, t="36565605000177").encode())]
    r = api.post("/api/historico/notas").json()
    assert r["notas"] == 1 and r["da_prefeitura"] == 1       # a nota que a empresa tomou não entra
    while not r["terminou"]:
        r = api.post(f"/api/historico/notas?nsu={r['nsu']}").json()
    d = enviar("ler")
    assert d["portal"] == {"notas": 1, "conferidas": 3, "achadas": 1}
    assert d["linhas"][0]["no_portal"] and "não apareceu" in d["linhas"][1]["avisos"][0]
    gravar()
    c = next(c for c in api.get("/api/clientes").json() if c["documento"] == doc)
    assert (c["nome"], c["cidade"], c["cep"]) == ("PADARIA MODELO COMPLETA LTDA", "Brasília", "70000000")


def test_nota_cancelada_no_portal_nao_vale(base, sefin):
    api, _, _, enviar, _ = base
    api.post("/api/historico/notas")
    with Sessao() as db:
        db.add(m.NotaPortal(empresa_id=1, chave="C1", numero="452", data=dt.date(2026, 2, 10), documento="11222333000181", valor=180, cliente={}, cancelada=True))
        db.commit()
    a = enviar("ler")["linhas"][0]
    assert a["nota"] is None and "cancelada" in a["avisos"][0]


def test_so_o_master(base, monkeypatch):
    api, _, _, enviar, _ = base
    assert api.get("/api/eu").json()["master"] is True
    monkeypatch.setattr(H.O, "master", lambda db, u: False)
    enviar("ler", status=403)
    assert api.get("/api/historico").status_code == 403


def test_arquivo_errado(base):
    api = base[0]
    r = api.post("/api/historico/ler", files={"planilha": ("p.xlsx", b"x"), "extrato": ("e.ofx", ofx(*EXTRATO))})
    assert r.status_code == 400
    r = api.post("/api/historico/ler", files={"planilha": ("p.xlsx", planilha(*VENDAS)), "extrato": ("e.ofx", b"Data;Valor")})
    assert r.status_code == 400 and "OFX" in r.text
