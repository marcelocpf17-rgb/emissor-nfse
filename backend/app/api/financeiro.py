"""Rotas de vendas e do financeiro. As regras ficam em app/financeiro.py."""
from __future__ import annotations

import datetime as dt
from decimal import Decimal
from typing import Literal, Optional

from fastapi import APIRouter, Depends, File, Query, UploadFile
from fastapi.responses import JSONResponse, Response
from fastapi.routing import APIRoute
from pydantic import BaseModel, Field, field_validator

from .. import emissao as E
from .. import financeiro as F
from .. import margem as G
from .. import operacoes as O
from .. import pedidos as P
from .. import planos as L
from .rotas import ClienteIn, contexto, falha

Aba = Literal["todas", "a_receber", "vencidas", "recebidas", "nota_devida"]
MES = Query(pattern=r"^20\d{2}-(0[1-9]|1[0-2])$")
Valor = Field(gt=0, max_digits=15, decimal_places=2)
Custo = Field(default=None, ge=0, max_digits=15, decimal_places=2)


class RotaFinanceira(APIRoute):
    """Transforma os erros de regra (ErroEmissao) na resposta que as telas já entendem."""
    def get_route_handler(self):
        original = super().get_route_handler()

        async def tratar(req):
            try:
                return await original(req)
            except E.ErroEmissao as ex:
                try:
                    falha(ex)
                except Exception as http:
                    return JSONResponse({"detail": http.detail}, status_code=http.status_code)
        return tratar


financeiro = APIRouter(prefix="/api", route_class=RotaFinanceira)


def do_financeiro(ctx: O.Contexto = Depends(contexto)) -> O.Contexto:
    """Todas as rotas de vendas, financeiro e banco pedem o módulo. (O erro vira resposta em RotaFinanceira.)"""
    L.exigir(ctx.empresa, "financeiro")
    return ctx


def _limpar(v):
    return (v.strip() or None) if isinstance(v, str) else v


class VendaIn(BaseModel):
    cliente_id: int
    servico_id: int
    numero_pedido: Optional[str] = Field(default=None, max_length=40)
    descricao: str = Field(min_length=3, max_length=2000)
    valor: Decimal = Valor
    custo: Optional[Decimal] = Custo
    data: dt.date
    vencimento: dt.date
    prestado_em: Optional[dt.date] = None
    observacao: Optional[str] = Field(default=None, max_length=500)
    nota_quando: Optional[Literal["recebimento", "venda", "manual"]] = None     # vazio = o padrão da empresa

    _l = field_validator("numero_pedido", "observacao", "prestado_em", "nota_quando", mode="before")(_limpar)

    def dados(self) -> dict:
        """Sem o custo quando a tela não o enviou: a venda nova usa o do serviço, e a antiga fica como está."""
        return self.model_dump(exclude=set() if "custo" in self.model_fields_set else {"custo"})


class MargemIn(BaseModel):
    tipo: Literal["percentual", "reais"]
    margem: Decimal = Field(ge=0, max_digits=15, decimal_places=2)
    imposto: Decimal = Field(ge=0, lt=100, max_digits=5, decimal_places=2)


class DataIn(BaseModel):
    data: Optional[dt.date] = None      # vazia = desfaz


class RecebimentoIn(DataIn):
    valor: Optional[Decimal] = Field(default=None, gt=0, max_digits=15, decimal_places=2)


class DestinoIn(BaseModel):
    venda_id: int


class ClientePedidoIn(ClienteIn):
    nome: str = Field(min_length=2, max_length=200)
    documento: str

    @field_validator("documento")
    @classmethod
    def completo(cls, v):
        if len(v) not in (11, 14):
            raise ValueError("CPF ou CNPJ incompleto")
        return v


class PedidoIn(BaseModel):
    pedido: str = Field(min_length=1, max_length=40)
    protocolo: Optional[str] = Field(default=None, max_length=40)
    produto: str = Field(min_length=1, max_length=200)
    cliente: ClientePedidoIn            # só é usado se o CPF/CNPJ ainda não estiver nos clientes
    servico_id: Optional[int] = None    # vazio = o produto está em `cadastrar`
    valor: Decimal = Valor
    custo: Optional[Decimal] = Custo
    data: dt.date
    vencimento: Optional[dt.date] = None    # vazio = hoje, porque o relatório não diz quando o cliente paga
    prestado_em: Optional[dt.date] = None

    _l = field_validator("prestado_em", "vencimento", mode="before")(_limpar)


class ServicoDoProdutoIn(BaseModel):
    produto: str = Field(min_length=3, max_length=200)
    modelo_id: int      # serviço de onde vem a classificação tributária


