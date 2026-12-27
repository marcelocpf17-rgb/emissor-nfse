"""
Histórico de antes do Drux: a planilha de controle da empresa e o extrato do banco em OFX. Só para o usuário master.

- `montar` cruza as duas fontes e diz o que seria gravado; `gravar` refaz a mesma conta e grava tudo ou nada.
- A linha do extrato confirma a venda, e o que vale como recebido é a data e o valor do banco. Uma linha que pagou várias
  vendas é dividida em partes que somam o mesmo valor. O que não é reconhecido espera em "Extrato", como sempre.
- Nada dispara nota: a venda entra como "eu emito". A que tem nota na planilha guarda o número dela (`nota_externa`). A que
  não tem entra sem a data do serviço, que só a pessoa sabe.
- As notas do Portal Nacional são só lidas, para conferir os números e completar o endereço dos clientes.
- Cada importação é um lote e pode ser desfeita, enquanto nada novo depender dela.
"""
from __future__ import annotations

import datetime as dt
import io
import re
import secrets
import zipfile
from collections import Counter, defaultdict
from decimal import Decimal
from itertools import combinations

from sqlalchemy import func, select

from . import banco as B
from . import emissao as E
from . import financeiro as F
from . import models as m
from . import operacoes as O
from .motor.danfse import municipios
from .pedidos import LIMITE_ABERTO, LIMITE_ARQUIVO, LIMITE_LINHAS, _data, _documento, _nome, _texto, _valor
from .pendencias import hoje

COLUNAS = {"cliente": "cliente", "documento": "cnpj/cpf", "modelo": "modelo", "valor": "valor", "recebido": "recebimento",
           "forma": "forma de pagamento", "nota": "no e data nfs"}
IGNORAR, DEPOIS = "ignorar", "depois"       # o que fazer com uma saída, além de lançar numa categoria
ENCARGOS = Decimal("1.06")                  # boleto pago com atraso entra com multa e juros
MESMA_VENDA = 45                            # dias entre a linha da planilha e uma venda do Drux que pode ser a mesma
LOTES_POR_VEZ = 15                          # leitura do portal em partes, para a tela não ficar sem resposta


def exigir_master(ctx: O.Contexto):
    if not O.master(ctx.db, ctx.usuario):
        raise O.ErroPermissao(["A importação do histórico ainda não está disponível."])
    O.exigir(ctx, "vender")
    O.exigir(ctx, "financeiro")


# ------------------------------------------------------------------ arquivos
def ler_planilha(dados: bytes) -> list[dict]:
    import openpyxl
    try:
        if len(dados) > LIMITE_ARQUIVO:
            raise ValueError
        with zipfile.ZipFile(io.BytesIO(dados)) as z:
            if sum(i.file_size for i in z.infolist()) > LIMITE_ABERTO:
                raise ValueError
        aba = openpyxl.load_workbook(io.BytesIO(dados), data_only=True).worksheets[0]
    except Exception as ex:
        raise E.ErroEmissao(["Não consegui abrir a planilha. Ela precisa ser um arquivo do Excel (.xlsx) de até 5 MB."]) from ex
    onde, saida = None, []
    for n, linha in enumerate(aba.iter_rows(values_only=True), 1):
        if onde is None:
            nomes = [_nome(c) for c in linha]
            if "cliente" in nomes and "recebimento" in nomes:
                faltam = [t for t in COLUNAS.values() if t not in nomes]
                if faltam:
                    raise E.ErroEmissao([f"Não encontrei na planilha a coluna: {', '.join(faltam)}."])
                onde = {c: nomes.index(t) for c, t in COLUNAS.items()}
            continue
        x = {c: linha[i] for c, i in onde.items()}
        if not _texto(x["cliente"]):
            continue
        if len(saida) >= LIMITE_LINHAS:
            raise E.ErroEmissao([f"A planilha tem mais de {LIMITE_LINHAS} linhas."])
        d = _data(x["recebido"])
        nota = re.match(r"\s*(\d{1,15})\s*-\s*(\d{2}/\d{2}/\d{4})", str(x["nota"] or ""))
        saida.append({"linha": n, "cliente": _texto(x["cliente"])[:200], "documento": _documento(x["documento"]),
                      "modelo": _texto(x["modelo"]) or "Sem modelo", "valor": _valor(x["valor"]),
                      "recebido": d if d and 2000 <= d.year and d <= hoje() else None,
                      "cortesia": "cortesia" in _nome(x["recebido"]) + _nome(x["nota"]), "forma": _nome(x["forma"]),
                      "nota": nota[1].lstrip("0") if nota else None, "nota_em": _data(nota[2]) if nota else None})
    if not saida:
        raise E.ErroEmissao(["Não encontrei vendas na planilha. Ela precisa ter as colunas Cliente e Recebimento."])
    return saida


