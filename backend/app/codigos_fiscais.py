"""
Tabelas oficiais dos códigos do serviço e o cruzamento entre eles, conferidas todo dia.

Fontes:
- Anexo VIII do Portal Nacional: subitem da LC 116 x NBS x cIndOp x cClassTrib;
- Anexo B do Portal Nacional: lista de códigos de tributação nacional e de NBS;
- base da calculadora da Receita Federal (GitHub): os cClassTrib aceitos em NFS-e e a mesma correlação,
  usada como segunda opinião. Onde as duas não concordam, o Drux mostra a opção e não preenche sozinho.

A correlação orienta, não decide: o portal não recusa a nota por ela, e há códigos válidos fora dela. Por isso
as telas aceitam outros códigos, e uma tabela nova nunca altera o código de um serviço já cadastrado.

Uma cópia vai junto com o programa (motor/codigos_fiscais.json.gz, feita por ferramentas/gerar_codigos.py) e
vale até a primeira conferência; depois vale a que fica no banco.
"""
from __future__ import annotations

import datetime as dt
import gzip
import hashlib
import io
import json
import logging
import re
import sqlite3
import tarfile
import tempfile
import threading
from pathlib import Path

import requests
from sqlalchemy.orm import Session

from . import models as m
from .config import config
from .motor.ibscbs import CODIGOS_CINDOP

log = logging.getLogger("drux.codigos")
EMBUTIDA = Path(__file__).parent / "motor" / "codigos_fiscais.json.gz"
FUSO_BRASILIA = dt.timezone(dt.timedelta(hours=-3))

PORTAL = "https://www.gov.br/nfse/++api++/pt-br/biblioteca/documentacao-tecnica/{}?b_size=200"
RECEITA_VERSAO = "https://raw.githubusercontent.com/ReceitaFederal/calculadora-rtc-regime-regular/main/CHANGELOG.md"
RECEITA_BASE = "https://codeload.github.com/ReceitaFederal/calculadora-rtc-regime-regular/tar.gz/refs/heads/main"
TAMANHO_MAXIMO = 60_000_000
TENTAR_DE_NOVO = dt.timedelta(hours=1)


class ErroTabela(Exception):
    """A fonte não respondeu ou veio num formato que não dá para confiar. A tabela em uso continua valendo."""


# ------------------------------------------------------------------ leitura das fontes
def _baixar(url: str) -> bytes:
    try:
        with requests.get(url, headers={"User-Agent": "Drux", "Accept": "*/*"}, timeout=60, stream=True) as r:
            r.raise_for_status()
            partes, total = [], 0
            for parte in r.iter_content(1 << 16):
                total += len(parte)
                if total > TAMANHO_MAXIMO:
                    raise ErroTabela(f"Arquivo grande demais em {url}")
                partes.append(parte)
            return b"".join(partes)
    except requests.RequestException as ex:
        raise ErroTabela(f"Sem resposta de {url.split('/')[2]}: {type(ex).__name__}") from ex


def _mais_novo(pasta: str, nome: str) -> dict:
    """O arquivo de maior versão da pasta do portal cujo endereço casa com `nome`."""
    try:
        itens = json.loads(_baixar(PORTAL.format(pasta)))["items"]
    except (ValueError, KeyError, TypeError) as ex:
        raise ErroTabela(f"A lista de documentos do portal ({pasta}) mudou de formato") from ex
    achados = []
    for i in itens:
        url = str(i.get("@id", ""))
        arquivo = url.rsplit("/", 1)[-1]
        versao = re.search(r"v(\d+)[.-](\d+)(?:[.-](\d{1,2})(?!\d))?", arquivo)
        if re.search(nome, arquivo) and arquivo.endswith(".xlsx") and versao and url.startswith("https://www.gov.br/"):
            numeros = tuple(int(x or 0) for x in versao.groups())
            quando = str(i.get("effective") or "")[:10]
            achados.append((numeros, quando, url, i.get("title") or arquivo))
    if not achados:
        raise ErroTabela(f"Não achei a planilha oficial ({nome}) no portal")
    numeros, quando, url, titulo = max(achados)
    return {"versao": ".".join(f"{n:02d}" if k else str(n) for k, n in enumerate(numeros)), "arquivo": titulo,
            "url": url, "publicado": quando if quando > "2000" else None}


def _planilha(dados: bytes):
    import openpyxl
    try:
        return openpyxl.load_workbook(io.BytesIO(dados))
    except Exception as ex:
        raise ErroTabela(f"Planilha oficial ilegível: {type(ex).__name__}") from ex


