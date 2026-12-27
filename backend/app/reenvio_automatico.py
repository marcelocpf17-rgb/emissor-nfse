"""
Reenvio automático das notas "aguardando portal" (pendente) e das que ficaram presas em "enviando".

É seguro: antes de reenviar, o Drux pergunta ao portal se a DPS já virou nota, e o reenvio usa
o mesmo XML (mesmo número de DPS), então nunca gera nota em duplicidade. Notas recusadas não
entram aqui: elas precisam ser montadas de novo e isso fica a critério do usuário.
"""
import datetime as dt
import logging
import threading
import time

from sqlalchemy import or_, select

from . import models as m
from .config import config

log = logging.getLogger("drux.reenvio")
BLOQUEIO = ("ACESSO_NEGADO", "MUITAS_TENTATIVAS")
PRESA_EM_ENVIANDO = dt.timedelta(minutes=10)


def _agora() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _utc(d):
    return d if d is None or d.tzinfo else d.replace(tzinfo=dt.timezone.utc)


def proxima(nota: m.Nota, agora: dt.datetime) -> dt.datetime | None:
    """Quando tentar de novo; None quando passou do limite (a nota fica aguardando o usuário)."""
    if agora - _utc(nota.criado_em) > dt.timedelta(hours=config.reenvio_limite_horas):
        return None
    ints = config.reenvio_intervalos_min
    n = nota.tentativas_auto or 0
    return agora + dt.timedelta(minutes=ints[min(n, len(ints) - 1)])


def rodada(db, agora: dt.datetime | None = None) -> dict:
    """Uma passada: tenta as notas cuja hora chegou. Devolve um resumo (usado nos testes)."""
    from . import emissao as E
    agora = agora or _agora()
    resumo = {"tentadas": 0, "autorizadas": 0}
    ids = db.scalars(select(m.Nota.id).where(or_(
        m.Nota.situacao == "pendente",
        (m.Nota.situacao == "enviando") & (m.Nota.criado_em < agora - PRESA_EM_ENVIANDO),
    )).order_by(m.Nota.id)).all()
    bloqueadas: set[int] = set()
    for id_ in ids:
        n = db.get(m.Nota, id_)
        if n.empresa_id in bloqueadas:
            continue
        if n.proxima_tentativa is None and (n.tentativas_auto or 0) == 0:
            n.proxima_tentativa = proxima(n, agora)      # primeira vez: agenda, não tenta na hora
            db.commit()
            continue
        quando = _utc(n.proxima_tentativa)
        if quando is None or quando > agora:
            continue
        e = db.get(m.Empresa, n.empresa_id)
        if n.ambiente == "producao" and not E.producao_liberada(e):
            continue
        resumo["tentadas"] += 1
        try:
            n = E.atualizar_pendente(db, e, n)
        except Exception as ex:   # certificado vencido, portal fora etc.: tenta mais tarde
            db.rollback()
            n = db.get(m.Nota, id_)
            log.warning("reenvio automático da nota %s falhou: %s", id_, ex)
        n.tentativas_auto = (n.tentativas_auto or 0) + 1
        n.proxima_tentativa = proxima(n, agora) if n.situacao in ("pendente", "enviando") else None
        if n.situacao == "autorizada":
            resumo["autorizadas"] += 1
        if any((x or {}).get("codigo") in BLOQUEIO for x in (n.erros or [])):
            bloqueadas.add(n.empresa_id)   # o portal pediu calma: não insiste nesta rodada
        db.commit()
    return resumo


def _laco(intervalo_s: int = 60):
    from .copia_seguranca import fazer_se_preciso
    from .db import Sessao
    while True:
        time.sleep(intervalo_s)
        try:
            fazer_se_preciso()
            with Sessao() as db:
                rodada(db)
            with Sessao() as db:
                from .email_nota import enviar_pendentes
                enviar_pendentes(db)
            with Sessao() as db:
                from .banco import rodada as rodada_banco
                rodada_banco(db)
            with Sessao() as db:
                from .nota_automatica import rodada as rodada_notas
                rodada_notas(db)
            with Sessao() as db:
                from .codigos_fiscais import conferir_se_preciso
                conferir_se_preciso(db)
        except Exception:
            log.exception("erro no reenvio automático")


def iniciar():
    if config.reenvio_automatico:
        threading.Thread(target=_laco, name="reenvio-automatico", daemon=True).start()