def ler_ofx(dados: bytes) -> list[dict]:
    if len(dados) > LIMITE_ARQUIVO or b"<OFX>" not in dados.upper():
        raise E.ErroEmissao(["O extrato precisa ser o arquivo OFX do banco, de até 5 MB."])
    try:
        t = dados.decode("utf-8")       # o Inter declara outra codificação no cabeçalho, mas grava em UTF-8
    except UnicodeDecodeError:
        t = dados.decode("cp1252", "replace")
    saida = []
    for bloco in re.findall(r"<STMTTRN>(.*?)(?=</STMTTRN>|<STMTTRN>|</BANKTRANLIST>)", t, re.S | re.I):
        x = {k.upper(): v.strip() for k, v in re.findall(r"<(\w+)>([^<\r\n]*)", bloco)}
        try:
            valor = Decimal(x["TRNAMT"].replace(",", ".")).quantize(F.ZERO)
            data = dt.datetime.strptime(x["DTPOSTED"][:8], "%Y%m%d").date()
            id_ = x["FITID"]
        except (KeyError, ArithmeticError, ValueError) as ex:
            raise E.ErroEmissao(["Um lançamento do extrato está sem data, valor ou identificação."]) from ex
        if not valor or not id_:
            continue
        titulo, _, resto = x.get("MEMO", "").partition(":")
        resto = resto.strip().strip('"')
        saida.append({"id": f"ofx:{x.get('CHECKNUM', '')}:{id_}"[:110], "data": data, "entrada": valor > 0, "valor": abs(valor),
                      "titulo": titulo.strip()[:200] or "Movimentação", "descricao": resto[:300] or None,
                      "pessoa": (x.get("NAME") or "")[:200] or None})
    if not saida:
        raise E.ErroEmissao(["O extrato não tem lançamentos."])
    if len({x["id"] for x in saida}) != len(saida):
        raise E.ErroEmissao(["O extrato tem lançamentos com a mesma identificação. Baixe o arquivo de novo no banco."])
    return sorted(saida, key=lambda x: (x["data"], x["id"]))


# ------------------------------------------------------------------ Portal Nacional
def _ler_nota(xml: bytes) -> dict | None:
    from lxml import etree
    from .numeracao import _parser
    try:
        raiz = etree.fromstring(xml, _parser())
    except etree.XMLSyntaxError:
        return None

    def t(caminho):
        r = raiz.xpath(".//" + "/".join(f"*[local-name()='{p}']" for p in caminho.split("/")))
        return (r[0].text or "").strip() or None if r else None
    dps, toma = "infDPS/", "infDPS/toma/"
    data = (t(dps + "dCompet") or t(dps + "dhEmi") or "")[:10]
    if not (t("infNFSe/nNFSe") and data and t(dps + "valores/vServPrest/vServ")):
        return None
    cod = t(toma + "end/endNac/cMun")
    cidade, uf = municipios().get(cod, (None, None))
    cliente = {"nome": (t(toma + "xNome") or "")[:200] or None, "cod_municipio": cod, "cidade": cidade, "uf": uf,
               "cep": t(toma + "end/endNac/CEP"), "logradouro": t(toma + "end/xLgr"), "numero": t(toma + "end/nro"),
               "complemento": t(toma + "end/xCpl"), "bairro": t(toma + "end/xBairro"),
               "email": (t(toma + "email") or "").lower() or None, "fone": t(toma + "fone")}
    return {"prestador": t(dps + "prest/CNPJ"), "numero": t("infNFSe/nNFSe").lstrip("0"), "data": dt.date.fromisoformat(data),
            "documento": t(toma + "CNPJ") or t(toma + "CPF"), "valor": Decimal(t(dps + "valores/vServPrest/vServ")),
            "da_prefeitura": t("infNFSe/ambGer") == "1", "cliente": {k: v for k, v in cliente.items() if v}}


