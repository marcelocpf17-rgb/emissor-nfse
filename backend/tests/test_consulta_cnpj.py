"""Dados do cartão CNPJ no cadastro do cliente. Nenhum teste acessa a internet."""
import pytest
import requests

CNPJ = "60779342000183"
BRASILAPI = {"razao_social": "CLIENTE LTDA", "cep": "70307901", "logradouro": "SCS QUADRA 07", "numero": "100",
             "complemento": "", "bairro": "ASA SUL", "municipio": "BRASILIA", "uf": "DF",
             "codigo_municipio_ibge": 5300108, "email": None, "ddd_telefone_1": ""}
CNPJA = {"company": {"legalName": "Cliente Ltda"}, "tradeName": None,
         "address": {"street": "Scs Quadra 07", "number": "100", "details": "Sala   201", "district": "Asa Sul",
                     "city": "Brasília", "state": "DF", "postalCode": "70307901", "municipality": "5300108"}, "emails": [{"address": "Contato@Cliente.com.br"}],
         "phones": [{"number": "+556133334444"}]}
CNPJ_WS = {"razao_social": "CLIENTE LTDA", "simples": {"simples": "Sim", "mei": "Não"},
           "estabelecimento": {"cep": "70307901", "logradouro": "SCS QUADRA 07", "numero": "100", "bairro": "ASA SUL",
                               "cidade": {"nome": "Brasília", "ibge_id": 5300108}, "estado": {"sigla": "DF"},
                               "complemento": "ANDAR 2", "email": "OUTRO@CLIENTE.COM.BR",
                               "ddd1": "61", "telefone1": "22221111"}}


class Resposta:
    def __init__(self, corpo, status=200):
        self.corpo, self.status_code = corpo, status

    def json(self):
        return self.corpo

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code))


@pytest.fixture
def fontes(monkeypatch):
    respostas = {"brasilapi.com.br": Resposta(BRASILAPI), "api.cnpja.com": Resposta(CNPJA),
                 "publica.cnpj.ws": Resposta(CNPJ_WS)}
    respostas["chamadas"] = []

    def get(url, **_):
        site = url.split("/")[2]
        respostas["chamadas"].append(site)
        if isinstance(respostas[site], Exception):
            raise respostas[site]
        return respostas[site]
    monkeypatch.setattr(requests, "get", get)
    return respostas


def consultar(api):
    r = api.get(f"/api/cnpj/{CNPJ}")
    assert r.status_code == 200, r.text
    return r.json()


def contato(d):
    return d["complemento"], d["email"], d["fone"]


def test_completa_o_que_a_fonte_principal_nao_traz(api, fontes):
    d = consultar(api)
    assert contato(d) == ("SALA 201", "contato@cliente.com.br", "6133334444")
    assert d["razao_social"] == "CLIENTE LTDA" and d["cod_municipio"] == "5300108"
    assert "publica.cnpj.ws" not in fontes["chamadas"]


def test_nao_troca_o_que_ja_veio(api, fontes):
    fontes["brasilapi.com.br"] = Resposta({**BRASILAPI, "complemento": "BLOCO A", "ddd_telefone_1": "6199998888"})
    assert contato(consultar(api)) == ("BLOCO A", "contato@cliente.com.br", "6199998888")


def test_usa_a_terceira_fonte_quando_a_segunda_falha(api, fontes):
    fontes["api.cnpja.com"] = Resposta({}, 404)
    assert contato(consultar(api)) == ("ANDAR 2", "outro@cliente.com.br", "6122221111")


def test_fontes_extras_fora_do_ar_nao_atrapalham(api, fontes):
    fontes["api.cnpja.com"] = requests.ConnectTimeout()
    fontes["publica.cnpj.ws"] = Resposta({}, 429)
    d = consultar(api)
    assert contato(d) == (None, None, None) and d["razao_social"] == "CLIENTE LTDA"


ENDERECO = {"razao_social": "CLIENTE LTDA", "cep": "70307901", "logradouro": "SCS QUADRA 07", "numero": "100",
            "bairro": "ASA SUL", "uf": "DF", "cod_municipio": "5300108"}


@pytest.mark.parametrize("falha", [Resposta({}, 403), Resposta({}, 429), Resposta({}, 503), Resposta({}, 404),
                                   Resposta({}), requests.ReadTimeout(), requests.ConnectionError()])
def test_brasilapi_fora_do_ar_nao_impede_o_preenchimento(api, fontes, falha):
    fontes["brasilapi.com.br"] = falha
    d = consultar(api)
    assert {k: d[k] for k in ENDERECO} == ENDERECO
    assert contato(d) == ("SALA 201", "contato@cliente.com.br", "6133334444")
    fontes["api.cnpja.com"] = Resposta({}, 429)
    d = consultar(api)
    assert {k: d[k] for k in ENDERECO} == ENDERECO and d["op_simples"] == 3
    assert contato(d) == ("ANDAR 2", "outro@cliente.com.br", "6122221111")


def test_separa_cnpj_inexistente_de_consulta_fora_do_ar(api, fontes):
    fontes["brasilapi.com.br"] = Resposta({}, 400)
    assert api.get(f"/api/cnpj/{CNPJ}").status_code == 404
    assert fontes["chamadas"] == ["brasilapi.com.br"]
    fontes["brasilapi.com.br"] = Resposta({}, 429)
    fontes["api.cnpja.com"] = Resposta({}, 404)   # só não está no cache do CNPJá
    fontes["publica.cnpj.ws"] = requests.ReadTimeout()
    r = api.get(f"/api/cnpj/{CNPJ}")
    assert r.status_code == 502
    assert "(BrasilAPI: 429; CNPJá: 404; CNPJ.ws: demorou)" in r.json()["detail"]["mensagens"][0]
