"""
Importação do relatório de pedidos (Excel) do sistema de gestão de pedidos, que não tem conexão direta com o Drux.

- `ler` só interpreta a planilha: o arquivo não é guardado, e nada é gravado antes de a pessoa conferir.
- Do relatório valem o cliente, o CPF/CNPJ dele, o produto, o custo unitário e a data do pedido, que é a data da venda.
  Pagamento, vencimento, representante, vendedor e AVP não são usados: nenhuma venda entra recebida nem com o serviço
  prestado, e a nota espera a pessoa informar a data do serviço.
- A situação só serve para deixar de fora os pedidos cancelados.
- Produto sem serviço correspondente pode virar serviço novo, com a classificação tributária de um serviço que a pessoa
  escolhe (sugerida quando todos os serviços da empresa têm a mesma).
- "Recarga" é compra de crédito na plataforma (dinheiro que sai), e não venda.
- O custo de cada pedido vai para a venda, só para a margem (margem.py). A despesa é a recarga.
- O número do pedido evita repetição: importar de novo o mesmo relatório só traz o que é novo.
"""
from __future__ import annotations

import datetime as dt
import io
import re
import unicodedata
import zipfile
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation

from sqlalchemy import select

from . import emissao as E
from . import margem as G
from . import models as m
from . import operacoes as O
from .financeiro import salvar_venda, texto
from .pendencias import hoje

LIMITE_ARQUIVO = 5_000_000
LIMITE_ABERTO = 100_000_000         # o .xlsx é um zip: tamanho depois de aberto
LIMITE_LINHAS = 5000
PROXIMO = dt.timedelta(days=31)     # distância entre o pedido e uma nota ou venda que pode ser a mesma

# campo: nomes de coluna aceitos (sem acento, em minúsculas); a primeira coluna preenchida vale
COLUNAS = {
    "pedido": ("no pedido", "numero do pedido", "numero pedido", "pedido"),
    "cliente": ("cliente",),
    "documento": ("cliente - cpf/cnpj",),
    "email": ("cliente - email", "cliente - e-mail"),
    "fone": ("cliente - celular", "cliente - telefone residencial"),
    "protocolo": ("protocolo",),
    "produto": ("produto",),
    "custo": ("valor unitario compra",),
    "valor": ("valor total venda",),
    "status": ("status protocolo",),
    "status_pagamento": ("status pagamento",),
    "data": ("data pedido", "data do pedido"),
}
OBRIGATORIAS = {"pedido": "Nº Pedido", "cliente": "Cliente", "documento": "Cliente - CPF/CNPJ", "produto": "Produto",
                "data": "Data Pedido"}


def _nome(v) -> str:
    v = str(v or "").replace("º", "o").replace("°", "o")
    v = unicodedata.normalize("NFD", v).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", v).strip().lower()


def _texto(v) -> str | None:
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return re.sub(r"\s+", " ", str(v if v is not None else "")).strip() or None


def _documento(v) -> str | None:
    if isinstance(v, (int, float)):                 # o Excel tira os zeros da esquerda de um número
        d = str(int(v))
        return d.zfill(11 if len(d) <= 11 else 14)
    return re.sub(r"[^0-9A-Za-z]", "", str(v or "")).upper() or None


def _data(v) -> dt.date | None:
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    r = re.match(r"(\d{2})/(\d{2})/(\d{4})\b", str(v or "").strip())
    try:
        return dt.date(int(r[3]), int(r[2]), int(r[1])) if r else None
    except ValueError:
        return None


def _valor(v) -> Decimal | None:
    if v is None or isinstance(v, bool):
        return None
    t = str(v)
    if isinstance(v, str):
        t = re.sub(r"[^\d,.-]", "", t)
        if "," in t:
            t = t.replace(".", "").replace(",", ".")
    try:
        d = Decimal(t).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None
    return d if d > 0 else None


