"""Contato e complemento do cartão CNPJ que a BrasilAPI não devolve.

A BrasilAPI (fonte principal) usa os dados abertos da Receita Federal, mas costuma vir sem o
e-mail. O que faltar é procurado em outras consultas públicas do mesmo cadastro, em ordem.
São serviços gratuitos e com limite de uso: se falharem, o campo só fica em branco.
"""
from __future__ import annotations

import re

import requests

CAMPOS = ("complemento", "email", "fone")


def _texto(v) -> str | None:
    return re.sub(r"\s+", " ", str(v or "")).strip() or None


def _email(v) -> str | None:
    return (_texto(v) or "").lower() or None


def _fone(v) -> str | None:
    """Só os dígitos, com DDD e sem o +55."""
    v = str(v or "").strip()
    return re.sub(r"\D", "", v.removeprefix("+55")) or None


def _cnpja(cnpj: str) -> dict:
    r = requests.get(f"https://api.cnpja.com/v2/establishments/{cnpj}", timeout=6)
    r.raise_for_status()
    d = r.json()
    return {"complemento": (d.get("address") or {}).get("details"),
            "email": next((e.get("address") for e in d.get("emails") or []), None),
            "fone": next((t.get("number") for t in d.get("phones") or []), None)}


def _cnpj_ws(cnpj: str) -> dict:
    r = requests.get(f"https://publica.cnpj.ws/cnpj/{cnpj}", timeout=6)
    r.raise_for_status()
    d = r.json().get("estabelecimento") or {}
    return {"complemento": d.get("complemento"), "email": d.get("email"),
            "fone": f"{d.get('ddd1') or ''}{d['telefone1']}" if d.get("telefone1") else None}


def completar(cnpj: str, dados: dict) -> dict:
    """Devolve os dados com complemento, e-mail e telefone preenchidos no que for possível.

    O que já veio da fonte principal nunca é trocado.
    """
    limpar = {"complemento": _texto, "email": _email, "fone": _fone}
    dados = {**dados, **{c: limpar[c](dados.get(c)) for c in CAMPOS}}
    for fonte in (_cnpja, _cnpj_ws):
        if all(dados[c] for c in CAMPOS):
            break
        try:
            extra = fonte(cnpj)
        except (requests.RequestException, ValueError, AttributeError, TypeError):
            continue
        for c in CAMPOS:
            dados[c] = dados[c] or limpar[c](extra.get(c))
    return dados