def buscar_notas(ctx: O.Contexto, nsu: int) -> dict:
    """Lê do portal de produção as notas que a empresa emitiu, a partir do documento `nsu`. É só consulta."""
    exigir_master(ctx)
    db, e, P = ctx.db, ctx.empresa, m.NotaPortal
    chaves = {p.chave: p for p in db.scalars(select(P).where(P.empresa_id == e.id))}
    fim = False
    try:
        with E.abrir_certificado(db, e) as cert:
            adn = E.criar_adn("producao", cert)
            for _ in range(LOTES_POR_VEZ):
                docs, fim = adn.lote(nsu, e.cnpj)
                if fim:
                    break
                antes = nsu
                for d in docs:
                    nsu = max(nsu, d["nsu"])
                    if not d["xml"]:
                        continue
                    if "EVENTO" in d["tipo"].upper():
                        # 101101 = cancelamento, 105102 = cancelamento por substituição, 105104 e 305101 = pela prefeitura
                        if re.search(rb"<(\w+:)?e(101101|105102|105104|305101)\b", d["xml"]):
                            alvo = re.search(rb"<(?:\w+:)?chNFSe>\s*(\w+)", d["xml"])
                            p = chaves.get(alvo[1].decode()) if alvo else None
                            if p:
                                p.cancelada = True
                        continue
                    x = _ler_nota(d["xml"])
                    if not x or x.pop("prestador") != e.cnpj or not d["chave"] or d["chave"] in chaves:
                        continue
                    p = chaves[d["chave"]] = P(empresa_id=e.id, chave=d["chave"], **x)
                    db.add(p)
                if nsu == antes:
                    fim = True
                    break
    except E.ErroEmissao:
        raise
    except Exception as ex:
        db.rollback()
        B.log.warning("notas do portal não lidas (empresa %s)", e.id, exc_info=True)
        raise E.ErroEmissao(["O Portal Nacional não devolveu a lista de notas agora. Tente de novo em alguns minutos, ou "
                             "continue sem ela: os números da planilha entram sem essa conferência."]) from ex
    db.commit()
    return {"nsu": nsu, "terminou": fim, "notas": len(chaves), "da_prefeitura": sum(p.da_prefeitura for p in chaves.values())}


# ------------------------------------------------------------------ cruzamento
def _palavras(*textos) -> set[str]:
    return {p for t in textos for p in re.sub(r"[^a-z ]", " ", _nome(t)).split() if len(p) > 2}


def _parecidos(x: dict, t: dict) -> bool:
    a, b = _palavras(x["cliente"]), _palavras(t["pessoa"], t["descricao"])
    # o banco corta os nomes compridos, então vale a parte que aparece
    return bool(a and b) and len(a & b) >= min(2, len(a), len(b)) and len(a & b) / min(len(a), len(b)) >= 0.6


def _cruzar(vendas: list[dict], entradas: list[dict]):
    """
    Preenche em cada venda `mov` (a linha do extrato que a pagou) e `como`: "nome", "juntas" (várias num pagamento só) ou
    "valor" (mesmo dia e valor, pago por outra pessoa). Do indício mais forte para o mais fraco.
    """
    livres = {t["id"]: t for t in entradas}

    def dias(x, t):
        return abs((t["data"] - x["dia"]).days)

    def ligar(xs, t, como):
        for x in xs:
            x["mov"], x["como"] = t["id"], como
        del livres[t["id"]]

    def um_a_um(limite, como, serve):
        pares = sorted(((dias(x, t), x["linha"], t["id"], x, t) for x in vendas if not x["mov"] and x["dia"]
                        for t in livres.values() if dias(x, t) <= limite and serve(x, t)), key=lambda p: p[:3])
        for _, _, _, x, t in pares:
            if not x["mov"] and t["id"] in livres:
                ligar([x], t, como)

    def igual(x, t):
        return x["valor"] == t["valor"]

    def com_encargos(x, t):
        return x["valor"] <= t["valor"] <= x["valor"] * ENCARGOS

    um_a_um(5, "nome", lambda x, t: igual(x, t) and _parecidos(x, t))
    um_a_um(5, "nome", lambda x, t: com_encargos(x, t) and _parecidos(x, t))
    for t in list(livres.values()):
        perto = [x for x in vendas if not x["mov"] and x["dia"] and dias(x, t) <= 3 and x["valor"] < t["valor"]][:40]
        grupo = next((g for n in (2, 3) for g in combinations(perto, n)
                      if sum(x["valor"] for x in g) <= t["valor"] <= sum(x["valor"] for x in g) * ENCARGOS
                      and any(_parecidos(x, t) for x in g)
                      # os outros do grupo precisam de algo em comum: o nome, a mesma nota ou o sobrenome
                      and all(_parecidos(x, t) or any(y is not x and (x["nota"] and x["nota"] == y["nota"] or
                              x["documento"] == y["documento"] or _palavras(x["cliente"]) & _palavras(y["cliente"]))
                              for y in g) for x in g)), None)
        if grupo:
            ligar(grupo, t, "juntas")
    um_a_um(15, "nome", lambda x, t: com_encargos(x, t) and _parecidos(x, t))
    # sem data na planilha: só com o nome de quem pagou, antes de alguém levar a linha só pelo valor
    for x in vendas:
        if not x["dia"]:
            t = next((t for t in livres.values() if com_encargos(x, t) and _parecidos(x, t)), None)
            if t:
                x["dia"] = t["data"]
                x["avisos"].append("A planilha não tem a data de recebimento, e o extrato tem este pagamento em nome do cliente. "
                                   "Desmarque se for uma renovação que ainda não aconteceu.")
                ligar([x], t, "nome")
    um_a_um(1, "valor", lambda x, t: igual(x, t) and ("boleto" in _nome(t["titulo"])) == (x["forma"] == "boleto"))
    um_a_um(1, "valor", lambda x, t: com_encargos(x, t) and x["forma"] in ("boleto", "pix"))