class ImportarPedidosIn(BaseModel):
    novos: list[PedidoIn] = Field(default=[], max_length=P.LIMITE_LINHAS)
    cadastrar: list[ServicoDoProdutoIn] = Field(default=[], max_length=P.LIMITE_LINHAS)
    nota_quando: Optional[Literal["recebimento", "venda", "manual"]] = None

    _l = field_validator("nota_quando", mode="before")(_limpar)


class DaNotaIn(BaseModel):
    nota_id: int
    recebido_em: Optional[dt.date] = None


class LancamentoIn(BaseModel):
    tipo: Literal["despesa", "receita"]
    descricao: str = Field(min_length=2, max_length=200)
    categoria: str = Field(min_length=2, max_length=60)
    pessoa: Optional[str] = Field(default=None, max_length=200)
    valor: Decimal = Valor
    vencimento: dt.date
    pago_em: Optional[dt.date] = None
    observacao: Optional[str] = Field(default=None, max_length=500)

    _l = field_validator("pessoa", "observacao", "pago_em", mode="before")(_limpar)


class NovoLancamentoIn(LancamentoIn):
    repetir: int = Field(default=1, ge=1, le=24)


# ------------------------------------------------------------------ vendas
@financeiro.get("/vendas")
def listar_vendas(situacao: Aba = "todas", busca: str = "", ctx: O.Contexto = Depends(do_financeiro)):
    return F.listar_vendas(ctx, situacao, busca)


@financeiro.get("/vendas/totais")
def totais_das_vendas(situacao: Aba = "todas", busca: str = "", ctx: O.Contexto = Depends(do_financeiro)):
    return F.totais_das_vendas(ctx, situacao, busca)


@financeiro.get("/vendas/nota-devida/pdf")
def relatorio_nota_devida(busca: str = "", ctx: O.Contexto = Depends(do_financeiro)):
    return Response(F.relatorio_nota_devida(ctx, busca), media_type="application/pdf",
                    headers={"Content-Disposition": 'attachment; filename="notas-a-emitir.pdf"', "Cache-Control": "private"})


@financeiro.post("/vendas")
def criar_venda(d: VendaIn, ctx: O.Contexto = Depends(do_financeiro)):
    return F.uma(ctx, F.salvar_venda(ctx, d.dados()))


@financeiro.get("/vendas/notas-sem-venda")
def notas_sem_venda(ctx: O.Contexto = Depends(do_financeiro)):
    return [{"id": n.id, "numero_nfse": n.numero_nfse, "cliente": (n.snapshot or {}).get("cliente"),
             "valor": str(n.valor), "competencia": n.competencia.isoformat(),
             "anterior": L.anterior_ao_financeiro(ctx.db, ctx.empresa, n)} for n in F.notas_sem_venda(ctx)]


@financeiro.post("/vendas/da-nota")
def venda_da_nota(d: DaNotaIn, ctx: O.Contexto = Depends(do_financeiro)):
    return F.uma(ctx, F.venda_da_nota(ctx, O.nota_da_empresa(ctx, d.nota_id), d.recebido_em))


@financeiro.post("/vendas/pedidos/ler")
def ler_pedidos(arquivo: UploadFile = File(...), ctx: O.Contexto = Depends(do_financeiro)):
    """Lê o relatório de pedidos e devolve o que seria importado. O arquivo não é guardado."""
    O.exigir(ctx, "vender")
    return P.conferir(ctx, P.ler(arquivo.file.read(P.LIMITE_ARQUIVO + 1)))


@financeiro.post("/vendas/pedidos/importar")
def importar_pedidos(d: ImportarPedidosIn, ctx: O.Contexto = Depends(do_financeiro)):
    return P.importar(ctx, [x.model_dump() for x in d.novos], [x.model_dump() for x in d.cadastrar], d.nota_quando)


@financeiro.get("/vendas/{id_}")
def ver_venda(id_: int, ctx: O.Contexto = Depends(do_financeiro)):
    O.exigir(ctx, "ver")
    return F.uma(ctx, F.venda_da_empresa(ctx, id_))


@financeiro.put("/vendas/{id_}")
def editar_venda(id_: int, d: VendaIn, ctx: O.Contexto = Depends(do_financeiro)):
    return F.uma(ctx, F.salvar_venda(ctx, d.dados(), F.venda_da_empresa(ctx, id_)))


@financeiro.post("/vendas/{id_}/prestado")
def marcar_prestado(id_: int, d: DataIn, ctx: O.Contexto = Depends(do_financeiro)):
    return F.uma(ctx, F.marcar_prestado(ctx, F.venda_da_empresa(ctx, id_), d.data))


