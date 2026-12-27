"""Importação do relatório de pedidos em Excel. Todos os nomes, documentos e números aqui são fictícios."""
import datetime as dt
import io

import openpyxl
import pytest

from app.pendencias import hoje

HOJE = hoje()
ONTEM = HOJE - dt.timedelta(days=1)
PRODUTO = "Videoconferência: e-CNPJ A1 (1 ano)"
# mesmos títulos do relatório real, com os espaços no fim e a coluna de telefone repetida
COLUNAS = ["AC ", "Nº Pedido ", "Cliente ", "Cliente - CPF/CNPJ ", "Cliente - Email ", "Cliente - Telefone Residêncial ",
           "Cliente - Telefone Residêncial ", "Cliente - Celular ", "Protocolo ", "Produto ", "Valor Unitário Compra ",
           "Valor Total Compra ", "Valor Total Venda ", "Status Protocolo", "Status Pagamento", "Data de Vencimento ",
           "Data Pedido ", "Data AVP "]


def br(d):
    return f"{d:%d/%m/%Y}"


def linha(pedido, **k):
    x = {"AC": "AC EXEMPLO", "Nº Pedido": pedido, "Cliente": "PADARIA MODELO LTDA", "Cliente - CPF/CNPJ": "11.222.333/0001-81",
         "Cliente - Email": "Contato@Exemplo.com", "Cliente - Telefone Residêncial": "(61) 9 0000-0000", "Protocolo": 9000000001,
         "Produto": PRODUTO, "Valor Unitário Compra": 75.76, "Valor Total Compra": 75.76, "Valor Total Venda": 0.0,
         "Status Protocolo": "Arquivado", "Status Pagamento": "Pendente", "Data de Vencimento": br(HOJE), "Data Pedido": br(ONTEM),
         "Data AVP": f"{br(ONTEM)} 10:20:30"} | k
    usados = set()
    r = []
    for c in COLUNAS:
        n = c.strip()
        r.append(None if n in usados else x.get(n))
        usados.add(n)
    return r


def planilha(*linhas, colunas=COLUNAS):
    wb = openpyxl.Workbook()
    for x in (colunas, *linhas):
        wb.active.append(x)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


@pytest.fixture
def base(empresa_pronta):
    api, cli, srv = empresa_pronta

    def ler(*linhas, status=200):
        r = api.post("/api/vendas/pedidos/ler", files={"arquivo": ("pedidos.xlsx", planilha(*linhas))})
        assert r.status_code == status, r.text
        return r.json()

    def importar(lido, status=200, nota_quando=None, **k):
        novos = [{**{c: p[c] for c in ("pedido", "protocolo", "produto", "custo", "data", "vencimento", "prestado_em")},
                  "cliente": {"nome": p["cliente"], "documento": p["documento"], "email": p["email"], "fone": p["fone"]},
                  "servico_id": srv["id"], "valor": "180.00", **k} for p in lido["pedidos"] if p["situacao"] == "novo"]
        concluir = [{"venda_id": p["venda_id"], "prestado_em": p["prestado_em"]} for p in lido["pedidos"]
                    if p["situacao"] == "concluir"]
        r = api.post("/api/vendas/pedidos/importar", json={"novos": novos, "concluir": concluir, "nota_quando": nota_quando})
        assert r.status_code == status, r.text
        return r.json()
    return api, cli, srv, ler, importar


def msg(r):
    return " ".join(r["detail"]["mensagens"])


def test_le_as_colunas_do_relatorio(base):
    _, _, srv, ler, _ = base
    p = ler(linha(5001))["pedidos"][0]
    assert p["situacao"] == "novo" and p["pedido"] == "5001" and p["protocolo"] == "9000000001"
    assert p["documento"] == "11222333000181" and p["email"] == "contato@exemplo.com" and p["fone"] == "61900000000"
    assert p["custo"] == "75.76" and p["valor"] is None            # o relatório não traz o preço de venda
    assert p["data"] == p["prestado_em"] == str(ONTEM) and p["vencimento"] == str(HOJE)


def test_ler_nao_grava_nada(base):
    api, _, _, ler, _ = base
    ler(linha(5001))
    assert api.get("/api/vendas").json() == [] and len(api.get("/api/clientes").json()) == 1


