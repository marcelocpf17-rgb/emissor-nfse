"""Ponto de entrada: python -m uvicorn app.main:app --reload"""
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .api.banco import banco
from .api.conta import conta
from .api.contador import contador
from .api.financeiro import financeiro
from .api.planos import planos
from .api.rotas import api
from .copia_seguranca import fazer_se_preciso
from .db import Base, completar_colunas, motor

fazer_se_preciso()                # cópia do banco antes de qualquer mudança nas tabelas
Base.metadata.create_all(motor)   # MVP; migrações (Alembic) entram antes de produção
completar_colunas(motor)


def _consertar_dados():
    from .codigos_fiscais import registro
    from .db import Sessao
    from .emissao import corrigir_substituicoes
    with Sessao() as db:
        corrigir_substituicoes(db)
        registro(db)              # tabelas de códigos fiscais prontas antes do primeiro acesso


_consertar_dados()

app = FastAPI(title="Drux - Emissor de NFS-e", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173"], allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"])
app.include_router(api)
app.include_router(conta)
app.include_router(contador)
app.include_router(financeiro)
app.include_router(banco)
app.include_router(planos)


@app.on_event("startup")
def _iniciar_reenvio():
    from .reenvio_automatico import iniciar
    iniciar()

# Em produção o servidor também entrega as telas já compiladas (frontend/dist)
TELAS = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if TELAS.exists():
    app.mount("/assets", StaticFiles(directory=TELAS / "assets"), name="assets")

    @app.get("/{caminho:path}", include_in_schema=False)
    def spa(caminho: str):
        if caminho.startswith("api/"):
            raise HTTPException(404)
        arq = TELAS / caminho
        return FileResponse(arq if caminho and arq.is_file() else TELAS / "index.html")