def _digitos(v) -> str:
    return re.sub(r"\D", "", str(v if v is not None else ""))


def _texto(v) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip()


def _subitem(v) -> str:
    """01.01 (ou 1.01) vira 0101; 99.03.01 vira 990301."""
    partes = [p for p in re.split(r"\D+", str(v or "")) if p]
    return "".join(p.zfill(2) for p in partes)


def ler_anexo_viii(dados: bytes) -> set[tuple[str, str, str, str]]:
    """Linhas (subitem, NBS, tipo, código), com tipo "i" para cIndOp e "c" para cClassTrib.

    cIndOp e cClassTrib ficam separados porque, na planilha, cada coluna tem as próprias células mescladas:
    estarem na mesma linha não quer dizer que um dependa do outro.
    """
    aba = next((a for a in _planilha(dados).worksheets if "tabela geral" in a.title.lower()), None)
    if aba is None:
        raise ErroTabela("O Anexo VIII veio sem a aba \"tabela geral\"")
    for faixa in list(aba.merged_cells.ranges):
        valor = aba.cell(faixa.min_row, faixa.min_col).value
        aba.unmerge_cells(str(faixa))
        for linha in aba.iter_rows(faixa.min_row, faixa.max_row, faixa.min_col, faixa.max_col):
            for celula in linha:
                celula.value = valor
    linhas = aba.iter_rows(values_only=True)
    titulos = [_texto(t).lower() for t in next(linhas)]
    try:
        c_item, c_nbs, c_ind, c_class = (titulos.index(t) for t in ("item lc 116", "nbs", "indop", "cclasstrib"))
    except ValueError as ex:
        raise ErroTabela("O Anexo VIII mudou de colunas") from ex
    saida = set()
    for r in linhas:
        item, nbs = _subitem(r[c_item]), _digitos(r[c_nbs])
        if len(item) not in (4, 6) or len(nbs) != 9:
            continue
        for tipo, valor in (("i", r[c_ind]), ("c", r[c_class])):
            if _digitos(valor):
                saida.add((item, nbs, tipo, _digitos(valor).zfill(6)))
    return saida


def ler_anexo_b(dados: bytes) -> tuple[dict[str, str], dict[str, str]]:
    """(códigos de tributação nacional, NBS), cada um com a descrição."""
    servicos, nbs = {}, {}
    for aba in _planilha(dados).worksheets:
        for r in aba.iter_rows(values_only=True):
            if "SERV" in aba.title.upper() and len(r) >= 5:
                cod = _digitos(r[0]).zfill(6)
                if len(cod) == 6 and _digitos(r[3]) not in ("", "0", "00") and _texto(r[4]):
                    servicos[cod] = _texto(r[4])
            elif "NBS" in aba.title.upper() and len(r) >= 2:
                cod = _digitos(r[0])
                if len(cod) == 9 and _texto(r[1]):
                    nbs[cod] = _texto(r[1])
    return servicos, nbs


