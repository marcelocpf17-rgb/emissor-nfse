"""Rotas da conta do Banco Inter: conexão, boletos e extrato. As regras ficam em app/banco.py."""
from __future__ import annotations

import datetime as dt
from decimal import Decimal
from typing import Literal, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import banco as B
from .. import models as m
from .. import nota_automatica as N
from .. import operacoes as O
from ..config import config
from ..db import obter_sessao
from ..motor.inter import LIMITE_ARQUIVO
from .financeiro import MES, RotaFinanceira, do_financeiro
from .rotas import erro, exigir_email_confirmado

banco = APIRouter(prefix="/api", route_class=RotaFinanceira)


# ------------------------------------------------------------------ conexão
@banco.get("/banco")
def ver_conexao(ctx: O.Contexto = Depends(do_financeiro)):
    return B.estado(ctx)


@banco.post("/banco")
def conectar(client_id: str = Form(min_length=8, max_length=200), segredo: str = Form(min_length=6, max_length=300),
             arquivos: list[UploadFile] = File(), conta: str = Form("", max_length=30),
             desde: Optional[dt.date] = Form(None), consentimento: bool = Form(False),
             ctx: O.Contexto = Depends(do_financeiro)):
    exigir_email_confirmado(ctx.usuario)
    if not consentimento:
        erro(400, "É preciso autorizar o uso das chaves para ler o extrato e emitir os boletos.")
    dados = [a.file.read(LIMITE_ARQUIVO + 1) for a in arquivos[:5]]
    return B.conectar(ctx, client_id, segredo, dados, conta, desde)


@banco.delete("/banco")
def desconectar(ctx: O.Contexto = Depends(do_financeiro)):
    B.desconectar(ctx)
    return {"conectado": False}


@banco.post("/banco/atualizar")
def atualizar(ctx: O.Contexto = Depends(do_financeiro)):
    return B.atualizar(ctx)


@banco.post("/inter/aviso/{segredo}")
async def aviso(segredo: str, req: Request, tarefas: BackgroundTasks, db: Session = Depends(obter_sessao)):
    """Aviso do banco (webhook). Nada do que vem aqui é usado como verdade: só diz quais boletos perguntar ao banco."""
    if not db.scalar(select(m.ConexaoInter.id).where(m.ConexaoInter.segredo_aviso == segredo)):
        raise HTTPException(404)
    try:
        corpo = await req.json()
    except ValueError:
        corpo = []
    itens = corpo if isinstance(corpo, list) else [corpo]
    codigos = [str(i["codigoSolicitacao"]) for i in itens[:100] if isinstance(i, dict) and i.get("codigoSolicitacao")]
    if codigos:
        tarefas.add_task(B.aviso_recebido, segredo, codigos)
    return {"ok": True}


# ------------------------------------------------------------------ boletos
class BoletoIn(BaseModel):
    vencimento: dt.date
    valor: Optional[Decimal] = Field(default=None, gt=0, max_digits=10, decimal_places=2)
    encargos: bool = False


@banco.get("/vendas/{id_}/boletos")
def boletos(id_: int, ctx: O.Contexto = Depends(do_financeiro)):
    return B.boletos_da_venda(ctx, id_)


@banco.post("/vendas/{id_}/boletos")
def emitir_boleto(id_: int, d: BoletoIn, ctx: O.Contexto = Depends(do_financeiro)):
    return B.boleto_saida(B.emitir_boleto(ctx, id_, d.vencimento, d.valor, d.encargos))


@banco.post("/boletos/{id_}/cancelar")
def cancelar_boleto(id_: int, ctx: O.Contexto = Depends(do_financeiro)):
    return B.boleto_saida(B.cancelar_boleto(ctx, B.boleto_da_empresa(ctx, id_)))


@banco.get("/boletos/{id_}/pdf")
def pdf_boleto(id_: int, ctx: O.Contexto = Depends(do_financeiro)):
    return Response(B.pdf_boleto(ctx, B.boleto_da_empresa(ctx, id_)), media_type="application/pdf")


