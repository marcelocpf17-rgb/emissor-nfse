"""Cruzamento dos códigos fiscais e conferência diária das tabelas oficiais (sem acessar a internet)."""
import copy
import datetime as dt
import io
import json
import tarfile

import openpyxl
import pytest

from app import codigos_fiscais as K
from app import models as m


@pytest.fixture(autouse=True)
def limpa():
    K._memoria.clear()
    yield
    K._memoria.clear()


def _sessao():
    from app.db import Sessao
    return Sessao()


def _xlsx(abas: dict[str, list], mesclar=()):
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for nome, linhas in abas.items():
        ws = wb.create_sheet(nome)
        for linha in linhas:
            ws.append(linha)
        for faixa in mesclar:
            ws.merge_cells(faixa)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


CABECALHO = ["Item LC 116", "Descrição Item", "NBS", "DESCRIÇÃO NBS", "INDOP", "Local", "cClassTrib", "nome cClassTrib"]


def test_anexo_viii_com_celulas_mescladas_e_colunas_independentes():
    dados = _xlsx({"tabela geral": [CABECALHO,
                                    ["01.01", "x", "1.1502.10.00", "a", 100301, "l", "000001", "n"],
                                    [None, None, None, None, None, None, 200043, "n"],
                                    ["99.03.01", "y", "1.1002.10.00", "b", "020201", "l", "200045", "n"]]},
                  mesclar=("A2:A3", "C2:C3", "E2:E3"))
    assert K.ler_anexo_viii(dados) == {
        ("0101", "115021000", "i", "100301"), ("0101", "115021000", "c", "000001"), ("0101", "115021000", "c", "200043"),
        ("990301", "110021000", "i", "020201"), ("990301", "110021000", "c", "200045")}


def test_planilha_com_colunas_trocadas_nao_e_aceita():
    with pytest.raises(K.ErroTabela):
        K.ler_anexo_viii(_xlsx({"tabela geral": [["Item", "NBS"], ["01.01", "1.1502.10.00"]]}))


def _pacote(*scripts):
    b = io.BytesIO()
    with tarfile.open(fileobj=b, mode="w:gz") as t:
        for nome, sql in scripts:
            i = tarfile.TarInfo(f"calc-main/flyway/sql/{nome}")
            i.size = len(sql.encode())
            t.addfile(i, io.BytesIO(sql.encode()))
    return b.getvalue()


BASE = """
PRAGMA foreign_keys = ON;
CREATE TABLE SITUACAO_TRIBUTARIA (SITR_ID, SITR_IND_GIBSCBS);
CREATE TABLE CLASSIFICACAO_TRIBUTARIA (CLTR_ID, CLTR_CD, CLTR_DESCRICAO, CLTR_SITR_ID, CLTR_INICIO_VIGENCIA, CLTR_FIM_VIGENCIA);
CREATE TABLE TIPO_DFE (TPDF_ID, TPDF_SIGLA);
CREATE TABLE TIPO_DFE_CLASSIFICACAO (TDCL_CLTR_ID, TDCL_TPDF_ID, TDCL_INICIO_VIGENCIA, TDCL_FIM_VIGENCIA);
CREATE TABLE INDICADOR_OPERACAO_IBS_CBS (IOIC_ID, IOIC_CD);
CREATE TABLE CLASSIF_NBS_INDOP_LC (CNIL_LSLC_CD, CNIL_NBS_CD, CNIL_IOIC_ID, CNIL_CLTR_ID, CNIL_INICIO_VIGENCIA, CNIL_FIM_VIGENCIA);
INSERT INTO SITUACAO_TRIBUTARIA VALUES (1, 1);
INSERT INTO TIPO_DFE VALUES (1, 'NFS-e'), (2, 'NF-e');
INSERT INTO CLASSIFICACAO_TRIBUTARIA VALUES (1, '000001', 'Integral', 1, '2026-01-01', NULL), (2, '200001', 'Só NF-e', 1, '2026-01-01', NULL);
INSERT INTO TIPO_DFE_CLASSIFICACAO VALUES (1, 1, '2026-01-01', NULL), (2, 2, '2026-01-01', NULL);
INSERT INTO INDICADOR_OPERACAO_IBS_CBS VALUES (1, '100301'), (2, '050101');
"""


