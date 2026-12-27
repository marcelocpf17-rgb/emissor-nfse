"""Rotas da administração do Drux: o plano de cada empresa. As regras ficam em app/planos.py."""
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import emissao as E
from .. import models as m
from .. import planos as L
from ..db import obter_sessao
from .rotas import erro, falha, ip_cliente, usuario_atual

planos = APIRouter(prefix="/api/admin")


def administrador(u: m.Usuario = Depends(usuario_atual), db: Session = Depends(obter_sessao)) -> m.Usuario:
    if not L.administrador(db, u):
        erro(403, "Só quem administra o Drux pode ver esta página.")
    return u


def _saida(e: m.Empresa) -> dict:
    return {"id": e.id, "razao_social": e.razao_social, "cnpj": e.cnpj, "plano": L.plano(e),
            "criado_em": E.utc(e.criado_em).isoformat(), "fixo": e.cnpj in L._cnpjs_admin()}


@planos.get("/empresas")
def listar(_: m.Usuario = Depends(administrador), db: Session = Depends(obter_sessao)):
    return [_saida(e) for e in db.scalars(select(m.Empresa).order_by(m.Empresa.razao_social))]


class PlanoIn(BaseModel):
    plano: Literal["notas", "financeiro", "completo"]


@planos.put("/empresas/{id_}/plano")
def mudar(id_: int, d: PlanoIn, req: Request, u: m.Usuario = Depends(administrador), db: Session = Depends(obter_sessao)):
    e = db.get(m.Empresa, id_)
    if not e:
        erro(404, "Empresa não encontrada.")
    try:
        L.mudar(db, e, d.plano, u.id, ip_cliente(req))
    except E.ErroEmissao as ex:
        falha(ex)
    return _saida(e)