@banco.post("/boletos/{id_}/simular-pagamento")
def simular_pagamento(id_: int, ctx: O.Contexto = Depends(do_financeiro)):
    """Só no modo de demonstração: faz o banco simulado receber o boleto."""
    if not config.simular_sefin:
        raise HTTPException(404)
    b = B.boleto_da_empresa(ctx, id_)
    B._sessao_simulada().pagar(b.codigo_solicitacao)
    return B.boleto_saida(b)


# ------------------------------------------------------------------ nota automática
class NotaAutomaticaIn(BaseModel):
    ligada: bool
    quando: Literal["recebimento", "venda"] = "recebimento"


def _nota_automatica(e: m.Empresa) -> dict:
    return {"ligada": N.ligada(e), "ambiente": e.ambiente, "quando": N.quando(e)}


@banco.get("/nota-automatica")
def ver_nota_automatica(ctx: O.Contexto = Depends(do_financeiro)):
    O.exigir(ctx, "ver")
    return _nota_automatica(ctx.empresa)


@banco.put("/nota-automatica")
def mudar_nota_automatica(d: NotaAutomaticaIn, ctx: O.Contexto = Depends(do_financeiro)):
    N.ligar(ctx, d.ligada, d.quando)
    return _nota_automatica(ctx.empresa)


# ------------------------------------------------------------------ extrato
class LigarIn(BaseModel):
    venda_id: Optional[int] = None
    lancamento_id: Optional[int] = None


class LancarIn(BaseModel):
    descricao: str = Field(min_length=2, max_length=200)
    categoria: str = Field(min_length=2, max_length=60)
    sempre: Optional[str] = Field(default=None, min_length=3, max_length=100)    # texto que identifica as próximas


@banco.get("/banco/movimentos")
def movimentos(mes: str = MES, pendentes: bool = False, ctx: O.Contexto = Depends(do_financeiro)):
    return B.listar_movimentos(ctx, mes, pendentes)


@banco.get("/banco/movimentos/{id_}/opcoes")
def opcoes(id_: int, ctx: O.Contexto = Depends(do_financeiro)):
    return B.opcoes(ctx, B.movimento_da_empresa(ctx, id_))


@banco.post("/banco/movimentos/{id_}/ligar")
def ligar(id_: int, d: LigarIn, ctx: O.Contexto = Depends(do_financeiro)):
    x = B.movimento_da_empresa(ctx, id_)
    if (d.venda_id is None) == (d.lancamento_id is None):
        erro(400, "Escolha uma venda ou um lançamento.")
    x = B.ligar_venda(ctx, x, d.venda_id) if d.venda_id is not None else B.ligar_lancamento(ctx, x, d.lancamento_id)
    return B.movimento_saida(ctx.db, x)


@banco.post("/banco/movimentos/{id_}/lancar")
def lancar(id_: int, d: LancarIn, ctx: O.Contexto = Depends(do_financeiro)):
    return B.movimento_saida(ctx.db, B.lancar(ctx, B.movimento_da_empresa(ctx, id_), d.descricao, d.categoria, d.sempre))


@banco.get("/banco/regras")
def regras(ctx: O.Contexto = Depends(do_financeiro)):
    return B.listar_regras(ctx)


@banco.delete("/banco/regras/{id_}")
def excluir_regra(id_: int, ctx: O.Contexto = Depends(do_financeiro)):
    B.excluir_regra(ctx, id_)
    return {"ok": True}


@banco.post("/banco/movimentos/{id_}/ignorar")
def ignorar(id_: int, ctx: O.Contexto = Depends(do_financeiro)):
    return B.movimento_saida(ctx.db, B.ignorar(ctx, B.movimento_da_empresa(ctx, id_)))


@banco.post("/banco/movimentos/{id_}/desfazer")
def desfazer(id_: int, ctx: O.Contexto = Depends(do_financeiro)):
    return B.movimento_saida(ctx.db, B.desfazer(ctx, B.movimento_da_empresa(ctx, id_)))
