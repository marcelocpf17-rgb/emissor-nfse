"""
Recuperação da senha, confirmação do e-mail e aceite dos termos.

Os links vão por e-mail e só o resumo (hash) de cada um fica no banco. O segredo vai depois do "#", parte do endereço
que o navegador não manda ao servidor, então ele não aparece em registros de acesso.
"""
import datetime as dt
import hashlib
import logging
import secrets
import smtplib
from email.message import EmailMessage

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from . import email_nota as C
from . import emissao as E
from . import models as m
from . import segunda_etapa as S
from .config import config
from .seguranca import hash_senha

log = logging.getLogger("drux.contas")

# Versão dos Termos e da Política em vigor. Mudou o texto: trocar aqui e em frontend/src/paginas/Legal.tsx.
# Quem aceitou a versão anterior passa a ver o pedido de aceite da nova.
TERMOS_VERSAO = "1.0"

VALIDADE = {"senha": dt.timedelta(hours=1), "confirmar": dt.timedelta(hours=48), "trocar": dt.timedelta(hours=48)}
CAMINHO = {"senha": "/nova-senha", "confirmar": "/confirmar-email", "trocar": "/confirmar-email"}
JANELA = dt.timedelta(hours=1)
MAX_POR_CONTA = 3
MAX_POR_IP = 20


def envio_ligado() -> bool:
    """O Drux consegue mandar e-mail de verdade? (na demonstração, não)"""
    return bool(config.smtp_host) or config.email_simulado


def falta_confirmar(u: m.Usuario) -> bool:
    """Sem envio de e-mail não há como confirmar, então nada fica travado."""
    return u.email_confirmado_em is None and envio_ligado()


# ------------------------------------------------------------------ limite de pedidos
def _pedidos(db: Session, acao: str, filtro) -> int:
    return db.scalar(select(func.count()).select_from(m.Acesso).where(
        m.Acesso.acao == acao, m.Acesso.em > m.agora() - JANELA, filtro)) or 0


def muitos_pedidos_do_ip(db: Session, acao: str, ip: str | None) -> bool:
    return bool(ip) and _pedidos(db, acao, m.Acesso.ip == ip) >= MAX_POR_IP


def muitos_pedidos_da_conta(db: Session, acao: str, u: m.Usuario) -> bool:
    return _pedidos(db, acao, m.Acesso.usuario_id == u.id) >= MAX_POR_CONTA


# ------------------------------------------------------------------ links
def _resumo(segredo: str) -> str:
    return hashlib.sha256(segredo.encode()).hexdigest()


def criar_link(db: Session, u: m.Usuario, uso: str, email: str | None = None) -> str:
    segredo = secrets.token_urlsafe(32)
    db.add(m.LinkEmail(usuario_id=u.id, uso=uso, email=email, resumo=_resumo(segredo),
                       expira_em=m.agora() + VALIDADE[uso]))
    # o endereço vem da configuração, nunca do pedido, que poderia ser forjado
    return f"{(config.url_publica or 'http://localhost:5173').rstrip('/')}{CAMINHO[uso]}#{segredo}"


def confirmacao_enviada(db: Session, u: m.Usuario) -> bool:
    return db.scalar(select(m.LinkEmail.id).where(
        m.LinkEmail.usuario_id == u.id, m.LinkEmail.uso == "confirmar", m.LinkEmail.expira_em > m.agora()).limit(1)) is not None


def _inutilizar(db: Session, usuario_id: int, *usos: str, menos: int = 0):
    db.execute(update(m.LinkEmail).where(m.LinkEmail.usuario_id == usuario_id, m.LinkEmail.uso.in_(usos),
                                         m.LinkEmail.id != menos, m.LinkEmail.usado_em.is_(None)).values(usado_em=m.agora()))


def _link(db: Session, segredo: str, *usos: str) -> m.LinkEmail | None:
    return db.scalar(select(m.LinkEmail).where(
        m.LinkEmail.resumo == _resumo(segredo), m.LinkEmail.uso.in_(usos), m.LinkEmail.usado_em.is_(None),
        m.LinkEmail.expira_em > m.agora()))


def em_uso(db: Session, email: str) -> bool:
    return db.scalar(select(m.Usuario.id).where(m.Usuario.email == email)) is not None


def confirmar_email(db: Session, segredo: str) -> tuple[m.Usuario, str | None] | None:
    """
    Confirma o endereço ou conclui a troca dele. Devolve a pessoa e, se trocou, o endereço antigo.
    O link pode ser aberto de novo enquanto não vence: a segunda vez não muda nada.
    """
    link = _link(db, segredo, "confirmar", "trocar")
    if not link:
        return None
    u, antigo = db.get(m.Usuario, link.usuario_id), None
    if link.uso == "trocar" and link.email != u.email:
        if em_uso(db, link.email):        # alguém criou uma conta com ele enquanto o link esperava
            return None
        antigo, u.email = u.email, link.email
        # os links que foram para o endereço antigo não podem mais mexer na conta
        _inutilizar(db, u.id, "senha", "confirmar", "trocar", menos=link.id)
        u.email_confirmado_em = m.agora()
    u.email_confirmado_em = u.email_confirmado_em or m.agora()
    return u, antigo