def _sugestao_saida(texto: str) -> str:
    n = _nome(texto)
    for trechos, acao in ((("safe2pay",), "Recarga de certificados digitais"),
                          (("receita federal", "sefaz"), "Impostos e taxas"), (("cdb", "aplicacao", "resgate"), IGNORAR)):
        if any(t in n for t in trechos):
            return acao
    return DEPOIS


def _servico_sugerido(modelo: str, servicos: list[m.Servico]) -> int | None:
    n = _nome(modelo)
    tipo = "cnpj" if "pj" in n else "cpf" if "pf" in n else None
    midia = "a3" if "a3" in n else "a1" if "a1" in n else n.split(" ")[0]
    exatos = [s for s in servicos if _nome(s.nome) == n] or [
        s for s in servicos if tipo and tipo in _nome(s.nome).replace("-", "") and midia in _nome(s.nome)]
    return exatos[0].id if len(exatos) == 1 else None


def _servicos(ctx: O.Contexto) -> list[m.Servico]:
    return list(ctx.db.scalars(select(m.Servico).where(
        m.Servico.empresa_id == ctx.empresa.id, m.Servico.ativo.is_(True)).order_by(m.Servico.id)))


def montar(ctx: O.Contexto, planilha: bytes, extrato: bytes) -> dict:
    """Tudo o que a importação faria. Não grava nada."""
    exigir_master(ctx)
    db, e = ctx.db, ctx.empresa
    linhas, trans = ler_planilha(planilha), ler_ofx(extrato)
    for x in linhas:
        x.update(mov=None, como=None, avisos=[], dia=x["recebido"], nota_id=None, venda_id=None, situacao="novo")
        if x["cortesia"] or not x["valor"]:
            x["situacao"] = "cortesia"
        elif len(x["documento"] or "") not in (11, 14):
            x["situacao"], x["avisos"] = "problema", ["CPF ou CNPJ incompleto."]
        elif not x["dia"] and x["nota_em"]:
            x["dia"] = x["nota_em"]
            x["avisos"].append("A data de recebimento da planilha não é válida, então vale a do extrato ou a da nota.")

    com_nota = {(x["documento"], x["valor"], x["recebido"]): x["linha"] for x in linhas if x["nota"] and x["situacao"] == "novo"}
    for x in linhas:
        outra = com_nota.get((x["documento"], x["valor"], x["recebido"]))
        if x["situacao"] == "novo" and not x["nota"] and x["recebido"] and outra:
            x["situacao"], x["avisos"] = "repetida", [f"Igual à linha {outra}, que tem nota."]

    # extrato: o que o Drux já tem não entra de novo
    M = m.Movimento
    con = B.conexao(db, e.id)
    ja = defaultdict(list)
    do_arquivo = {}
    for y in db.scalars(select(M).where(M.empresa_id == e.id).order_by(M.id)):
        if y.importacao:
            do_arquivo.setdefault(y.id_transacao.split("#")[0], y)
        else:
            ja[(y.data, y.entrada, y.valor)].append(y)
    for t in trans:
        t["existente"] = do_arquivo.get(t["id"]) or next(iter(ja[(t["data"], t["entrada"], t["valor"])][:1]), None)
        if t["existente"] and t["id"] not in do_arquivo:
            ja[(t["data"], t["entrada"], t["valor"])].pop(0)
        # deste dia em diante quem traz o extrato é a conexão com o Inter
        t["da_conexao"] = bool(not t["existente"] and con and t["data"] >= con.extrato_desde)

    candidatas = [x for x in linhas if x["situacao"] == "novo"]
    _cruzar(candidatas, [t for t in trans if t["entrada"]])
    por_id = {t["id"]: t for t in trans}

    # vendas que o Drux já tem
    V, N = m.Venda, m.Nota
    vendas = defaultdict(list)
    for doc, v in db.execute(select(m.Cliente.documento, V).join(V.cliente).where(
            V.empresa_id == e.id, V.cancelada_em.is_(None), V.excluida_em.is_(None)).order_by(V.id)):
        vendas[doc].append(v)
    notas = {n.numero_nfse: n for n in db.scalars(select(N).where(
        N.empresa_id == e.id, N.ambiente == "producao", N.situacao == "autorizada", N.numero_nfse.is_not(None)))}

    def mesma(x, v):
        if x["nota"] and v.nota_externa:
            return v.nota_externa == x["nota"] and v.valor == x["valor"]
        if not x["dia"]:
            return abs((hoje() - v.data).days) <= MESMA_VENDA
        return v.valor == x["valor"] and min(abs((d - x["dia"]).days) for d in (v.data, v.vencimento, v.recebido_em) if d) <= MESMA_VENDA
    for x in candidatas:
        n = notas.get(x["nota"]) if x["nota"] else None
        # o número se repete entre a prefeitura e o portal: a data decide
        n = n if n and x["nota_em"] and abs((n.competencia - x["nota_em"]).days) <= 31 else None
        dela = [v for v in vendas[x["documento"]] if v.id == n.venda_id] if n and n.venda_id else []
        v = next(iter(dela), None) or next((v for v in vendas[x["documento"]] if mesma(x, v)), None)
        if v:
            vendas[x["documento"]].remove(v)
            x["situacao"], x["venda_id"] = "existente", v.id
        elif not x["dia"]:
            x["situacao"] = "sem_data"
        elif n and not n.venda_id and n.cliente.documento == x["documento"]:
            x["nota_id"] = n.id
    usadas = {x["nota_id"] for x in candidatas if x["nota_id"]}
    for n_id in usadas:             # uma nota do Drux só pode ser ligada a uma venda
        for x in [y for y in candidatas if y["nota_id"] == n_id][1:]:
            x["nota_id"] = None

    # notas da planilha contra o Portal Nacional
    P = m.NotaPortal
    portal = defaultdict(list)
    for p in db.scalars(select(P).where(P.empresa_id == e.id).order_by(P.data)):
        portal[p.numero].append(p)
    juntas = Counter(x["nota"] for x in candidatas if x["nota"])
    citadas, achadas, conferidas = {x["nota"] for x in linhas if x["nota"]}, set(), 0
    for x in candidatas:
        x["no_portal"] = None
        if not x["nota"] or not portal:
            continue
        ps = [p for p in portal[x["nota"]] if not x["nota_em"] or abs((p.data - x["nota_em"]).days) <= 62]
        p = next((p for p in ps if p.documento == x["documento"]), None) or next(iter(ps), None)
        x["no_portal"] = bool(p)
        if x["situacao"] != "novo":
            continue
        conferidas += 1
        if not p:
            x["avisos"].append(f"A nota nº {x['nota']} não apareceu no Portal Nacional.")
            continue
        achadas.add(p.id)
        x["portal"] = p
        if p.cancelada:
            x["avisos"].append(f"A nota nº {x['nota']} está cancelada no portal, então a venda entra sem nota.")
            x["nota"] = x["nota_em"] = x["nota_id"] = None
        elif p.documento != x["documento"]:
            x["avisos"].append(f"No portal, a nota nº {x['nota']} está em nome de {p.cliente.get('nome') or 'outro cliente'}.")
        elif p.valor != x["valor"] and juntas[x["nota"]] == 1:
            x["avisos"].append(f"No portal, a nota nº {x['nota']} é de {p.valor} e a venda, de {x['valor']}.")
    for x in candidatas:            # sem nota na planilha, mas com uma no portal para o mesmo cliente e valor
        if x["situacao"] == "novo" and not x["nota"]:
            p = next((p for ps in portal.values() for p in ps if p.documento == x["documento"] and p.valor == x["valor"]
                      and not p.cancelada and p.id not in achadas and p.numero not in citadas and abs((p.data - x["dia"]).days) <= 60), None)
            if p:
                achadas.add(p.id)
                x.update(nota=p.numero, nota_em=p.data, portal=p, no_portal=True)
                x["avisos"].append(f"A planilha está sem nota, e o portal tem a nº {p.numero} para este cliente e valor.")

    for x in candidatas:
        if x["situacao"] != "novo":
            x["mov"] = x["como"] = None
            continue
        t = por_id.get(x["mov"])
        if t and t["existente"] and (t["existente"].venda_id or t["existente"].lancamento_id or t["existente"].ignorado):
            x["avisos"].append("O pagamento desta venda já está ligado a outro registro no extrato do Drux.")
            x["mov"] = x["como"] = None
        elif t and t["da_conexao"]:
            x["avisos"].append("O pagamento é do período da conexão com o Inter e ainda não chegou por ela.")
            x["mov"] = x["como"] = None
        elif not t and x["forma"] in ("boleto", "pix"):
            x["avisos"].append("Não achei este pagamento no extrato. Entra com a data e o valor da planilha.")
    return {"linhas": linhas, "trans": trans, "portal": sum(map(len, portal.values())), "conferidas": conferidas}


