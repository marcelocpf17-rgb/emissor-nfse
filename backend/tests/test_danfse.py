"""PDF da nota: modelo da NT 008 v1.03.01, nome do arquivo e endereço temporário da aba do navegador."""
import gzip
import io
import re
import zipfile
from decimal import Decimal
from pathlib import Path

import pytest
from lxml import etree

from app.motor import danfse
from app.motor import dps as D
from app.motor.simulador import SefinFalsa
from conftest import CNPJ

RAIZ = Path(__file__).resolve().parents[2]


def _xml(regime=D.ME_EPP, codigo="010302", descricao="Teste", info=None):
    d = D.DadosDPS(tp_amb=2, serie="1", numero=9, prestador=D.Prestador(CNPJ, "5300108", regime, 1),
                   tomador=D.Tomador("CLIENTE", "60779342000183", cod_municipio="3550308", cep="01310100",
                                     logradouro="RUA A", numero="10", complemento="SALA 2", bairro="CENTRO"),
                   servico=D.Servico(codigo, descricao, Decimal("100"), "5300108", "115090000", info_compl=info,
                                     ibscbs=D.IbsCbs("100301", "000", "000001")))
    return SefinFalsa()._autorizar(etree.tostring(D.montar_dps_v102(d)[0]))[1]


@pytest.fixture
def gerar(monkeypatch, tmp_path):
    """Gera o PDF e devolve os textos escritos nele (só da última disposição tentada)."""
    def _gerar(xml):
        escritos, original, inicio = [], danfse.Pagina.texto, danfse.Pagina.__init__
        monkeypatch.setattr(danfse.Pagina, "__init__", lambda self, pdf: (escritos.clear(), inicio(self, pdf))[1])
        monkeypatch.setattr(danfse.Pagina, "texto", lambda self, x, y, t, *a, **k: (
            escritos.append((y, t)), original(self, x, y, t, *a, **k))[1])
        (tmp_path / "n.xml").write_bytes(xml)
        danfse.gerar(tmp_path / "n.xml", tmp_path / "n.pdf")
        assert len(re.findall(rb"/Type /Page\b", (tmp_path / "n.pdf").read_bytes())) == 1
        assert max(y for y, _ in escritos) < danfse.FUNDO      # nada fora da página
        monkeypatch.undo()
        return [t for _, t in escritos]
    return _gerar


def test_modelo_da_nota_tecnica(gerar):
    t = gerar(_xml())
    for esperado in ("DANFSe v2.1", "NFS-e SEM VALIDADE JURÍDICA", "São Paulo / SP", "3550308 / 01.310-100",
                     "RUA A, 10, SALA 2, CENTRO", "01.03.02 / -", "1.1509.00.00", "SIMPLES NACIONAL",
                     "Optante - Microempresa ou Empresa de ...", "O DESTINATÁRIO É O PRÓPRIO TOMADOR/ADQUIRENTE DA OPERAÇÃO",
                     "INTERMEDIÁRIO DA OPERAÇÃO NÃO IDENTIFICADO NA NFS-e", "000 / 000001", "R$ 100,00"):
        assert esperado in t, esperado


def test_blocos_que_nao_se_aplicam(gerar):
    t = gerar(_xml(regime=D.NAO_OPTANTE, codigo="990101"))
    assert "SIMPLES NACIONAL" not in t
    assert "TRIBUTAÇÃO MUNICIPAL (ISSQN) - OPERAÇÃO NÃO SUJEITA AO ISSQN" in t


def test_textos_longos_continuam_em_uma_pagina(gerar):
    t = gerar(_xml(descricao="linha\n" * 200, info="Texto livre. " * 150))
    assert any(x.startswith("Totais Aproximados dos Tributos") for x in t)


def test_lista_de_municipios_igual_a_das_telas():
    assert gzip.decompress((RAIZ / "backend/app/motor/municipios.json.gz").read_bytes()) == \
        (RAIZ / "frontend/public/municipios.json").read_bytes()


def test_arquivo_com_o_nome_da_chave_e_endereco_temporario(empresa_pronta):
    api, cli, srv = empresa_pronta
    corpo = {"cliente_id": cli["id"], "servico_id": srv["id"], "valor": "10.00"}
    nota, outra = (api.post("/api/notas", json=corpo).json() for _ in range(2))
    arquivo = f"{nota['chave']}.pdf"
    url = api.get(f"/api/notas/{nota['id']}/pdf/endereco").json()["url"]
    assert url.endswith("/" + arquivo)

    sessao = api.headers.pop("Authorization")            # a aba do navegador não manda o cabeçalho
    r = api.get(url)
    assert r.status_code == 200 and r.content[:4] == b"%PDF"
    assert r.headers["content-disposition"] == f'inline; filename="{arquivo}"'
    # vale só para aquela nota, e não serve como sessão
    assert api.get(url.replace(f"/notas/{nota['id']}/", f"/notas/{outra['id']}/")).status_code == 401
    acesso = url.split("/")[-2]
    assert api.get("/api/notas", headers={"Authorization": f"Bearer {acesso}"}).status_code == 401
    assert api.get(url.replace(acesso, sessao.split()[1])).status_code == 401
    assert api.get(f"/api/notas/{nota['id']}/pdf/endereco").status_code == 401

    api.headers["Authorization"] = sessao
    z = api.get("/api/exportar", params={"inicio": "2000-01-01", "fim": "2100-01-01"})
    assert arquivo in {n.split("/")[-1] for n in zipfile.ZipFile(io.BytesIO(z.content)).namelist()}