def ler_receita(pacote: bytes, hoje: dt.date) -> dict:
    """Monta a base da calculadora (os scripts SQL dela, em um SQLite temporário) e tira o que vale em `hoje`."""
    scripts: dict[str, dict[int, bytes]] = {"B": {}, "V": {}}
    try:
        with tarfile.open(fileobj=io.BytesIO(pacote), mode="r:gz") as tar:
            for membro in tar:
                achado = re.search(r"/flyway/sql/(?:criacao|manutencao)/([BV])(\d+)__[^/]*\.sql$", membro.name)
                if achado and membro.isfile():
                    scripts[achado[1]][int(achado[2])] = tar.extractfile(membro).read()
    except (tarfile.TarError, OSError, EOFError) as ex:
        raise ErroTabela("O pacote da calculadora da Receita veio danificado") from ex
    if not scripts["B"]:
        raise ErroTabela("A calculadora da Receita mudou de formato")
    base = max(scripts["B"])
    ordem = [scripts["B"][base]] + [sql for n, sql in sorted(scripts["V"].items()) if n > base]

    with tempfile.TemporaryDirectory() as pasta:
        con = sqlite3.connect(Path(pasta) / "calculadora.db")
        try:
            # os scripts só podem mexer neste arquivo temporário
            con.set_authorizer(lambda acao, *_: sqlite3.SQLITE_DENY if acao in (sqlite3.SQLITE_ATTACH, sqlite3.SQLITE_DETACH)
                               else sqlite3.SQLITE_OK)
            for sql in ordem:
                con.executescript(re.sub(r"(?i)PRAGMA\s+foreign_keys[^;]*;", "", sql.decode("utf-8")))
            dia = hoje.isoformat()

            def vale(p):
                return f"{p}_INICIO_VIGENCIA <= '{dia}' AND ({p}_FIM_VIGENCIA IS NULL OR {p}_FIM_VIGENCIA >= '{dia}')"

            classes = {cod: {"nome": _texto(nome), "tributa": bool(ind)} for cod, nome, ind in con.execute(f"""
                SELECT CLTR_CD, CLTR_DESCRICAO, SITR_IND_GIBSCBS FROM TIPO_DFE_CLASSIFICACAO
                JOIN TIPO_DFE ON TPDF_ID = TDCL_TPDF_ID JOIN CLASSIFICACAO_TRIBUTARIA ON CLTR_ID = TDCL_CLTR_ID
                JOIN SITUACAO_TRIBUTARIA ON SITR_ID = CLTR_SITR_ID
                WHERE TPDF_SIGLA = 'NFS-e' AND {vale('TDCL')} AND {vale('CLTR')} ORDER BY CLTR_CD""")}
            linhas = set()
            for item, nbs, ind, classe in con.execute(f"""
                    SELECT CNIL_LSLC_CD, CNIL_NBS_CD, IOIC_CD, CLTR_CD FROM CLASSIF_NBS_INDOP_LC
                    JOIN INDICADOR_OPERACAO_IBS_CBS ON IOIC_ID = CNIL_IOIC_ID
                    JOIN CLASSIFICACAO_TRIBUTARIA ON CLTR_ID = CNIL_CLTR_ID WHERE {vale('CNIL')}"""):
                linhas |= {(_subitem(item), nbs, "i", ind), (_subitem(item), nbs, "c", classe)}
            # dia em que uma regra já publicada passa a valer (ou deixa de valer), para reler a base nesse dia
            viradas = []
            for t, p in (("TIPO_DFE_CLASSIFICACAO", "TDCL"), ("CLASSIFICACAO_TRIBUTARIA", "CLTR"), ("CLASSIF_NBS_INDOP_LC", "CNIL")):
                viradas += [d for (d,) in con.execute(f"SELECT min({p}_INICIO_VIGENCIA) FROM {t} WHERE {p}_INICIO_VIGENCIA > '{dia}'") if d]
                viradas += [d for (d,) in con.execute(f"SELECT date(min({p}_FIM_VIGENCIA), '+1 day') FROM {t} WHERE {p}_FIM_VIGENCIA >= '{dia}'") if d]
        except (sqlite3.Error, UnicodeDecodeError) as ex:
            raise ErroTabela(f"A base da calculadora da Receita mudou de formato ({ex})") from ex
        finally:
            con.close()
    return {"classes": classes, "linhas": sorted(linhas), "proxima_virada": min(viradas, default=None)}


def _versao_receita(changelog: bytes) -> dict:
    achado = re.search(r"^## \[(\d+[\d.]*)\] - (\d{4}-\d\d-\d\d)", changelog.decode("utf-8", "replace"), re.M)
    if not achado:
        raise ErroTabela("Não achei a versão da calculadora da Receita")
    return {"versao": achado[1], "publicado": achado[2], "arquivo": "calculadora-rtc-regime-regular",
            "url": "https://github.com/ReceitaFederal/calculadora-rtc-regime-regular"}


# ------------------------------------------------------------------ montagem
def _resumo(dados: bytes) -> str:
    return hashlib.sha256(dados).hexdigest()[:16]


def _juntar(portal: set, receita: set, classes: dict) -> dict:
    """{subitem: {NBS: {"i": [...], "c": [...], "div": [...]}}}; "div" são os códigos que só uma das fontes traz."""
    r: dict = {}
    for linha in sorted(portal | receita):
        item, nbs, tipo, cod = linha
        if cod not in (CODIGOS_CINDOP if tipo == "i" else classes):
            continue       # o portal recusaria (E0901 e E0958)
        alvo = r.setdefault(item, {}).setdefault(nbs, {"i": [], "c": [], "div": []})
        alvo[tipo].append(cod)
        if (linha in portal) != (linha in receita):
            alvo["div"].append(cod)
    return r


def _identidade(t: dict) -> str:
    conteudo = {k: t[k] for k in ("servicos", "nbs", "classes", "relacoes")}
    return _resumo(json.dumps(conteudo, sort_keys=True).encode())[:12]