def _recebido(x: dict, partes: dict) -> tuple[dt.date, Decimal]:
    return partes.get(x["linha"]) or (x["dia"], x["valor"])


def _dividir(novas: list[dict], trans: list[dict]) -> tuple[dict, dict]:
    """Quanto de cada linha do extrato cabe a cada venda. Os encargos ficam com a primeira."""
    por_mov, por_id, partes = defaultdict(list), {t["id"]: t for t in trans}, {}
    for x in novas:
        if x["mov"]:
            por_mov[x["mov"]].append(x)
    for id_, xs in por_mov.items():
        t = por_id[id_]
        sobra = t["valor"] - sum(x["valor"] for x in xs)
        for i, x in enumerate(xs):
            partes[x["linha"]] = (t["data"], x["valor"] + (F.ZERO if i else sobra))
    return por_mov, partes


def saida(ctx: O.Contexto, p: dict) -> dict:
    linhas, trans = p["linhas"], p["trans"]
    novas = [x for x in linhas if x["situacao"] == "novo"]
    por_mov, partes = _dividir(novas, trans)
    entram = [t for t in trans if not t["existente"] and not t["da_conexao"]]
    meses = defaultdict(lambda: {"vendas": F.ZERO, "quantidade": 0, "entrou": F.ZERO, "saiu": F.ZERO})
    for x in novas:
        d, v = _recebido(x, partes)
        meses[f"{d:%Y-%m}"]["vendas"] += v
        meses[f"{d:%Y-%m}"]["quantidade"] += 1
    for t in trans:
        meses[f"{t['data']:%Y-%m}"]["entrou" if t["entrada"] else "saiu"] += t["valor"]
    grupos = {}
    for t in entram:
        if not t["entrada"]:
            nome = t["pessoa"] or t["titulo"]
            g = grupos.setdefault(nome, {"nome": nome, "quantidade": 0, "total": F.ZERO, "sugestao": _sugestao_saida(f"{nome} {t['titulo']}")})
            g["quantidade"] += 1
            g["total"] += t["valor"]
    servicos = _servicos(ctx)
    modelos = Counter(x["modelo"] for x in novas)
    livres = [t for t in entram if t["entrada"] and t["id"] not in por_mov]
    por_id = {t["id"]: t for t in trans}

    def linha(x):
        t = por_id.get(x["mov"])
        d, v = _recebido(x, partes) if x["dia"] and x["valor"] else (None, x["valor"])
        return {"linha": x["linha"], "situacao": x["situacao"], "cliente": x["cliente"], "documento": x["documento"],
                "modelo": x["modelo"], "valor": F.texto(x["valor"]), "recebido_em": d.isoformat() if d else None, "valor_recebido": F.texto(v),
                "nota": x["nota"], "nota_em": x["nota_em"].isoformat() if x["nota_em"] else None, "no_portal": x.get("no_portal"),
                "como": x["como"], "pagador": (t["pessoa"] or t["titulo"]) if t else None, "avisos": x["avisos"], "venda_id": x["venda_id"]}
    return {
        "linhas": [linha(x) for x in linhas],
        "meses": [{"mes": k, "quantidade": v["quantidade"], **{c: str(v[c]) for c in ("vendas", "entrou", "saiu")}} for k, v in sorted(meses.items())],
        "modelos": [{"modelo": k, "quantidade": n, "servico_id": _servico_sugerido(k, servicos)} for k, n in modelos.most_common()],
        "saidas": [g | {"total": str(g["total"])} for g in sorted(grupos.values(), key=lambda g: -g["total"])],
        "entradas_livres": [{"data": t["data"].isoformat(), "valor": str(t["valor"]), "pessoa": t["pessoa"] or t["titulo"]} for t in livres],
        "extrato": {"total": len(trans), "novos": len(entram), "ja_no_drux": sum(bool(t["existente"]) for t in trans),
                    "da_conexao": sum(t["da_conexao"] for t in trans)},
        "portal": {"notas": p["portal"], "conferidas": p["conferidas"], "achadas": sum(bool(x.get("portal")) for x in novas)}}