def ler(dados: bytes) -> list[dict]:
    """As linhas da planilha, com os campos que interessam ao Drux."""
    import openpyxl
    if len(dados) > LIMITE_ARQUIVO:
        raise E.ErroEmissao(["O arquivo é grande demais. Gere o relatório com um período menor."])
    try:
        with zipfile.ZipFile(io.BytesIO(dados)) as z:
            if sum(i.file_size for i in z.infolist()) > LIMITE_ABERTO:
                raise E.ErroEmissao(["O arquivo é grande demais. Gere o relatório com um período menor."])
        aba = openpyxl.load_workbook(io.BytesIO(dados), data_only=True).worksheets[0]
    except E.ErroEmissao:
        raise
    except Exception as ex:             # openpyxl levanta erros de vários tipos com arquivo estragado
        raise E.ErroEmissao(["Não consegui abrir o arquivo. Ele precisa ser uma planilha do Excel (.xlsx). Se for .xls, "
                             "abra no Excel e use Salvar como, escolhendo Pasta de Trabalho do Excel."]) from ex
    linhas = aba.iter_rows(values_only=True)
    cabecalho = [_nome(c) for c in next(linhas, ())]
    onde = {campo: [i for n in nomes for i, c in enumerate(cabecalho) if c == n] for campo, nomes in COLUNAS.items()}
    faltam = [t for campo, t in OBRIGATORIAS.items() if not onde[campo]]
    if faltam:
        raise E.ErroEmissao([f"Este arquivo não parece ser o relatório de pedidos. Não encontrei a coluna: {', '.join(faltam)}."])

    saida = []
    for linha in linhas:
        x = {campo: next((linha[i] for i in ix if linha[i] not in (None, "")), None) for campo, ix in onde.items()}
        if not any(x.values()):
            continue
        if len(saida) >= LIMITE_LINHAS:
            raise E.ErroEmissao([f"O relatório tem mais de {LIMITE_LINHAS} linhas. Gere com um período menor."])
        saida.append({
            **{c: _texto(x[c]) for c in ("pedido", "cliente", "protocolo", "produto", "status", "status_pagamento")},
            "data": _data(x["data"]),
            "email": (_texto(x["email"]) or "").lower() or None, "fone": re.sub(r"\D", "", str(x["fone"] or "")) or None,
            "documento": _documento(x["documento"]), "custo": _valor(x["custo"]), "valor": _valor(x["valor"])})
    if not saida:
        raise E.ErroEmissao(["O relatório está vazio."])
    return saida


def _cancelado(x: dict) -> bool:
    return any(_nome(x[c]).startswith("cancelad") for c in ("status", "status_pagamento"))


# o que muda de um serviço para outro da mesma empresa; o resto é classificação tributária
PROPRIOS = {"id", "empresa_id", "nome", "descricao", "valor_padrao", "custo", "codigos_conferidos_em", "ativo"}
FISCAIS = [c.name for c in m.Servico.__table__.columns if c.name not in PROPRIOS]


def _classificacao(s: m.Servico) -> tuple:
    return tuple(getattr(s, c) for c in FISCAIS)


def _servicos(ctx: O.Contexto) -> dict[int, m.Servico]:
    return {s.id: s for s in ctx.db.scalars(select(m.Servico).where(
        m.Servico.empresa_id == ctx.empresa.id, m.Servico.ativo.is_(True)).order_by(m.Servico.id))}


def _cadastrar_servico(ctx: O.Contexto, x: dict, modelo_id: int) -> m.Servico:
    """O serviço com o nome do produto: o que já existe ou um novo, com a classificação tributária do modelo."""
    modelo = O._do_tenant(ctx, m.Servico, modelo_id)
    igual = next((s for s in _servicos(ctx).values() if _nome(s.nome) == _nome(x["produto"][:120])), None)
    if igual:
        return igual
    s = m.Servico(empresa_id=ctx.empresa.id, nome=x["produto"][:120], descricao=x["produto"], valor_padrao=x["valor"],
                  custo=x["custo"], codigos_conferidos_em=modelo.codigos_conferidos_em, **{c: getattr(modelo, c) for c in FISCAIS})
    ctx.db.add(s)
    ctx.db.flush()
    return s


def _problema(x: dict) -> str | None:
    if not x["pedido"] or len(x["pedido"]) > 40:
        return "Sem número de pedido válido."
    if len(x["cliente"] or "") < 2:
        return "Sem nome do cliente."
    if len(x["documento"] or "") not in (11, 14):
        return "CPF ou CNPJ do cliente incompleto."
    if not x["produto"]:
        return "Sem produto."
    return None if x["data"] else "Sem data do pedido."