def _conferir_tamanho(nova: dict, atual: dict | None) -> None:
    """Uma tabela que encolheu muito é sinal de mudança de formato, não de mudança de regra."""
    minimos = {"servicos": 200, "nbs": 500, "classes": 30, "relacoes": 100}
    for k, minimo in minimos.items():
        if len(nova[k]) < max(minimo, 0.7 * len(atual[k]) if atual else 0):
            raise ErroTabela(f"A tabela oficial veio incompleta ({k}: {len(nova[k])})")


def montar(atual: dict | None = None, hoje: dt.date | None = None) -> dict:
    """Baixa as fontes e devolve a tabela do dia. Só relê o que mudou desde `atual`."""
    hoje = hoje or dt.datetime.now(FUSO_BRASILIA).date()
    fontes, brutos = {}, {}
    for chave, pasta, nome in (("anexo_viii", "rtc", r"anexo_?viii"), ("anexo_b", "documentacao-atual", r"anexo[-_]b.*nbs")):
        fonte = _mais_novo(pasta, nome)
        brutos[chave] = _baixar(fonte["url"] + "/@@download/file")
        fontes[chave] = {**fonte, "resumo": _resumo(brutos[chave])}
    fontes["receita"] = _versao_receita(_baixar(RECEITA_VERSAO))

    antes = (atual or {}).get("fontes", {})
    virada = (atual or {}).get("proxima_virada")
    if atual and fontes == antes and not (virada and hoje.isoformat() >= virada):
        return atual
    if atual and fontes["receita"] == antes.get("receita") and not (virada and hoje.isoformat() >= virada):
        receita = {"classes": atual["classes"], "linhas": atual["linhas_receita"], "proxima_virada": virada}
    else:
        receita = ler_receita(_baixar(RECEITA_BASE), hoje)
    servicos, nbs = ler_anexo_b(brutos["anexo_b"])
    nova = {
        "fontes": fontes, "servicos": servicos, "nbs": nbs, "classes": receita["classes"],
        "relacoes": _juntar(ler_anexo_viii(brutos["anexo_viii"]), {tuple(x) for x in receita["linhas"]}, receita["classes"]),
        "linhas_receita": [list(x) for x in receita["linhas"]], "proxima_virada": receita["proxima_virada"],
        "gerada_em": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
    }
    _conferir_tamanho(nova, atual)
    nova["identidade"] = _identidade(nova)
    return nova


# ------------------------------------------------------------------ tabela em uso
_memoria: dict = {}
_trava = threading.Lock()


def embutida() -> dict:
    if "embutida" not in _memoria:
        _memoria["embutida"] = json.loads(gzip.decompress(EMBUTIDA.read_bytes()))
    return _memoria["embutida"]


def _linhas(t: dict) -> set[str]:
    return {f"{item}|{nbs}|{tipo}|{cod}" for item, por_nbs in t["relacoes"].items()
            for nbs, x in por_nbs.items() for tipo in "ic" for cod in x[tipo]}


def _ativar(r: m.TabelaCodigos, nova: dict) -> None:
    """Passa a usar `nova` e anota o que saiu da correlação, para avisar os serviços afetados."""
    antiga = json.loads(r.dados) if r.dados else None
    if antiga and antiga["identidade"] != nova["identidade"]:
        antes, depois = _linhas(antiga), _linhas(nova)
        agora = m.agora()
        r.removidas = {k: v for k, v in {**(r.removidas or {}), **dict.fromkeys(antes - depois, agora.isoformat())}.items()
                       if k not in depois}
        r.mudou_em = agora
        log.info("tabela de códigos mudou: %s linhas novas, %s retiradas", len(depois - antes), len(antes - depois))
    r.dados = json.dumps(nova, separators=(",", ":"), ensure_ascii=False)
    r.identidade = nova["identidade"]


def registro(db: Session) -> m.TabelaCodigos:
    """A linha com a tabela em uso; começa pela cópia embutida, ou passa para ela quando o programa traz uma mais nova."""
    r = db.get(m.TabelaCodigos, 1)
    if r and _memoria.get("semeada"):
        return r
    with _trava:
        r = db.get(m.TabelaCodigos, 1, populate_existing=True)
        if r is None:
            r = m.TabelaCodigos(id=1, removidas={})
            db.add(r)
        if not r.dados or embutida()["gerada_em"] > json.loads(r.dados)["gerada_em"]:
            _ativar(r, embutida())
            db.commit()
        _memoria["semeada"] = True
    return r