# ------------------------------------------------------------------ gravação
def gravar(ctx: O.Contexto, planilha: bytes, extrato: bytes, servicos: dict[str, int], saidas: dict[str, str],
           fora: list[int]) -> dict:
    exigir_master(ctx)
    db, e = ctx.db, ctx.empresa
    with B._trava:
        p = montar(ctx, planilha, extrato)
        novas = [x for x in p["linhas"] if x["situacao"] == "novo" and x["linha"] not in fora]
        por_servico = {k: O._do_tenant(ctx, m.Servico, i) for k, i in servicos.items()}
        faltam = sorted({x["modelo"] for x in novas} - set(por_servico))
        if faltam:
            raise E.ErroEmissao([f"Escolha o serviço do modelo {', '.join(faltam)}."])
        entram = [t for t in p["trans"] if not t["existente"] and not t["da_conexao"]]
        if not novas and not entram:
            raise E.ErroEmissao(["Não há nada novo nestes arquivos."])
        lote = f"{hoje():%Y%m%d}-{secrets.token_hex(3)}"
        por_mov, partes = _dividir(novas, p["trans"])
        try:
            clientes = {c.documento: c for c in db.scalars(select(m.Cliente).where(
                m.Cliente.empresa_id == e.id, m.Cliente.ativo.is_(True), m.Cliente.documento.is_not(None)))}
            endereco = {}
            for x in p["linhas"]:
                n = x.get("portal")
                if n and n.documento == x["documento"]:
                    endereco[x["documento"]] = n.cliente
            vendas = {}
            for x in novas:
                c = clientes.get(x["documento"])
                if not c:
                    c = clientes[x["documento"]] = m.Cliente(empresa_id=e.id, documento=x["documento"], importacao=lote,
                                                             **({"nome": x["cliente"]} | endereco.get(x["documento"], {})))
                    db.add(c)
                    db.flush()
                s = por_servico[x["modelo"]]
                dia, valor = _recebido(x, partes)
                v = F.salvar_venda(ctx, {
                    "cliente_id": c.id, "servico_id": s.id, "descricao": s.descricao, "valor": x["valor"], "data": x["dia"],
                    "vencimento": x["dia"], "prestado_em": x["nota_em"] if x["nota"] else None, "nota_quando": "manual",
                    "observacao": f"Histórico importado da planilha: {x['modelo']}{', ' + x['forma'] if x['forma'] else ''}."}, gravar=False)
                v.recebido_em, v.valor_recebido, v.importacao = dia, valor, lote
                if x["nota_id"]:
                    db.get(m.Nota, x["nota_id"]).venda_id = _com_id(db, v)
                elif x["nota"]:
                    v.nota_externa, v.nota_externa_em = x["nota"], x["nota_em"]
                vendas[x["linha"]] = v
            db.flush()
            por_id = {t["id"]: t for t in p["trans"]}
            for id_, xs in por_mov.items():
                y = por_id[id_]["existente"]
                if y:           # já veio pela conexão: liga à primeira, e a baixa das outras fica registrada na venda
                    y.venda_id, y.deu_baixa = vendas[xs[0]["linha"]].id, True
            regras = db.scalars(select(m.RegraExtrato).where(m.RegraExtrato.empresa_id == e.id)).all()
            lancados = 0
            for t in entram:
                xs = por_mov.get(t["id"], [])
                base = {"empresa_id": e.id, "data": t["data"], "entrada": t["entrada"], "titulo": t["titulo"],
                        "descricao": t["descricao"], "pessoa": t["pessoa"], "importacao": lote}
                for i, x in enumerate(xs):
                    db.add(m.Movimento(**base, id_transacao=t["id"] + (f"#{i + 1}" if i else ""), valor=partes[x["linha"]][1],
                                       venda_id=vendas[x["linha"]].id, deu_baixa=True))
                if xs:
                    continue
                y = m.Movimento(**base, id_transacao=t["id"], valor=t["valor"])
                db.add(y)
                db.flush()
                B._aplicar_regras(db, y, regras)
                acao = DEPOIS if t["entrada"] else saidas.get(t["pessoa"] or t["titulo"], DEPOIS)
                if y.lancamento_id is None and acao == IGNORAR:
                    y.ignorado = True
                elif y.lancamento_id is None and acao != DEPOIS and not _digitado(db, y):
                    B._criar_lancamento(db, y, (t["pessoa"] or t["titulo"])[:200], acao, ctx.usuario.id)
                lancados += bool(y.lancamento_id)
            E.registrar(db, "historico_importado", e.id, ctx.usuario.id, ctx.ip, f"lote={lote} vendas={len(novas)} extrato={len(entram)}")
            db.commit()
        except E.ErroEmissao as ex:
            db.rollback()
            raise type(ex)(["Nada foi importado.", *ex.mensagens]) from ex
        except Exception:
            db.rollback()
            raise
    return {"lote": lote, "vendas": len(novas), "lancamentos": lancados, "extrato": len(entram),
            "a_identificar": db.scalar(select(func.count()).select_from(m.Movimento).where(
                m.Movimento.importacao == lote, *B._sem_identificacao()))}


