"""
Planos do Drux: quais módulos cada empresa contratou.

- "notas": emissão, clientes e serviços. Sem vendas, banco nem margem.
- "financeiro": vendas, despesas, boletos e extrato. Não emite nota e não cobra a nota de cada venda, mas as telas
  lembram que ela continua obrigatória (o serviço prestado é que gera a obrigação, e não o sistema usado).
- "completo": os dois, ligados (nota da venda, nota automática, aviso de nota devida).

O módulo contratado depois vale a partir da contratação (`financeiro_desde`, `notas_desde`): o que é anterior não vira
cobrança nem aviso, mas pode ser trazido à mão. Tirar um módulo só esconde: nenhum dado é apagado. Notas já emitidas
continuam podendo ser vistas, baixadas, canceladas e substituídas em qualquer plano, porque são documentos fiscais.
"""
from __future__ import annotations

import datetime as dt

from sqlalchemy import false, select
from sqlalchemy.orm import Session

from . import emissao as E
from . import models as m
from . import operacoes as O
from .config import config
from .pendencias import FUSO_BRASILIA

PLANOS = {"notas": {"notas"}, "financeiro": {"financeiro"}, "completo": {"notas", "financeiro"}}
NOMES_MODULO = {"notas": "emissão de notas", "financeiro": "gestão financeira"}


def plano(e: m.Empresa) -> str:
    """Empresas de antes dos planos (coluna vazia) e a que administra o Drux ficam com tudo."""
    return "completo" if e.cnpj and e.cnpj in _cnpjs_admin() else e.plano or "completo"


def tem(e: m.Empresa, modulo: str) -> bool:
    return modulo in PLANOS[plano(e)]


def exigir(e: m.Empresa, modulo: str):
    if not tem(e, modulo):
        raise O.ErroPermissao([f"O módulo de {NOMES_MODULO[modulo]} não faz parte do plano desta empresa."])


def _dia(d: dt.datetime) -> dt.date:
    return E.utc(d).astimezone(FUSO_BRASILIA).date()


# ------------------------------------------------------------------ o que cada módulo cobra
def cobra_nota(e: m.Empresa, prestado_em: dt.date | None) -> bool:
    """O Drux avisa que falta a nota deste serviço? Só com o módulo de notas, e só do que veio depois de contratá-lo."""
    return bool(prestado_em) and tem(e, "notas") and (e.notas_desde is None or prestado_em >= _dia(e.notas_desde))


def condicao_cobra_nota(e: m.Empresa) -> tuple:
    """A mesma regra de `cobra_nota`, para as consultas."""
    if not tem(e, "notas"):
        return (false(),)
    return (m.Venda.prestado_em >= _dia(e.notas_desde),) if e.notas_desde else ()


def anterior_ao_financeiro(db: Session, e: m.Empresa, n: m.Nota) -> bool:
    """Nota de antes da contratação do financeiro. A substituta segue a data da nota que ela corrigiu."""
    if e.financeiro_desde is None:
        return False
    while n.substitui_id and (original := db.get(m.Nota, n.substitui_id)):
        n = original
    return E.utc(n.criado_em) < E.utc(e.financeiro_desde)


# ------------------------------------------------------------------ administração
def _cnpjs_admin() -> set[str]:
    return {c for x in config.admin_cnpjs.split(",") if (c := "".join(filter(str.isalnum, x)).upper())}


def administrador(db: Session, u: m.Usuario) -> bool:
    """Quem administra o Drux: o dono de uma empresa da lista NFSE_ADMIN_CNPJS."""
    cnpjs = _cnpjs_admin()
    return bool(cnpjs) and db.scalar(select(m.Vinculo.id).join(m.Empresa, m.Empresa.id == m.Vinculo.empresa_id).where(
        m.Vinculo.usuario_id == u.id, m.Vinculo.perfil == "dono", m.Empresa.cnpj.in_(cnpjs)).limit(1)) is not None


def mudar(db: Session, e: m.Empresa, novo: str, usuario_id: int, ip: str | None):
    if e.cnpj in _cnpjs_admin():
        raise E.ErroEmissao(["Esta é a empresa que administra o Drux: ela fica sempre com os dois módulos."])
    antigo = plano(e)
    if novo == antigo:
        return
    entraram = PLANOS[novo] - PLANOS[antigo]
    if "financeiro" in entraram:
        e.financeiro_desde = m.agora()
    if "notas" in entraram:
        e.notas_desde = m.agora()
    e.plano = novo
    E.registrar(db, "plano_mudado", e.id, usuario_id, ip, f"de={antigo} para={novo}")
    db.commit()
