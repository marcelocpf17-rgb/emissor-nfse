"""
Envio da nota (PDF do DANFSe + XML) por e-mail ao cliente.

As notas autorizadas ficam com email_situacao = "pendente" e o laço de segundo plano
(reenvio_automatico) chama enviar_pendentes() a cada minuto. O botão "Enviar por e-mail"
chama enviar() na hora, para qualquer endereço.
"""
import datetime as dt
import logging
import smtplib
from email.message import EmailMessage
from email.utils import formataddr, parseaddr

from sqlalchemy import select

from . import models as m
from .config import config

log = logging.getLogger("drux.email")
ENVIADOS: list[EmailMessage] = []   # usado pelos testes (modo simulado)


def configurado() -> bool:
    return bool(config.smtp_host) or config.email_simulado or config.simular_sefin


def _reais(v) -> str:
    return f"R$ {v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def montar(e: m.Empresa, nota: m.Nota, para: str, pdf: bytes) -> EmailMessage:
    nome_emp = e.nome_fantasia or e.razao_social
    teste = nota.ambiente != "producao"
    msg = EmailMessage()
    nome_rem, end_rem = parseaddr(config.email_remetente)
    msg["From"] = formataddr((nome_emp + " via Drux", end_rem or "notas@drux.com.br"))
    msg["To"] = para
    if e.email:
        msg["Reply-To"] = e.email
    msg["Subject"] = (f"NFS-e nº {nota.numero_nfse} de {nome_emp}"
                      + (" (ambiente de testes, sem valor fiscal)" if teste else ""))
    cliente = (nota.snapshot or {}).get("cliente") or ""
    aviso = ("\nATENÇÃO: esta nota foi emitida no ambiente de testes do portal nacional e não tem valor fiscal.\n"
             if teste else "")
    msg.set_content(
        f"Olá{', ' + cliente if cliente else ''}.\n\n"
        f"{nome_emp} emitiu a nota fiscal de serviço eletrônica nº {nota.numero_nfse} "
        f"no valor de {_reais(nota.valor)}.\n{aviso}\n"
        f"Seguem em anexo o DANFSe (PDF) e o arquivo XML da nota.\n"
        f"Chave de acesso: {nota.chave}\n"
        f"Você pode conferir a nota no portal nacional: https://www.nfse.gov.br/consultapublica\n\n"
        f"Dúvidas sobre a nota: responda este e-mail para falar com {nome_emp}.\n\n"
        f"Mensagem enviada pelo Drux (drux.com.br).")
    from .emissao import nome_arquivo
    nome = nome_arquivo(nota)
    msg.add_attachment(pdf, maintype="application", subtype="pdf", filename=f"{nome}.pdf")
    msg.add_attachment(nota.xml_nfse, maintype="application", subtype="xml", filename=f"{nome}.xml")
    return msg


def _mandar(msg: EmailMessage):
    if not config.smtp_host:          # modo demonstração/testes: não sai de verdade
        ENVIADOS.append(msg)
        return
    with smtplib.SMTP(config.smtp_host, config.smtp_porta, timeout=30) as s:
        s.starttls()
        if config.smtp_usuario:
            s.login(config.smtp_usuario, config.smtp_senha)
        s.send_message(msg)


def enviar(db, e: m.Empresa, nota: m.Nota, para: str) -> None:
    """Envia agora. Levanta exceção com mensagem em português se não der."""
    from .emissao import ErroEmissao, danfse
    if nota.situacao not in ("autorizada", "cancelada", "substituida") or not nota.xml_nfse:
        raise ErroEmissao(["Só notas autorizadas podem ser enviadas por e-mail."])
    if not configurado():
        raise ErroEmissao(["O envio de e-mails ainda não foi configurado no Drux."])
    para = (para or "").strip().lower()
    if "@" not in para:
        raise ErroEmissao(["Informe um e-mail válido."])
    try:
        _mandar(montar(e, nota, para, danfse(nota)))
    except (smtplib.SMTPException, OSError) as ex:
        nota.email_situacao, nota.email_erro = "erro", str(ex)[:300]
        db.commit()
        log.warning("e-mail da nota %s falhou: %s", nota.id, ex)
        raise ErroEmissao(["Não foi possível enviar o e-mail agora. Tente de novo em alguns minutos."])
    nota.email_situacao, nota.email_para, nota.email_erro = "enviado", para, None
    nota.email_em = dt.datetime.now(dt.timezone.utc)
    db.commit()


def enviar_pendentes(db) -> int:
    """Envia os e-mails das notas recém-autorizadas. Devolve quantos saíram."""
    from .emissao import ErroEmissao
    n = 0
    for nota in db.scalars(select(m.Nota).where(m.Nota.email_situacao == "pendente").order_by(m.Nota.id)).all():
        e = db.get(m.Empresa, nota.empresa_id)
        if e.enviar_email_auto is False:
            nota.email_situacao = "desligado"
        elif not (nota.cliente and nota.cliente.email):
            nota.email_situacao = "sem_email"
        elif not configurado():
            nota.email_situacao = "nao_configurado"
        else:
            try:
                enviar(db, e, nota, nota.cliente.email)
                n += 1
            except ErroEmissao:
                pass    # já ficou registrado como erro na nota
        db.commit()
    return n
