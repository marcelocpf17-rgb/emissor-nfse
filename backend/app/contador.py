"""
Contador da empresa: convite, acesso de consulta e conferência dos códigos fiscais de cada serviço.

- A empresa convida pelo e-mail. O link leva um segredo depois do "#" (como em contas.py) e só a conta com aquele e-mail
  pode aceitar. O acesso é de consulta (perfil "contador" em operacoes.py) e não tem custo.
- Em cada serviço, o contador confirma os códigos ou pede correção. Quem muda o cadastro continua sendo a empresa.
- A confirmação vale para os dados que ele viu: `impressao` muda se um código, a descrição ou o regime da empresa mudar.
  Uma mudança posterior na tabela oficial também pede nova conferência.
- Nada disso bloqueia a emissão nem passa a responsabilidade pela nota ao Drux: é o registro de que alguém habilitado olhou.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import secrets
from email.message import EmailMessage

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from . import codigos_fiscais as K
from . import contas as A
from . import emissao as E
from . import models as m
from . import operacoes as O
from .config import config

VALIDADE = dt.timedelta(days=7)
MAX_CONVITES = 10                  # por pessoa, por hora

CAMPOS = ("descricao", "cod_trib_nac", "cod_nbs", "trib_issqn", "tp_ret_issqn", "aliquota_iss", "piscofins_cst",
          "tp_ret_piscofins", "aliq_pis", "aliq_cofins", "p_trib_fed", "p_trib_est", "p_trib_mun",
          "ibscbs_c_ind_op", "ibscbs_cst", "ibscbs_c_class_trib")
CAMPOS_EMPRESA = ("cod_municipio", "op_simples", "reg_ap_trib_sn", "apuracao_lucro", "reg_esp_trib")


# ------------------------------------------------------------------ convite
def _uma_linha(texto: str, limite: int = 120) -> str:
    return " ".join(texto.split())[:limite]


def convites_abertos(db: Session, e: m.Empresa) -> list[m.Convite]:
    return list(db.scalars(select(m.Convite).where(m.Convite.empresa_id == e.id, m.Convite.encerrado_em.is_(None))
                           .order_by(m.Convite.criado_em)))


def contadores(db: Session, e: m.Empresa) -> list[tuple[m.Usuario, m.Vinculo]]:
    return [(u, v) for u, v in db.execute(
        select(m.Usuario, m.Vinculo).join(m.Vinculo, m.Vinculo.usuario_id == m.Usuario.id)
        .where(m.Vinculo.empresa_id == e.id, m.Vinculo.perfil == "contador").order_by(m.Usuario.nome))]


def convidar(ctx: O.Contexto, email: str) -> tuple[m.Convite, str]:
    """Cria o convite (e cancela o anterior para o mesmo e-mail). Devolve o convite e o endereço do link."""
    O.exigir(ctx, "empresa")
    db, e = ctx.db, ctx.empresa
    ja = db.scalar(select(m.Vinculo).join(m.Usuario, m.Usuario.id == m.Vinculo.usuario_id)
                   .where(m.Vinculo.empresa_id == e.id, m.Usuario.email == email))
    if ja:
        raise E.ErroEmissao(["Este contador já acompanha a empresa." if ja.perfil == "contador"
                             else "Esta pessoa já tem acesso à empresa com outro perfil."])
    recentes = db.scalar(select(func.count()).select_from(m.Convite).where(
        m.Convite.criado_por == ctx.usuario.id, m.Convite.criado_em > m.agora() - dt.timedelta(hours=1)))
    if recentes >= MAX_CONVITES:
        raise E.ErroEmissao(["Muitos convites seguidos. Espere uma hora e tente de novo."])
    db.execute(update(m.Convite).where(m.Convite.empresa_id == e.id, m.Convite.email == email,
                                       m.Convite.encerrado_em.is_(None)).values(encerrado_em=m.agora()))
    segredo = secrets.token_urlsafe(32)
    c = m.Convite(empresa_id=e.id, email=email, resumo=A._resumo(segredo), criado_por=ctx.usuario.id,
                  expira_em=m.agora() + VALIDADE)
    db.add(c)
    E.registrar(db, "contador_convidado", e.id, ctx.usuario.id, ctx.ip, email)
    return c, f"{(config.url_publica or 'http://localhost:5173').rstrip('/')}/convite#{segredo}"


def mensagem_convite(e: m.Empresa, quem: m.Usuario, email: str, link: str, financeiro: bool) -> EmailMessage:
    empresa, ve = _uma_linha(e.razao_social), "as notas e o financeiro" if financeiro else "as notas"
    return A._mensagem(email, f"{empresa} convidou você para o Drux",
                       f"Olá.\n\n{_uma_linha(quem.nome)} ({quem.email}) convidou você, como contador, para acompanhar a "
                       f"empresa {empresa} (CNPJ {e.cnpj}) no Drux, o sistema que ela usa para emitir notas fiscais de "
                       f"serviço.\n\nVocê poderá consultar {ve}, baixar XML e PDF e conferir os códigos fiscais de cada "
                       f"serviço. É grátis para o contador. Para ver o convite, abra este link:\n\n{link}\n\n"
                       "Ele vale por 7 dias e só funciona com este e-mail.\n\n"
                       "Se você não é o contador desta empresa, ignore esta mensagem.")


def convite_do_link(db: Session, segredo: str) -> m.Convite | None:
    return db.scalar(select(m.Convite).where(m.Convite.resumo == A._resumo(segredo), m.Convite.encerrado_em.is_(None),
                                             m.Convite.expira_em > m.agora()))


UFS = "AC|AL|AP|AM|BA|CE|DF|ES|GO|MA|MT|MS|MG|PA|PB|PR|PE|PI|RJ|RN|RS|RO|RR|SC|SP|SE|TO"


def crc_valido(texto: str) -> str | None:
    """Registro no CRC, como "DF-012345/O-1" ou "1SP123456/O-8". Confere só o formato: a consulta ao conselho fica com a empresa."""
    t = re.sub(r"\s+", "", texto.upper()).removeprefix("CRC").lstrip("-/")
    achado = re.fullmatch(rf"(\d?(?:{UFS}))[-/]?(\d{{3,6}})([-/]?[A-Z0-9][-/A-Z0-9]{{0,6}})?", t)
    if not achado:
        return None
    uf, numero, resto = achado.groups()
    return f"{uf}-{numero}{'/' + resto.lstrip('-/') if resto else ''}"[:20]


def aceitar(db: Session, c: m.Convite, u: m.Usuario, crc: str, ip: str | None) -> m.Empresa:
    e = db.get(m.Empresa, c.empresa_id)
    # dois pedidos juntos com o mesmo link: só um passa
    if db.execute(update(m.Convite).where(m.Convite.id == c.id, m.Convite.encerrado_em.is_(None))
                  .values(encerrado_em=m.agora(), aceito_por=u.id)).rowcount != 1:
        raise E.ErroEmissao(["Este convite já foi usado."])
    if O.vinculo(db, u, e.id):
        raise E.ErroEmissao(["Você já tem acesso a esta empresa."])
    O.vincular(db, u, e, "contador").crc = crc
    u.empresa_id = e.id
    u.email_confirmado_em = u.email_confirmado_em or m.agora()      # o link só chegou a quem lê este e-mail
    E.registrar(db, "contador_aceitou", e.id, u.id, ip, f"CRC {crc}")
    return e


def remover(db: Session, e: m.Empresa, contador: m.Usuario, por: m.Usuario, ip: str | None):
    """Tira o acesso. As conferências já feitas ficam no histórico."""
    v = db.scalar(select(m.Vinculo).where(m.Vinculo.empresa_id == e.id, m.Vinculo.usuario_id == contador.id,
                                          m.Vinculo.perfil == "contador"))
    if not v:
        raise O.ErroNaoEncontrado(["Contador não encontrado nesta empresa."])
    db.delete(v)
    db.flush()
    if contador.empresa_id == e.id:
        contador.empresa_id = db.scalar(select(m.Vinculo.empresa_id).where(m.Vinculo.usuario_id == contador.id)
                                        .order_by(m.Vinculo.id).limit(1))
    E.registrar(db, "contador_removido", e.id, por.id, ip, contador.email)


# ------------------------------------------------------------------ conferência dos códigos
def _valor(v):
    return None if v is None or v == "" else " ".join(v.split()) if isinstance(v, str) else v if isinstance(v, int) else f"{v:.2f}"


def _dados(e: m.Empresa, s: m.Servico) -> dict:
    return {**{c: _valor(getattr(s, c)) for c in CAMPOS}, **{f"empresa_{c}": _valor(getattr(e, c)) for c in CAMPOS_EMPRESA}}


def impressao(e: m.Empresa, s: m.Servico) -> str:
    return hashlib.sha256(json.dumps(_dados(e, s), sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def situacao(db: Session, e: m.Empresa, s: m.Servico) -> dict:
    """
    Como está a conferência deste serviço: "sem" (ninguém conferiu), "conferido", "corrigir" (o contador pediu correção)
    ou "rever" (algo mudou depois da resposta dele).
    """
    atual = impressao(e, s)
    c = db.scalar(select(m.Conferencia).where(m.Conferencia.servico_id == s.id).order_by(m.Conferencia.id.desc()).limit(1))
    if not c:
        return {"situacao": "sem", "impressao": atual}
    motivo = None
    if c.impressao != atual:
        motivo = "Os dados do serviço ou o regime da empresa mudaram depois da conferência." if c.resultado == "conferido" \
            else "A empresa mudou o cadastro depois do pedido de correção."
    elif c.resultado == "conferido" and K.avisos(db, s, E.utc(c.em)):
        motivo = "A tabela oficial de códigos mudou depois da conferência."
    return {"situacao": "rever" if motivo else c.resultado, "impressao": atual, "motivo": motivo, "resultado": c.resultado,
            "nome": c.nome, "crc": c.crc, "em": E.utc(c.em).isoformat(), "observacao": c.observacao}


def conferir(ctx: O.Contexto, s: m.Servico, resultado: str, vista: str, observacao: str | None) -> m.Conferencia:
    O.exigir(ctx, "conferir")
    db, e = ctx.db, ctx.empresa
    if vista != impressao(e, s):
        raise O.ErroChaveRepetida(["Este serviço mudou enquanto você conferia. Abra de novo e veja os dados atuais."])
    if not s.cod_trib_nac:
        raise E.ErroEmissao(["Este serviço ainda não tem código de tributação."])
    observacao = (observacao or "").strip() or None
    if resultado == "corrigir" and not observacao:
        raise E.ErroEmissao(["Escreva o que a empresa precisa corrigir."])
    if resultado == "conferido" and (invalidos := K.avisos(db, s, m.agora())):
        # código fora da lista em vigor: o portal recusaria a nota, então não cabe confirmar
        raise E.ErroEmissao(invalidos + ["Peça a correção em vez de confirmar."])
    v = O.vinculo(db, ctx.usuario, e.id)
    c = m.Conferencia(empresa_id=e.id, servico_id=s.id, usuario_id=ctx.usuario.id, nome=ctx.usuario.nome, crc=v.crc,
                      resultado=resultado, observacao=observacao, impressao=vista, dados=_dados(e, s))
    db.add(c)
    if resultado == "conferido":
        s.codigos_conferidos_em = m.agora()      # o aviso de tabela mudada já foi visto por ele
    E.registrar(db, f"codigos_{resultado}", e.id, ctx.usuario.id, ctx.ip, f"serviço {s.id}")
    return c


def alertas(db: Session, e: m.Empresa, perfil: str) -> list[str]:
    """Avisos do Início. Sem contador na empresa, só aparece o pedido de correção que ficou aberto."""
    por: dict[str, list[str]] = {"sem": [], "rever": [], "corrigir": [], "conferido": []}
    for s in db.scalars(select(m.Servico).where(m.Servico.empresa_id == e.id, m.Servico.ativo.is_(True),
                                                m.Servico.cod_trib_nac != "").order_by(m.Servico.nome)):
        por[situacao(db, e, s)["situacao"]].append(s.nome)
    if perfil == "contador":
        falta = por["sem"] + por["rever"]
        return [f"Esperam a sua conferência dos códigos fiscais: {', '.join(falta)}. Abra Serviços para conferir."] if falta else []
    saida = []
    if por["corrigir"]:
        saida.append(f"O contador pediu correção em: {', '.join(por['corrigir'])}. Veja o recado dele em Serviços.")
    if por["rever"] and contadores(db, e):
        saida.append(f"Mudou depois da conferência do contador e espera nova conferência: {', '.join(por['rever'])}.")
    return saida
