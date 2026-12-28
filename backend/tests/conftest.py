"""
Ambiente de teste: banco em memória, certificado A1 fictício e uma Sefin
simulada (nenhum teste fala com o portal de verdade).
"""
import os
import sys
from pathlib import Path

import pytest
from cryptography.fernet import Fernet

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["NFSE_BANCO"] = "sqlite:///:memory:"
os.environ["NFSE_CHAVE_COFRE"] = Fernet.generate_key().decode()
os.environ["NFSE_PLANO_INICIAL"] = "completo"      # os planos têm os testes deles em test_planos.py
os.environ["NFSE_ESPERAS_RETENTATIVA"] = "[0, 0, 0]"

CNPJ = "36565605000177"
SENHA_PFX = "senha-teste"
NS = "http://www.sped.fazenda.gov.br/nfse"


from app.motor.simulador import SefinFalsa, gerar_pfx  # noqa: E402,F401


@pytest.fixture
def sefin(monkeypatch):
    from app import emissao
    from app.motor.sefin import Sefin
    falsa = SefinFalsa()
    from app.motor.sefin import Adn
    monkeypatch.setattr(emissao, "criar_sefin",
                        lambda amb, cert: Sefin(amb, sessao=falsa, esperas=(0, 0, 0)))
    monkeypatch.setattr(emissao, "criar_adn", lambda amb, cert: Adn(amb, sessao=falsa, pausa=0))
    from app import parametros_municipais
    from app.motor.sefin import Parametros
    parametros_municipais._memoria.clear()
    monkeypatch.setattr(emissao, "criar_parametros", lambda amb, cert: Parametros(amb, sessao=falsa))
    return falsa


@pytest.fixture
def api(sefin):
    from fastapi.testclient import TestClient
    from sqlalchemy.pool import StaticPool
    from app import db as dbmod
    from app.main import app
    motor = dbmod.create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    dbmod.Base.metadata.create_all(motor)
    dbmod.Sessao.configure(bind=motor)
    c = TestClient(app)
    tok = c.post("/api/auth/cadastro", json={"aceite_termos": True, "nome": "Marcelo", "email": "teste@exemplo.com",
                                             "senha": "senha-forte-1"}).json()["token"]
    c.headers["Authorization"] = f"Bearer {tok}"
    return c


@pytest.fixture
def empresa_pronta(api):
    r = api.put("/api/empresa", json={
        "cnpj": "36.565.605/0001-77", "razao_social": "EMPRESA TESTE LTDA", "cod_municipio": "5300108",
        "uf": "DF", "op_simples": 3, "reg_ap_trib_sn": 1, "p_tot_trib_sn": "6.00", "numero_inicial": 10})
    assert r.status_code == 200, r.text
    r = api.post("/api/certificado", files={"arquivo": ("a1.pfx", gerar_pfx())},
                 data={"senha": SENHA_PFX, "consentimento": "true"})
    assert r.status_code == 200, r.text
    cli = api.post("/api/clientes", json={
        "nome": "NEMEA TECHNOLOGIES LTDA", "documento": "60.779.342/0001-83", "cod_municipio": "5300108",
        "cep": "70307-901", "logradouro": "SCS QUADRA 07 BLOCO A", "numero": "100", "bairro": "ASA SUL"}).json()
    srv = api.post("/api/servicos", json={
        "nome": "Certificado A1", "descricao": "ECNPJ A1", "cod_trib_nac": "010302", "cod_nbs": "115090000",
        "aliquota_iss": "5.00", "ibscbs_cst": "000", "ibscbs_c_class_trib": "000001",
        "ibscbs_c_ind_op": "100301"}).json()
    return api, cli, srv