def tabela(db: Session) -> dict:
    r = registro(db)
    if _memoria.get("identidade") != r.identidade:
        _memoria.update(tabela=json.loads(r.dados), identidade=r.identidade)
    return _memoria["tabela"]


def _utc(d: dt.datetime | None) -> dt.datetime | None:
    return d if d is None or d.tzinfo else d.replace(tzinfo=dt.timezone.utc)


def atualizar(db: Session) -> bool:
    """Confere as fontes agora. Devolve se deu certo; se não deu, a tabela em uso continua valendo."""
    r = registro(db)
    r.tentado_em = m.agora()
    db.commit()       # não segura o banco enquanto baixa
    try:
        nova = montar(json.loads(r.dados))
        _ativar(r, nova)
        r.conferido_em, r.erro = m.agora(), None
    except Exception as ex:
        log.warning("conferência das tabelas de códigos falhou: %s", ex)
        r.erro = str(ex)[:300] if isinstance(ex, ErroTabela) else f"Erro inesperado ({type(ex).__name__})"
    db.commit()
    return r.erro is None


def conferir_se_preciso(db: Session) -> None:
    """Uma conferência por dia (de Brasília); se falhar, tenta de novo a cada hora."""
    if config.simular_sefin or not config.conferir_codigos:
        return
    r = registro(db)
    agora = m.agora()
    feito = _utc(r.conferido_em)
    if feito and feito.astimezone(FUSO_BRASILIA).date() == agora.astimezone(FUSO_BRASILIA).date():
        return
    if r.tentado_em and agora - _utc(r.tentado_em) < TENTAR_DE_NOVO:
        return
    atualizar(db)


# ------------------------------------------------------------------ consultas das telas
def situacao(db: Session) -> dict:
    r = registro(db)
    fontes = tabela(db)["fontes"]
    return {"fontes": {k: {c: v.get(c) for c in ("versao", "publicado", "url")} for k, v in fontes.items()},
            "conferido_em": _utc(r.conferido_em).isoformat() if r.conferido_em else None,
            "falhou": bool(r.erro)}


def _do_servico(t: dict, cod_trib_nac: str) -> dict:
    return t["relacoes"].get(cod_trib_nac) or t["relacoes"].get((cod_trib_nac or "")[:4]) or {}


def relacao(db: Session, cod_trib_nac: str) -> list[dict]:
    """Os NBS da tabela oficial para o código de tributação, com os cClassTrib e cIndOp de cada um."""
    return [{"nbs": nbs, "classes": x["c"], "indops": x["i"], "divergentes": x["div"]}
            for nbs, x in _do_servico(tabela(db), cod_trib_nac).items()]


def avisos(db: Session, s: m.Servico, desde: dt.datetime | None = None) -> list[str]:
    """O que o contador deve rever neste serviço depois de uma mudança nas tabelas oficiais (posterior a `desde`)."""
    t, r = tabela(db), registro(db)
    saida = []
    if s.cod_trib_nac not in t["servicos"]:
        saida.append(f"O código de tributação {s.cod_trib_nac} não está na lista nacional em vigor.")
    if s.cod_nbs and s.cod_nbs not in t["nbs"]:
        saida.append(f"O NBS {s.cod_nbs} não está na lista oficial, e o portal recusa a nota (E0316).")
    if s.ibscbs_c_class_trib and s.ibscbs_c_class_trib not in t["classes"]:
        saida.append(f"O cClassTrib {s.ibscbs_c_class_trib} não está entre os aceitos em nota de serviço, e o portal "
                     "recusa a nota (E0958).")
    visto = _utc(desde or s.codigos_conferidos_em)
    for tipo, nome, cod in (("c", "cClassTrib", s.ibscbs_c_class_trib), ("i", "indicador de operação", s.ibscbs_c_ind_op)):
        saiu = next((q for item in (s.cod_trib_nac, s.cod_trib_nac[:4])
                     if (q := (r.removidas or {}).get(f"{item}|{s.cod_nbs}|{tipo}|{cod}"))), None)
        quando = dt.datetime.fromisoformat(saiu) if saiu else None
        if quando and (visto is None or visto < quando) and cod in (t["classes"] if tipo == "c" else CODIGOS_CINDOP):
            saida.append(f"O {nome} {cod} saiu da tabela oficial para este serviço e NBS "
                         f"(mudança vista em {quando.astimezone(FUSO_BRASILIA):%d/%m/%Y}).")
    return saida