def _com_id(db, v: m.Venda) -> int:
    db.flush()
    return v.id


def _digitado(db, x: m.Movimento) -> bool:
    """Já existe um lançamento parecido, feito à mão: a pessoa liga os dois no extrato, para não contar em dobro."""
    L, folga = m.Lancamento, dt.timedelta(days=5)
    ligados = select(m.Movimento.lancamento_id).where(m.Movimento.lancamento_id.is_not(None))
    return bool(db.scalar(select(L.id).where(
        L.empresa_id == x.empresa_id, L.tipo == ("receita" if x.entrada else "despesa"), L.valor == x.valor, L.id.not_in(ligados),
        L.pago_em.between(x.data - folga, x.data + folga)).limit(1)))


def lotes(ctx: O.Contexto) -> list[dict]:
    exigir_master(ctx)
    V, M = m.Venda, m.Movimento
    r = {}
    for modelo, chave in ((V, "vendas"), (M, "extrato")):
        for lote, n in ctx.db.execute(select(modelo.importacao, func.count()).where(
                modelo.empresa_id == ctx.empresa.id, modelo.importacao.is_not(None)).group_by(modelo.importacao)):
            r.setdefault(lote, {"lote": lote, "vendas": 0, "extrato": 0})[chave] = n
    return [r[k] for k in sorted(r, reverse=True)]