def test_base_da_receita_respeita_vigencia_e_tipo_de_documento():
    r = K.ler_receita(_pacote(
        ("criacao/B0001__base.sql", BASE),
        ("manutencao/V0002__a.sql", "INSERT INTO CLASSIF_NBS_INDOP_LC VALUES ('1.01','115021000',1,1,'2026-01-01','2026-12-31');"),
        ("manutencao/V0003__b.sql", "INSERT INTO CLASSIF_NBS_INDOP_LC VALUES ('1.01','115021000',2,1,'2027-01-01',NULL);"),
    ), dt.date(2026, 12, 27))
    assert list(r["classes"]) == ["000001"]
    assert ("0101", "115021000", "i", "100301") in r["linhas"] and ("0101", "115021000", "i", "050101") not in r["linhas"]
    assert r["proxima_virada"] == "2027-01-01"


def test_script_da_receita_nao_sai_do_arquivo_temporario(tmp_path):
    alvo = tmp_path / "fora.db"
    with pytest.raises(K.ErroTabela):
        K.ler_receita(_pacote(("criacao/B0001__base.sql", f"ATTACH '{alvo}' AS f; CREATE TABLE f.x (a);")), dt.date(2026, 12, 27))
    assert not alvo.exists()


def test_divergencia_entre_as_fontes_e_codigos_que_o_portal_recusaria():
    r = K._juntar({("0101", "1", "c", "000001"), ("0101", "1", "c", "011001"), ("0101", "1", "i", "100301")},
                  {("0101", "1", "c", "200043"), ("0101", "1", "i", "100301"), ("0101", "1", "i", "999999")},
                  {"000001": {}, "200043": {}})
    assert r == {"0101": {"1": {"i": ["100301"], "c": ["000001", "200043"], "div": ["000001", "200043"]}}}


def test_escolhe_a_maior_versao_no_portal(monkeypatch):
    base = "https://www.gov.br/nfse/pt-br/x/"
    itens = [{"@id": base + n, "title": n, "effective": q} for n, q in (
        ("anexoviii-correlacao_v1-01-00.xlsx", "1969-12-31T03:00:00"), ("anexo_viii-tabela-v01-02-00-20261026.xlsx", "2026-10-26T18:25:29"),
        ("anexovii-indop_v1-03-00.xlsx", "2026-12-01T00:00:00"))]
    monkeypatch.setattr(K, "_baixar", lambda url: json.dumps({"items": itens}).encode())
    f = K._mais_novo("rtc", r"anexo_?viii")
    assert (f["versao"], f["publicado"]) == ("1.02.00", "2026-10-26")
    itens[:] = itens[2:]
    with pytest.raises(K.ErroTabela):
        K._mais_novo("rtc", r"anexo_?viii")


def test_listas_e_relacao_na_api(empresa_pronta):
    api, _, srv = empresa_pronta
    d = api.get("/api/codigos").json()
    assert ["010302"] == [c for c, _ in d["servicos"] if c == "010302"] and len(d["nbs"]) > 900
    assert d["fontes"]["anexo_viii"]["versao"] and d["conferido_em"] is None
    rel = api.get("/api/codigos/relacao", params={"cod_trib_nac": "171901"}).json()
    assert {r["nbs"] for r in rel} == {"113022100", "113022200", "113022300"}
    assert all(r["classes"] == ["200052"] and r["indops"] == ["100301"] for r in rel)
    # só a Receita traz este código: aparece, mas marcado como divergente
    r, = api.get("/api/codigos/relacao", params={"cod_trib_nac": "990101"}).json()
    assert set(r["divergentes"]) == {"000001", "100301"}
    assert api.get("/api/codigos/relacao", params={"cod_trib_nac": "880101"}).json() == []
    assert api.get("/api/servicos").json()[0]["avisos_codigos"] == []