def test_recarga_e_cancelado_ficam_de_fora(base):
    _, _, _, ler, _ = base
    r = ler(linha(1, Produto="Recarga", **{"Valor Total Compra": 0, "Valor Total Venda": 200.0}),
            linha(2, Produto="Recarga", **{"Valor Total Compra": 0, "Valor Total Venda": 200.0}),
            linha(3, **{"Status Protocolo": "Cancelado", "Status Pagamento": "Cancelado", "Data AVP": None}))
    assert r["recargas"] == {"quantidade": 2, "total": "400.00"}
    assert [p["situacao"] for p in r["pedidos"]] == ["cancelado"] and r["produtos"] == []


def test_so_o_concluido_vem_com_a_data_do_servico(base):
    _, _, _, ler, _ = base
    amanha = br(HOJE + dt.timedelta(days=1))
    r = ler(linha(1, **{"Status Protocolo": "Validado"}), linha(2, **{"Data AVP": None}), linha(3, **{"Data AVP": amanha}))
    assert [p["prestado_em"] for p in r["pedidos"]] == [None, None, None]


def test_importa_venda_e_cliente_sem_dar_baixa(base):
    api, _, srv, ler, importar = base
    # dois pedidos do mesmo cliente novo: um cadastro só
    r = importar(ler(linha(5001), linha(5002, **{"Status Protocolo": "Validado"})))
    assert r["criadas"] == 2 and r["sem_endereco"] == ["PADARIA MODELO LTDA"]
    assert [c["email"] for c in api.get("/api/clientes").json() if c["documento"] == "11222333000181"] == ["contato@exemplo.com"]
    a, b = sorted(api.get("/api/vendas").json(), key=lambda v: v["numero_pedido"])
    assert a["valor"] == "180.00" and a["descricao"] == srv["descricao"] and "9000000001" in a["observacao"]
    assert a["recebido_em"] is None and a["nota_devida"] and not b["nota_devida"]
    assert api.get("/api/notas").json() == []


def test_custo_do_pedido_vai_para_a_venda_sem_virar_despesa(base):
    api, _, srv, ler, importar = base
    api.put(f"/api/servicos/{srv['id']}", json={**srv, "custo": "50.00"})
    api.put("/api/margem", json={"tipo": "reais", "margem": "30.00", "imposto": "0"})
    lido = ler(linha(1), linha(2, **{"Valor Total Compra": 0}))
    assert [p["minimo"] for p in lido["pedidos"]] == ["105.76", None] and lido["margem_definida"]
    importar(lido)
    assert {v["numero_pedido"]: v["custo"] for v in api.get("/api/vendas").json()} == {"1": "75.76", "2": "50.00"}
    assert api.get(f"/api/lancamentos?mes={HOJE:%Y-%m}").json() == []


def test_importar_de_novo_nao_duplica(base):
    api, _, _, ler, importar = base
    lido = ler(linha(5001))
    importar(lido)
    assert importar(lido)["pulados"] == 1                           # clique repetido, com a conferência antiga
    assert [p["situacao"] for p in ler(linha(5001), linha(5002))["pedidos"]] == ["existente", "novo"]
    assert len(api.get("/api/vendas").json()) == 1


def test_pedido_que_foi_concluido_depois(base):
    api, _, _, ler, importar = base
    importar(ler(linha(5001, **{"Status Protocolo": "Validado"})))
    lido = ler(linha(5001))
    assert lido["pedidos"][0]["situacao"] == "concluir"
    assert importar(lido)["concluidas"] == 1
    assert api.get("/api/vendas").json()[0]["prestado_em"] == str(ONTEM)
    assert ler(linha(5001))["pedidos"][0]["situacao"] == "existente"


def test_avisa_pedido_cancelado_que_ja_virou_venda(base):
    _, _, _, ler, importar = base
    importar(ler(linha(5001)))
    p = ler(linha(5001, **{"Status Protocolo": "Cancelado"}))["pedidos"][0]
    assert p["situacao"] == "existente" and "cancelado no relatório" in p["aviso"]


def test_venda_excluida_pode_ser_importada_de_novo(base):
    api, _, _, ler, importar = base
    importar(ler(linha(5001)))
    api.delete(f"/api/vendas/{api.get('/api/vendas').json()[0]['id']}")
    assert ler(linha(5001))["pedidos"][0]["situacao"] == "novo"