@financeiro.post("/vendas/{id_}/recebimento")
def receber(id_: int, d: RecebimentoIn, ctx: O.Contexto = Depends(do_financeiro)):
    return F.uma(ctx, F.receber(ctx, F.venda_da_empresa(ctx, id_), d.data, d.valor))


@financeiro.post("/vendas/{id_}/cancelar")
def cancelar_venda(id_: int, ctx: O.Contexto = Depends(do_financeiro)):
    return F.uma(ctx, F.cancelar_venda(ctx, F.venda_da_empresa(ctx, id_)))


@financeiro.post("/vendas/{id_}/corrigir")
def corrigir_venda(id_: int, d: VendaIn, ctx: O.Contexto = Depends(do_financeiro)):
    return F.uma(ctx, F.passar_recebimento(ctx, F.venda_da_empresa(ctx, id_), dados=d.dados()))


@financeiro.post("/vendas/{id_}/passar-recebimento")
def passar_recebimento(id_: int, d: DestinoIn, ctx: O.Contexto = Depends(do_financeiro)):
    return F.uma(ctx, F.passar_recebimento(ctx, F.venda_da_empresa(ctx, id_), destino=F.venda_da_empresa(ctx, d.venda_id)))


@financeiro.delete("/vendas/{id_}")
def excluir_venda(id_: int, ctx: O.Contexto = Depends(do_financeiro)):
    F.excluir_venda(ctx, F.venda_da_empresa(ctx, id_))
    return {"ok": True}


# ------------------------------------------------------------------ valor mínimo e margem
@financeiro.get("/margem")
def ver_margem(ctx: O.Contexto = Depends(do_financeiro)):
    O.exigir(ctx, "ver")
    return G.configuracao(ctx.empresa)


@financeiro.put("/margem")
def mudar_margem(d: MargemIn, ctx: O.Contexto = Depends(do_financeiro)):
    G.configurar(ctx, d.tipo, d.margem, d.imposto)
    return G.configuracao(ctx.empresa)


@financeiro.get("/margem/calcular")
def calcular_margem(custo: Decimal = Query(ge=0, max_digits=15, decimal_places=2),
                    valor: Optional[Decimal] = Query(None, ge=0, max_digits=15, decimal_places=2),
                    ctx: O.Contexto = Depends(do_financeiro)):
    """Prévia para os formulários: o preço mínimo e quanto sobra no preço digitado."""
    O.exigir(ctx, "ver")
    e = ctx.empresa
    return {"minimo": F.texto(G.minimo(e, custo)), "sobra": F.texto(G.sobra(e, valor, custo)) if valor is not None else None,
            "margem_definida": e.margem_tipo is not None}


# ------------------------------------------------------------------ despesas e outras receitas
@financeiro.get("/lancamentos")
def listar_lancamentos(mes: str = MES, ctx: O.Contexto = Depends(do_financeiro)):
    return F.listar_lancamentos(ctx, mes)


@financeiro.post("/lancamentos")
def criar_lancamento(d: NovoLancamentoIn, ctx: O.Contexto = Depends(do_financeiro)):
    return F.lancamento_saida(F.salvar_lancamento(ctx, d.model_dump(exclude={"repetir"}), repetir=d.repetir))


@financeiro.put("/lancamentos/{id_}")
def editar_lancamento(id_: int, d: LancamentoIn, ctx: O.Contexto = Depends(do_financeiro)):
    return F.lancamento_saida(F.salvar_lancamento(ctx, d.model_dump(), F.lancamento_da_empresa(ctx, id_)))


@financeiro.post("/lancamentos/{id_}/pago")
def pagar(id_: int, d: DataIn, ctx: O.Contexto = Depends(do_financeiro)):
    return F.lancamento_saida(F.pagar(ctx, F.lancamento_da_empresa(ctx, id_), d.data))


@financeiro.delete("/lancamentos/{id_}")
def excluir_lancamento(id_: int, ctx: O.Contexto = Depends(do_financeiro)):
    F.excluir_lancamento(ctx, F.lancamento_da_empresa(ctx, id_))
    return {"ok": True}


@financeiro.get("/financeiro/movimentacao")
def movimentacao(mes: str = MES, ctx: O.Contexto = Depends(do_financeiro)):
    return F.movimentacao(ctx, mes)


@financeiro.get("/financeiro/resumo")
def resumo(mes: str = MES, ctx: O.Contexto = Depends(do_financeiro)):
    return F.resumo(ctx, mes)