def _vendas_dos_pedidos(ctx: O.Contexto, pedidos) -> dict[str, m.Venda]:
    V, pedidos = m.Venda, sorted(pedidos)
    achadas = {}
    for i in range(0, len(pedidos), 500):
        achadas |= {v.numero_pedido: v for v in ctx.db.scalars(select(V).where(
            V.empresa_id == ctx.empresa.id, V.numero_pedido.in_(pedidos[i:i + 500]), V.excluida_em.is_(None))
            # com mais de uma venda no mesmo pedido, vale a que não está cancelada
            .order_by(V.cancelada_em.is_(None), V.id))}
    return achadas


def _talvez_repetidas(ctx: O.Contexto) -> dict[str, list[tuple[dt.date, str]]]:
    """Por CPF/CNPJ: vendas lançadas à mão sem número de pedido e notas emitidas fora das vendas."""
    V, N, C, e = m.Venda, m.Nota, m.Cliente, ctx.empresa
    r = defaultdict(list)
    for doc, d in ctx.db.execute(select(C.documento, V.data).join(V.cliente).where(
            V.empresa_id == e.id, V.numero_pedido.is_(None), V.cancelada_em.is_(None), V.excluida_em.is_(None))):
        r[doc].append((d, f"uma venda sem número de pedido, de {d:%d/%m/%Y}"))
    for doc, d, n in ctx.db.execute(select(C.documento, N.competencia, N.numero_nfse).join(N.cliente).where(
            N.empresa_id == e.id, N.ambiente == e.ambiente, N.situacao == "autorizada", N.venda_id.is_(None))):
        r[doc].append((d, f"a nota nº {n or '—'}, de {d:%d/%m/%Y}, ainda fora das vendas"))
    return r


def conferir(ctx: O.Contexto, linhas: list[dict]) -> dict:
    """O que a importação faria com cada linha. Não grava nada."""
    O.exigir(ctx, "vender")
    db, e = ctx.db, ctx.empresa
    existentes = _vendas_dos_pedidos(ctx, {x["pedido"] for x in linhas if x["pedido"]})
    repetidas = _talvez_repetidas(ctx)
    clientes = {c.documento: c for c in db.scalars(select(m.Cliente).where(
        m.Cliente.empresa_id == e.id, m.Cliente.ativo.is_(True), m.Cliente.documento.is_not(None)))}
    salvos = {p.produto: p for p in db.scalars(select(m.ProdutoPedido).where(m.ProdutoPedido.empresa_id == e.id))}
    servicos = _servicos(ctx)
    por_nome = {_nome(s.nome): s for s in servicos.values()}
    # serviço de onde copiar a classificação: só há sugestão quando todos têm a mesma
    modelo = next(iter(servicos.values())).id if len({_classificacao(s) for s in servicos.values()}) == 1 else None

    pedidos, produtos = [], Counter()
    recargas, total_recargas = 0, Decimal("0.00")
    for x in linhas:
        if _nome(x["produto"]).startswith("recarga"):
            if not _cancelado(x):
                recargas += 1
                total_recargas += x["valor"] or x["custo"] or 0
            continue
        v, aviso = existentes.get(x["pedido"]), None
        if v:
            situacao = "existente"
            if _cancelado(x) and not v.cancelada_em:
                aviso = "O pedido foi cancelado no relatório, mas a venda continua valendo no Drux. Confira a venda."
        elif _cancelado(x):
            situacao = "cancelado"
        elif aviso := _problema(x):
            situacao = "problema"
        else:
            situacao = "novo"
            produtos[x["produto"][:200]] += 1
            parecida = next((t for d, t in repetidas.get(x["documento"], ()) if abs(d - x["data"]) <= PROXIMO), None)
            if x["documento"] == e.cnpj:
                aviso = "O cliente deste pedido é a sua própria empresa. Uso próprio não é venda."
            elif parecida:
                aviso = f"Este cliente já tem {parecida}. Confira se não é o mesmo pedido."
        c = clientes.get(x["documento"])
        pedidos.append({
            "pedido": x["pedido"], "situacao": situacao, "aviso": aviso, "venda_id": v.id if v else None,
            "cliente": c.nome if c else x["cliente"], "documento": x["documento"], "cliente_id": c.id if c else None,
            "email": x["email"], "fone": x["fone"], "protocolo": x["protocolo"], "produto": (x["produto"] or "")[:200],
            "custo": str(x["custo"]) if x["custo"] else None, "minimo": texto(G.minimo(e, x["custo"])),
            "valor": str(x["valor"]) if x["valor"] else None,
            "data": x["data"].isoformat() if x["data"] else None})

    def sugestao(produto):
        p = salvos.get(produto)
        s = servicos.get(p.servico_id) if p else None
        s = s or por_nome.get(_nome(produto))
        valor = p.valor if p else s.valor_padrao if s else None
        return {"produto": produto, "quantidade": produtos[produto], "servico_id": s.id if s else None,
                "valor": str(valor) if valor else None}
    return {"pedidos": pedidos, "produtos": [sugestao(p) for p in sorted(produtos)],
            "recargas": {"quantidade": recargas, "total": str(total_recargas)}, "margem_definida": e.margem_tipo is not None, "modelo_id": modelo}