def test_avisa_nota_ou_venda_que_pode_ser_a_mesma(base):
    api, cli, srv, ler, _ = base
    doc = {"Cliente - CPF/CNPJ": cli["documento"]}
    assert ler(linha(1, **doc))["pedidos"][0]["aviso"] is None
    n = api.post("/api/notas", json={"cliente_id": cli["id"], "servico_id": srv["id"], "valor": "150.00", "descricao": "ECNPJ A1",
                                     "ciente_pendencias": True}).json()
    assert n["situacao"] == "autorizada"
    p = ler(linha(1, **doc))["pedidos"][0]
    assert p["cliente_id"] == cli["id"] and "a nota nº" in p["aviso"]
    api.post("/api/vendas/da-nota", json={"nota_id": n["id"]})
    assert "uma venda sem número de pedido" in ler(linha(1, **doc))["pedidos"][0]["aviso"]
    antigo = br(HOJE - dt.timedelta(days=90))
    assert ler(linha(1, **doc, **{"Data Pedido": antigo}))["pedidos"][0]["aviso"] is None


def test_avisa_pedido_da_propria_empresa(base):
    _, _, _, ler, _ = base
    p = ler(linha(1, **{"Cliente - CPF/CNPJ": "36.565.605/0001-77"}))["pedidos"][0]
    assert p["situacao"] == "novo" and "própria empresa" in p["aviso"]


def test_lembra_o_servico_e_o_preco_do_produto(base):
    api, _, srv, ler, importar = base
    outro = api.post("/api/servicos", json={"nome": "Outro", "descricao": "Outro serviço", "cod_trib_nac": "010302"}).json()
    lido = ler(linha(1))
    assert lido["produtos"] == [{"produto": PRODUTO, "quantidade": 1, "servico_id": None, "valor": None}]
    importar(lido, servico_id=outro["id"], valor="199.90")
    assert ler(linha(2))["produtos"][0] == {"produto": PRODUTO, "quantidade": 1, "servico_id": outro["id"], "valor": "199.90"}


def test_um_erro_nao_deixa_importacao_pela_metade(base):
    api, _, srv, ler, importar = base
    lido = ler(linha(1), linha(2))
    lido["pedidos"][1]["prestado_em"] = str(HOJE + dt.timedelta(days=2))
    r = importar(lido, status=400)
    assert "Nada foi importado. Pedido 2" in msg(r)
    assert api.get("/api/vendas").json() == [] and len(api.get("/api/clientes").json()) == 1


def test_servico_de_outra_empresa_e_recusado(base):
    api, _, _, ler, importar = base
    importar(ler(linha(1)), status=404, servico_id=99999)
    assert api.get("/api/vendas").json() == []


def test_escolha_da_nota_vale_para_as_importadas(base):
    from app import db as dbmod
    from app import nota_automatica
    api, _, _, ler, importar = base
    assert api.put("/api/nota-automatica", json={"ligada": True, "quando": "venda"}).status_code == 200
    importar(ler(linha(1)), nota_quando="manual")
    importar(ler(linha(2)))
    por_pedido = {v["numero_pedido"]: v["nota_auto"] for v in api.get("/api/vendas").json()}
    assert por_pedido == {"1": None, "2": "pendente"}
    with dbmod.Sessao() as db:
        nota_automatica.rodada(db)
    v = next(v for v in api.get("/api/vendas").json() if v["numero_pedido"] == "2")
    assert v["nota_auto"] == "erro" and "endereço do cliente" in v["nota_auto_erro"]     # cliente sem endereço não vira nota


def test_linhas_com_problema_e_arquivo_errado(base):
    api, _, _, ler, _ = base
    r = ler(linha(1, **{"Cliente - CPF/CNPJ": "123"}), linha(None), linha(3, **{"Data Pedido": "31/02/2026"}))
    assert [p["situacao"] for p in r["pedidos"]] == ["problema"] * 3
    # documento guardado como número perde os zeros da esquerda
    assert ler(linha(1, **{"Cliente - CPF/CNPJ": 191}))["pedidos"][0]["documento"] == "00000000191"
    for arquivo, texto in ((b"nada", "Não consegui abrir"), (planilha([1], colunas=["Outra"]), "Não encontrei a coluna"),
                           (planilha(), "vazio")):
        r = api.post("/api/vendas/pedidos/ler", files={"arquivo": ("x.xlsx", arquivo)})
        assert r.status_code == 400 and texto in msg(r.json())
