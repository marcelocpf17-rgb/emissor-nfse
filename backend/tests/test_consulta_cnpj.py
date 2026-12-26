"""Dados do cartão CNPJ no cadastro do cliente. Nenhum teste acessa a internet."""
import pytest
import requests

CNPJ = "60779342000183"
BRASILAPI = {"razao_social": "CLIENTE LTDA", "cep": "70307901", "logradouro": "SCS QUADRA 07", "numero": "100",
             "complemento": "", "bairro": "ASA SUL", "municipio": "BRASILIA", "uf": "DF",
             "codigo_municipio_ibge": 5300108, "email": None, "ddd_telefone_1": ""}
CNPJA = {"address": {"details": "SALA   201"}, "emails": [{"address": "Contato@Cliente.com.br"}],
         "phones": [{"number": "+556133334444"}]}
CNPJ_WS = {"estabelecimento": {"complemento": "ANDAR 2", "email": "OUTRO@CLIENTE.COM.BR",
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


def test_separa_cnpj_inexistente_de_consulta_fora_do_ar(api, fontes):
    fontes["brasilapi.com.br"] = Resposta({}, 404)
    assert api.get(f"/api/cnpj/{CNPJ}").status_code == 404
    fontes["brasilapi.com.br"] = Resposta({}, 429)
    r = api.get(f"/api/cnpj/{CNPJ}")
    assert r.status_code == 502 and "agora" in r.json()["detail"]["mensagens"][0]
