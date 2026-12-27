"""Rotas do histórico de antes do Drux, só para o usuário master. As regras ficam em app/historico.py."""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from pydantic import BaseModel, Field, ValidationError

from .. import emissao as E
from .. import historico as H
from .. import operacoes as O
from ..pedidos import LIMITE_ARQUIVO
from .financeiro import RotaFinanceira
from .rotas import contexto

historico = APIRouter(prefix="/api/historico", route_class=RotaFinanceira)


class Escolhas(BaseModel):
    servicos: dict[str, int] = {}
    saidas: dict[str, str] = Field(default={}, max_length=5000)     # categoria, "ignorar" ou "depois"
    fora: list[int] = []


def _bytes(a: UploadFile) -> bytes:
    return a.file.read(LIMITE_ARQUIVO + 1)


@historico.get("")
def lotes(ctx: O.Contexto = Depends(contexto)):
    return H.lotes(ctx)


@historico.post("/notas")
def buscar_notas(nsu: int = Query(0, ge=0), ctx: O.Contexto = Depends(contexto)):
    return H.buscar_notas(ctx, nsu)


@historico.post("/ler")
def ler(planilha: UploadFile = File(...), extrato: UploadFile = File(...), ctx: O.Contexto = Depends(contexto)):
    """O que seria gravado. Os arquivos não são guardados."""
    return H.saida(ctx, H.montar(ctx, _bytes(planilha), _bytes(extrato)))


@historico.post("/gravar")
def gravar(planilha: UploadFile = File(...), extrato: UploadFile = File(...), escolhas: str = Form(...),
           ctx: O.Contexto = Depends(contexto)):
    try:
        x = Escolhas.model_validate_json(escolhas)
    except ValidationError as ex:
        raise E.ErroEmissao(["Não entendi as escolhas da tela. Recarregue a página e tente de novo."]) from ex
    if any(not 2 <= len(c.strip()) <= 60 for c in x.saidas.values()):
        raise E.ErroEmissao(["A categoria de cada saída precisa ter de 2 a 60 letras."])
    return H.gravar(ctx, _bytes(planilha), _bytes(extrato), x.servicos, x.saidas, x.fora)


@historico.delete("/{lote}")
def desfazer(lote: str, ctx: O.Contexto = Depends(contexto)):
    H.desfazer(ctx, lote)
    return {"ok": True}