def importar(ctx: O.Contexto, novos: list[dict], cadastrar: list[dict], nota_quando: str | None) -> dict:
    """
    Grava o que a pessoa conferiu, tudo ou nada. Pedido que já virou venda é pulado, então repetir o envio não duplica.
    `cadastrar`: produtos que viram serviço novo, cada um com o serviço de onde vem a classificação (`modelo_id`).
    """
    from .banco import _trava
    O.exigir(ctx, "vender")
    db, e = ctx.db, ctx.empresa
    criadas, pulados, sem_endereco = [], 0, {}
    modelos, servicos_novos = {x["produto"]: x["modelo_id"] for x in cadastrar}, {}
    atual = None
    with _trava:
        try:
            existentes = _vendas_dos_pedidos(ctx, {x["pedido"] for x in novos})
            clientes = {c.documento: c for c in db.scalars(select(m.Cliente).where(
                m.Cliente.empresa_id == e.id, m.Cliente.ativo.is_(True), m.Cliente.documento.is_not(None)))}
            for x in novos:
                atual = x["pedido"]
                if atual in existentes:
                    pulados += 1
                    continue
                dados = x["cliente"]
                c = clientes.get(dados["documento"])
                if c is None:
                    c = clientes[dados["documento"]] = m.Cliente(empresa_id=e.id, **dados)
                    db.add(c)
                    db.flush()
                if not (c.cod_municipio and c.cep and c.logradouro and c.bairro):
                    sem_endereco[c.id] = c.nome
                if x["servico_id"] is None and x["produto"] in modelos and x["produto"] not in servicos_novos:
                    servicos_novos[x["produto"]] = _cadastrar_servico(ctx, x, modelos[x["produto"]])
                servico = servicos_novos.get(x["produto"]) if x["servico_id"] is None else O._do_tenant(ctx, m.Servico, x["servico_id"])
                if servico is None:
                    raise E.ErroEmissao([f"Escolha o serviço do produto {x['produto']}."])
                v = salvar_venda(ctx, {
                    "cliente_id": c.id, "servico_id": servico.id, "numero_pedido": atual, "descricao": servico.descricao,
                    "valor": x["valor"], "data": x["data"], "vencimento": x["vencimento"] or hoje(), "prestado_em": x["prestado_em"],
                    "observacao": f"Importada do relatório: {x['produto']}."
                                  + (f" Protocolo {x['protocolo']}." if x["protocolo"] else ""),
                    "nota_quando": nota_quando,
                    # sem custo no relatório, a venda usa o do serviço
                    **({"custo": x["custo"]} if x["custo"] is not None else {})}, gravar=False)
                criadas.append(v)
                _lembrar(db, e.id, x["produto"], servico.id, x["valor"])
            E.registrar(db, "pedidos_importados", e.id, ctx.usuario.id, ctx.ip,
                        f"criadas={len(criadas)} servicos={len(servicos_novos)} pulados={pulados}")
            db.commit()
        except E.ErroEmissao as ex:
            db.rollback()
            raise type(ex)([f"Nada foi importado. Pedido {atual}: {t}" for t in ex.mensagens]) from ex
    return {"criadas": len(criadas), "servicos": sorted(s.nome for s in servicos_novos.values()), "pulados": pulados,
            "sem_endereco": sorted(sem_endereco.values())}


def _lembrar(db, empresa_id: int, produto: str, servico_id: int, valor: Decimal):
    """Guarda o serviço e o último preço do produto, para o próximo relatório já vir preenchido."""
    p = db.scalar(select(m.ProdutoPedido).where(m.ProdutoPedido.empresa_id == empresa_id, m.ProdutoPedido.produto == produto))
    if p is None:
        p = m.ProdutoPedido(empresa_id=empresa_id, produto=produto)
        db.add(p)
    p.servico_id, p.valor = servico_id, valor