def _nova_sem(cod_trib, nbs, tipo, cod):
    t = copy.deepcopy(K.embutida())
    t["relacoes"][cod_trib[:4]][nbs][tipo].remove(cod)
    t["identidade"] = K._identidade(t)
    return t


def test_mudanca_na_tabela_avisa_sem_trocar_o_codigo(empresa_pronta, monkeypatch):
    api, _, _ = empresa_pronta
    corpo = {"nome": "Contabilidade", "descricao": "Contabilidade", "cod_trib_nac": "171901", "cod_nbs": "113022100",
             "ibscbs_cst": "200", "ibscbs_c_class_trib": "200052", "ibscbs_c_ind_op": "100301"}
    id_ = api.post("/api/servicos", json=corpo).json()["id"]
    monkeypatch.setattr(K, "montar", lambda atual=None: _nova_sem("171901", "113022100", "c", "200052"))
    with _sessao() as db:
        assert K.atualizar(db)
    s = next(x for x in api.get("/api/servicos").json() if x["id"] == id_)
    assert s["ibscbs_c_class_trib"] == "200052" and "saiu da tabela oficial" in s["avisos_codigos"][0]
    assert any("Contabilidade" in a and "tabelas oficiais" in a for a in api.get("/api/painel").json()["alertas"])
    # a pessoa conferiu e salvou: o aviso não volta, nem na conferência seguinte
    assert api.put(f"/api/servicos/{id_}", json=corpo).status_code == 200
    with _sessao() as db:
        K.atualizar(db)
    assert next(x for x in api.get("/api/servicos").json() if x["id"] == id_)["avisos_codigos"] == []


def test_codigo_que_o_portal_recusa_avisa_sempre(empresa_pronta):
    api, _, _ = empresa_pronta
    id_ = api.post("/api/servicos", json={"nome": "Errado", "descricao": "Errado", "cod_trib_nac": "010302",
                                          "cod_nbs": "999999999", "ibscbs_cst": "011", "ibscbs_c_class_trib": "011001"}).json()["id"]
    avisos = " ".join(next(x for x in api.get("/api/servicos").json() if x["id"] == id_)["avisos_codigos"])
    assert "E0316" in avisos and "E0958" in avisos


def test_uma_conferencia_por_dia_e_falha_mantem_a_tabela(api, monkeypatch):
    chamadas = []

    def falha(atual=None):
        chamadas.append(1)
        raise K.ErroTabela("fora do ar")
    monkeypatch.setattr(K, "montar", falha)
    with _sessao() as db:
        K.conferir_se_preciso(db)
        K.conferir_se_preciso(db)          # falhou há pouco: espera uma hora
        assert len(chamadas) == 1 and K.situacao(db)["falhou"] and K.tabela(db)["identidade"] == K.embutida()["identidade"]
        r = db.get(m.TabelaCodigos, 1)
        r.tentado_em = m.agora() - dt.timedelta(hours=2)
        db.commit()
        monkeypatch.setattr(K, "montar", lambda atual=None: chamadas.append(1) or atual)
        K.conferir_se_preciso(db)
        K.conferir_se_preciso(db)          # já conferiu hoje
        assert len(chamadas) == 2 and not K.situacao(db)["falhou"]
    assert api.get("/api/sistema").json()["codigos_conferidos_em"]


def test_tabela_que_encolheu_nao_entra():
    t = copy.deepcopy(K.embutida())
    t["nbs"] = dict(list(t["nbs"].items())[:550])
    with pytest.raises(K.ErroTabela):
        K._conferir_tamanho(t, K.embutida())