def desfazer(ctx: O.Contexto, lote: str):
    """Tira tudo o que o lote criou. Recusa se alguma venda já ganhou nota, boleto ou correção no Drux."""
    exigir_master(ctx)
    db, e, V, M, L = ctx.db, ctx.empresa, m.Venda, m.Movimento, m.Lancamento
    with B._trava:
        vendas = {v.id: v for v in db.scalars(select(V).where(V.empresa_id == e.id, V.importacao == lote))}
        movs = db.scalars(select(M).where(M.empresa_id == e.id, M.importacao == lote)).all()
        if not vendas and not movs:
            raise O.ErroNaoEncontrado(["Importação não encontrada."])
        notas = [n for n in db.scalars(select(m.Nota).where(m.Nota.empresa_id == e.id, m.Nota.venda_id.is_not(None))) if n.venda_id in vendas]
        presas = {n.venda_id for n in notas if E.utc(n.criado_em) > E.utc(vendas[n.venda_id].criado_em)}
        presas |= {i for i in db.scalars(select(m.Boleto.venda_id).where(m.Boleto.empresa_id == e.id)) if i in vendas}
        presas |= {i for i in db.scalars(select(V.corrige_id).where(V.empresa_id == e.id, V.corrige_id.is_not(None))) if i in vendas}
        if presas:
            raise E.ErroEmissao([f"{len(presas)} venda(s) deste histórico já têm nota, boleto ou correção feita no Drux, então a "
                                 "importação não pode mais ser desfeita de uma vez."])
        if any(x.venda_id and x.venda_id not in vendas for x in movs):
            raise E.ErroEmissao(["Há movimentos deste histórico ligados a outras vendas. Desvincule-os antes no extrato."])
        for n in notas:
            n.venda_id = None
        for x in db.scalars(select(M).where(M.empresa_id == e.id, M.importacao.is_(None), M.venda_id.is_not(None))):
            if x.venda_id in vendas:
                x.venda_id, x.deu_baixa = None, False
        lancados = [x.lancamento_id for x in movs if x.criou_lancamento]
        for x in movs:
            if x.lancamento_id and not x.criou_lancamento and x.deu_baixa:
                y = db.get(L, x.lancamento_id)
                y.pago_em, y.valor = None, x.valor_antes
            db.delete(x)
        db.flush()
        for i in lancados:
            db.delete(db.get(L, i))
        for v in vendas.values():
            db.delete(v)
        db.flush()
        for c in db.scalars(select(m.Cliente).where(m.Cliente.empresa_id == e.id, m.Cliente.importacao == lote)).all():
            if not db.scalar(select(V.id).where(V.cliente_id == c.id).limit(1)) and \
                    not db.scalar(select(m.Nota.id).where(m.Nota.cliente_id == c.id).limit(1)):
                db.delete(c)
        E.registrar(db, "historico_desfeito", e.id, ctx.usuario.id, ctx.ip, f"lote={lote} vendas={len(vendas)} extrato={len(movs)}")
        db.commit()