def trocar_senha(db: Session, segredo: str, senha: str) -> m.Usuario | None:
    """Troca a senha, inutiliza todos os links de senha da conta e encerra as sessões. As duas etapas continuam."""
    link = _link(db, segredo, "senha")
    if not link:
        return None
    # dois pedidos juntos com o mesmo link: só um passa
    if db.execute(update(m.LinkEmail).where(m.LinkEmail.id == link.id, m.LinkEmail.usado_em.is_(None))
                  .values(usado_em=m.agora())).rowcount != 1:
        return None
    _inutilizar(db, link.usuario_id, "senha", "trocar")      # inclui troca de e-mail pedida por quem sabia a senha antiga
    u = db.get(m.Usuario, link.usuario_id)
    u.senha_hash = hash_senha(senha)
    u.email_confirmado_em = u.email_confirmado_em or m.agora()     # só quem lê o e-mail chega aqui
    S.encerrar_outras_sessoes(u)
    return u


def aceitar_termos(db: Session, u: m.Usuario, ip: str | None):
    u.termos_versao, u.termos_em = TERMOS_VERSAO, m.agora()
    E.registrar(db, "termos_aceitos", u.empresa_id, u.id, ip, f"versão {TERMOS_VERSAO}")


# ------------------------------------------------------------------ mensagens
def _mensagem(para: str, assunto: str, texto: str) -> EmailMessage:
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = config.email_remetente, para, assunto
    msg.set_content(texto + "\n\nMensagem automática do Drux (drux.com.br).")
    return msg


def mensagem_senha(u: m.Usuario, link: str) -> EmailMessage:
    return _mensagem(u.email, "Crie uma nova senha do Drux",
                     f"Olá, {u.nome}.\n\nRecebemos um pedido para trocar a senha da sua conta no Drux. "
                     f"Para criar a nova senha, abra este link:\n\n{link}\n\n"
                     "Ele vale por 1 hora e só pode ser usado uma vez.\n\n"
                     "Se não foi você que pediu, ignore este e-mail: a sua senha continua a mesma.")


def mensagem_senha_trocada(u: m.Usuario) -> EmailMessage:
    return _mensagem(u.email, "A senha do seu Drux foi trocada",
                     f"Olá, {u.nome}.\n\nA senha da sua conta no Drux acabou de ser trocada, e os aparelhos que estavam "
                     "conectados precisam entrar de novo.\n\n"
                     "Se não foi você, use \"Esqueci minha senha\" na tela de entrada para recuperar a conta e troque "
                     "também a senha do seu e-mail.")


def mensagem_confirmar(u: m.Usuario, link: str) -> EmailMessage:
    return _mensagem(u.email, "Confirme o seu e-mail no Drux",
                     f"Olá, {u.nome}.\n\nPara confirmar que este e-mail é seu, abra este link:\n\n{link}\n\n"
                     "Ele vale por 48 horas. Com o e-mail confirmado, você pode enviar o certificado digital da empresa, e "
                     "temos certeza de que a recuperação da senha chega até você.\n\n"
                     "Se você não criou uma conta no Drux, ignore este e-mail.")


def mensagem_trocar_email(u: m.Usuario, novo: str, link: str) -> EmailMessage:
    return _mensagem(novo, "Confirme o novo e-mail da sua conta no Drux",
                     f"Olá, {u.nome}.\n\nPara passar a entrar no Drux com este e-mail ({novo}), abra este link:\n\n{link}\n\n"
                     "Ele vale por 48 horas. Até você abrir o link, a conta continua com o e-mail atual. A senha não muda.\n\n"
                     "Se você não pediu essa troca, ignore este e-mail.")


def mensagem_email_trocado(u: m.Usuario, antigo: str) -> EmailMessage:
    return _mensagem(antigo, "O e-mail da sua conta no Drux foi trocado",
                     f"Olá, {u.nome}.\n\nA sua conta no Drux agora usa o e-mail {u.email}. Este endereço não serve mais para "
                     "entrar nem para recuperar a senha.\n\n"
                     "Se não foi você, avise o quanto antes pelo contato que está em drux.com.br/termos.")


def enviar(msg: EmailMessage) -> str | None:
    """Envia agora. Devolve o motivo em português se não der. Também roda depois da resposta, em segundo plano."""
    if not envio_ligado():        # demonstração no computador de quem desenvolve: o link aparece no terminal
        log.warning("e-mail não enviado (demonstração): %s", msg.get_content())
        return None
    try:
        C._mandar(msg)
    except (smtplib.SMTPException, OSError) as ex:
        tipo = C._tipo_falha(ex)
        log.warning("e-mail da conta falhou (%s): %s", tipo, ex)
        return "O seu endereço de e-mail foi recusado pelo serviço de envio." if tipo == "destinatario" else C.MOTIVOS[tipo]
    return None
