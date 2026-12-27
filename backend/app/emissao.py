"""
Regras de negócio da emissão: liga o banco de dados ao motor.
Só este módulo abre o certificado, e só durante a chamada à Sefin.
"""
from __future__ import annotations

import datetime as dt
import logging
import tempfile
from decimal import Decimal
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import models as m
from .config import config
from .motor import dps as D
from .motor.assinatura import assinar
from .motor.certificado import Certificado
from .motor.sefin import AMBIENTES, Sefin

log = logging.getLogger("drux.emissao")


def producao_liberada(e: m.Empresa) -> bool:
    """Só emite nota real a empresa liberada nominalmente, e nunca com a liberação geral desligada."""
    liberados = {"".join(c for c in x if c.isalnum()).upper() for x in config.producao_cnpjs.split(",")}
    return config.permitir_producao and bool(e.cnpj) and e.cnpj.upper() in liberados


class ErroEmissao(Exception):
    def __init__(self, mensagens: list[str]):
        super().__init__("; ".join(mensagens))
        self.mensagens = mensagens


def criar_sefin(ambiente: str, cert) -> Sefin:
    """Ponto único de criação do cliente da Sefin (os testes trocam por um simulador)."""
    if config.simular_sefin:
        from .motor.simulador import SIMULADORES
        return Sefin(ambiente, sessao=SIMULADORES[ambiente], esperas=(0, 0, 0))
    return Sefin(ambiente, cert, esperas=config.esperas_retentativa)


def utc(d: dt.datetime) -> dt.datetime:
    """SQLite devolve datas sem fuso; trata tudo como UTC."""
    return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)


def criar_adn(ambiente: str, cert):
    from .motor.sefin import Adn
    if config.simular_sefin:
        from .motor.simulador import SIMULADORES
        return Adn(ambiente, sessao=SIMULADORES[ambiente], pausa=0)
    return Adn(ambiente, cert)


def criar_parametros(ambiente: str, cert):
    from .motor.sefin import Parametros
    if config.simular_sefin:
        from .motor.simulador import SIMULADORES
        return Parametros(ambiente, sessao=SIMULADORES[ambiente])
    return Parametros(ambiente, cert)


def registrar(db: Session, acao: str, empresa_id=None, usuario_id=None, ip=None, detalhe=None):
    db.add(m.Acesso(acao=acao, empresa_id=empresa_id, usuario_id=usuario_id, ip=ip, detalhe=detalhe))


# ------------------------------------------------------------------ certificado
def certificado_ativo(db: Session, empresa: m.Empresa) -> m.Certificado | None:
    return db.scalar(select(m.Certificado).where(m.Certificado.empresa_id == empresa.id,
                                                 m.Certificado.ativo.is_(True)))


def abrir_certificado(db: Session, empresa: m.Empresa) -> Certificado:
    from .seguranca import cofre
    reg = certificado_ativo(db, empresa)
    if not reg:
        raise ErroEmissao(["Envie o certificado digital A1 da empresa antes de emitir."])
    if utc(reg.validade) < dt.datetime.now(dt.timezone.utc):
        raise ErroEmissao(["O certificado digital venceu. Envie o certificado renovado."])
    c = cofre()
    cert = Certificado(c.decifrar(reg.pfx_cifrado), c.decifrar(reg.senha_cifrada).decode())
    registrar(db, "uso_certificado", empresa.id)
    return cert


# ------------------------------------------------------------------ montagem
def _prestador(e: m.Empresa) -> D.Prestador:
    return D.Prestador(cnpj=e.cnpj, cod_municipio=e.cod_municipio, op_simples=e.op_simples,
                       reg_ap_trib_sn=e.reg_ap_trib_sn, reg_esp_trib=e.reg_esp_trib,
                       inscricao_municipal=e.inscricao_municipal, informar_im=e.informar_im,
                       fone=e.fone, email=e.email)


def _tomador(c: m.Cliente) -> D.Tomador:
    ext = c.cod_pais and c.cod_pais.upper() != "BR"
    return D.Tomador(nome=c.nome, documento=c.documento, nif=c.nif, cod_pais=c.cod_pais,
                     cod_municipio=c.cod_municipio, cep=None if ext else c.cep,
                     cod_postal_ext=c.cep if ext else None, cidade_ext=c.cidade if ext else None,
                     estado_ext=c.uf if ext else None, logradouro=c.logradouro, numero=c.numero,
                     complemento=c.complemento, bairro=c.bairro,
                     inscricao_municipal=c.inscricao_municipal, fone=c.fone, email=c.email)


CAMPOS_RETENCAO = ("tp_ret_issqn", "aliquota_iss", "irrf", "cp", "csll", "pis", "cofins")


def limpar_retencoes(r: dict | None) -> dict:
    """Guarda só o que foi informado (como texto, para caber no JSON da nota)."""
    saida = {}
    for k in CAMPOS_RETENCAO:
        v = (r or {}).get(k)
        if v not in (None, ""):
            saida[k] = int(v) if k == "tp_ret_issqn" else str(Decimal(str(v)))
    return saida


def _servico(s: m.Servico, e: m.Empresa, valor: Decimal, descricao: str, retem: bool = False,
             ret: dict | None = None) -> D.Servico:
    ret = ret or {}
    dec = lambda k: Decimal(str(ret[k])) if ret.get(k) not in (None, "") else None  # noqa: E731
    ibs = None
    if s.ibscbs_cst and s.ibscbs_c_class_trib:
        ibs = D.IbsCbs(s.ibscbs_c_ind_op or "", s.ibscbs_cst, s.ibscbs_c_class_trib)
    if ret.get("tp_ret_issqn"):
        tp_ret = int(ret["tp_ret_issqn"])          # escolhido na própria nota
    else:
        # cliente marcado como substituto tributário: ISS retido pelo tomador (tpRetISSQN=2)
        tp_ret = 2 if retem and s.tp_ret_issqn == D.NAO_RETIDO else s.tp_ret_issqn
    # A alíquota do cadastro é fixa, da cidade: vale para quem paga o ISS fora do Simples. Dentro do Simples a retenção
    # usa a alíquota efetiva, que muda todo mês, e por isso só vale a informada na própria nota.
    aliquota = dec("aliquota_iss")
    if aliquota is None and D.iss_pela_cidade(_prestador(e)):
        aliquota = s.aliquota_iss
    return D.Servico(cod_trib_nac=s.cod_trib_nac, descricao=descricao, valor=Decimal(valor),
                     cod_local_prestacao=e.cod_municipio, cod_nbs=s.cod_nbs,
                     trib_issqn=s.trib_issqn, tp_ret_issqn=tp_ret,
                     aliquota_iss=aliquota,
                     piscofins_cst=s.piscofins_cst,
                     tp_ret_piscofins=s.tp_ret_piscofins, p_tot_trib_sn=e.p_tot_trib_sn, ibscbs=ibs,
                     v_ret_irrf=dec("irrf"), v_ret_cp=dec("cp"), v_ret_csll=dec("csll"),
                     v_ret_pis=dec("pis"), v_ret_cofins=dec("cofins"),
                     aliq_pis=s.aliq_pis, aliq_cofins=s.aliq_cofins,
                     p_trib_fed=s.p_trib_fed, p_trib_est=s.p_trib_est, p_trib_mun=s.p_trib_mun)


def valor_liquido(sv: D.Servico) -> Decimal:
    """vServ − descontos − ISS retido − federais retidos (o ISS incide sobre o valor menos o desconto incondicionado)."""
    di, dc = Decimal(sv.desc_incond or 0), Decimal(sv.desc_cond or 0)
    ajuste = Decimal(sv.ajuste_bc_v or 0) or (sv.valor * Decimal(sv.ajuste_bc_p or 0) / 100)
    iss = ((sv.valor - di - ajuste) * (sv.aliquota_iss or 0) / 100) if sv.tp_ret_issqn != D.NAO_RETIDO else Decimal(0)
    return (sv.valor - di - dc - iss.quantize(Decimal("0.01")) - sv.total_retido_federal()).quantize(Decimal("0.01"))


def aplicar_extras(sv: D.Servico, x: dict | None) -> D.Servico:
    """Descontos, local da prestação, comércio exterior e informações complementares informados na nota."""
    x = x or {}
    dec = lambda v: Decimal(str(v)) if v not in (None, "") else None  # noqa: E731
    sv.desc_incond, sv.desc_cond = dec(x.get("desc_incond")), dec(x.get("desc_cond"))
    sv.info_compl = (x.get("info_compl") or "").strip() or None
    local = x.get("local") or "empresa"
    if local == "municipio" and x.get("cod_municipio_prest"):
        sv.cod_local_prestacao = "".join(ch for ch in str(x["cod_municipio_prest"]) if ch.isdigit())
    elif local == "exterior":
        sv.cod_pais_prestacao = (x.get("cod_pais_prest") or "").strip().upper() or "??"
    inte = lambda k: int(x[k]) if x.get(k) not in (None, "") else None  # noqa: E731
    txt = lambda k: (str(x.get(k) or "").strip() or None)  # noqa: E731
    sv.tp_imunidade = inte("tp_imunidade")
    sv.exig_susp_tipo = inte("exig_susp_tipo")
    proc = txt("exig_susp_processo")
    sv.exig_susp_processo = ("".join(c for c in proc if c.isdigit()) if proc and any(c.isdigit() for c in proc) else proc)
    sv.bm_numero, sv.bm_v_red, sv.bm_p_red = txt("bm_numero"), dec(x.get("bm_v_red")), dec(x.get("bm_p_red"))
    sv.ajuste_bc_p, sv.ajuste_bc_v = dec(x.get("ajuste_bc_p")), dec(x.get("ajuste_bc_v"))
    sv.obra_insc_imob, sv.obra_cno, sv.obra_cib = txt("obra_insc_imob"), txt("obra_cno"), txt("obra_cib")
    ev = x.get("evento") or {}
    if ev.get("nome") or ev.get("dt_ini"):
        hoje = dt.date.today()
        data = lambda v: dt.date.fromisoformat(str(v)) if v else hoje  # noqa: E731
        sv.evento = D.Evento(nome=str(ev.get("nome") or ""), dt_ini=data(ev.get("dt_ini")), dt_fim=data(ev.get("dt_fim")),
                             id_evento=(str(ev.get("id_evento") or "").strip() or None),
                             cep="".join(c for c in str(ev.get("cep") or "") if c.isdigit()) or None,
                             logradouro=ev.get("logradouro") or None, numero=ev.get("numero") or None,
                             bairro=ev.get("bairro") or None)
    ce = x.get("comext") or {}
    if ce.get("tp_moeda") or local == "exterior":
        if ce.get("tp_moeda"):
            dig = lambda k: "".join(c for c in str(ce.get(k) or "") if c.isdigit()) or None  # noqa: E731
            sv.com_ext = D.ComExt(md_prestacao=int(ce.get("md_prestacao") or 1), vinc_prest=int(ce.get("vinc_prest") or 0),
                                  tp_moeda=str(ce.get("tp_moeda") or ""), n_fatura=dig("n_fatura"),
                                  v_fatura=dec(ce.get("v_fatura") or ce.get("v_serv_moeda")) or None,
                                  n_cont_cambio=dig("n_cont_cambio"),
                                  mec_af_comex_p=str(ce.get("mec_af_comex_p") or "01"),
                                  mec_af_comex_t=str(ce.get("mec_af_comex_t") or "01"),
                                  mov_temp_bens=int(ce.get("mov_temp_bens") or 1), mdic=int(ce.get("mdic") or 0))
    return sv


def limpar_extras(x: dict | None) -> dict:
    if not x:
        return {}
    saida = {k: str(v) for k, v in x.items() if k not in ("comext", "evento") and v not in (None, "")}
    for grupo in ("comext", "evento"):
        g = {k: str(v) for k, v in (x.get(grupo) or {}).items() if v not in (None, "")}
        if g:
            saida[grupo] = g
    return saida


def proximo_numero(db: Session, e: m.Empresa, minimo: int = 1) -> int:
    maior = db.scalar(select(func.max(m.Nota.numero_dps)).where(
        m.Nota.empresa_id == e.id, m.Nota.ambiente == e.ambiente, m.Nota.serie == e.serie)) or 0
    return max(maior + 1, e.numero_inicial or 1, minimo)


def montar(db: Session, e: m.Empresa, cliente: m.Cliente, servico: m.Servico, valor: Decimal,
           descricao: str | None, competencia: dt.date | None = None,
           substitui: m.Nota | None = None, cod_motivo="99", motivo="",
           retencoes: dict | None = None, extras: dict | None = None) -> tuple[D.DadosDPS, m.Nota]:
    # a data é a de Brasília: no servidor (UTC) o dia vira às 21h
    competencia = competencia or D.hoje()
    if competencia > D.hoje():
        raise ErroEmissao(["A data do serviço (competência) não pode ser depois de hoje."])
    numero = proximo_numero(db, e)
    sub = D.Substituicao(substitui.chave, cod_motivo, motivo) if substitui else None
    dados = D.DadosDPS(tp_amb=AMBIENTES[e.ambiente][1], serie=e.serie, numero=numero,
                       prestador=_prestador(e), tomador=_tomador(cliente),
                       servico=_servico(servico, e, valor, descricao or servico.descricao,
                                        bool(getattr(cliente, "retem_iss", False)), retencoes),
                       ver_aplic=config.ver_aplic, substituicao=sub, competencia=competencia,
                       ibscbs_trib_direto=AMBIENTES[e.ambiente][1] in config.ibscbs_trib_direto)
    aplicar_extras(dados.servico, extras)
    if (extras or {}).get("interm_cliente_id"):
        it = db.get(m.Cliente, int(extras["interm_cliente_id"]))
        if not it or it.empresa_id != e.id:
            raise ErroEmissao(["O intermediário escolhido não foi encontrado nos seus clientes."])
        dados.intermediario = _tomador(it)
    from .parametros_municipais import aplicar as aplicar_iss
    aplicar_iss(db, e, dados, da_nota=(retencoes or {}).get("aliquota_iss") not in (None, ""))
    erros = D.validar(dados)
    if not erros and config.validar_xsd:
        from .motor.esquema import problemas
        erros = problemas(D.leiaute(config.leiaute_dps).montar_dps(dados)[0], config.leiaute_dps)
    if erros:
        raise ErroEmissao(erros)
    nota = m.Nota(empresa_id=e.id, cliente_id=cliente.id, servico_id=servico.id, ambiente=e.ambiente,
                  leiaute=config.leiaute_dps, serie=e.serie, numero_dps=numero,
                  id_dps=D.id_dps(e.cod_municipio, e.cnpj, e.serie, numero),
                  descricao=dados.servico.descricao, valor=Decimal(valor),
                  competencia=competencia,
                  snapshot={"cliente": cliente.nome, "documento": cliente.documento or cliente.nif,
                            **({"cod_motivo": cod_motivo, "motivo": motivo} if substitui else {}),
                            **({"retencoes": limpar_retencoes(retencoes)} if limpar_retencoes(retencoes) else {}),
                            **({"extras": limpar_extras(extras)} if limpar_extras(extras) else {})},
                  substitui_id=substitui.id if substitui else None)
    return dados, nota


# ------------------------------------------------------------------ operações
def emitir(db: Session, e: m.Empresa, cliente: m.Cliente, servico: m.Servico, valor: Decimal,
           descricao: str | None = None, competencia: dt.date | None = None,
           substitui: m.Nota | None = None, cod_motivo="99", motivo="", retencoes: dict | None = None,
           extras: dict | None = None, marcas: dict | None = None) -> m.Nota:
    """marcas: origem, chave do pedido, quem criou/aprovou (gravadas junto com a reserva do número)."""
    if e.ambiente == "producao" and not producao_liberada(e):
        raise ErroEmissao(["A emissão em produção ainda não foi liberada para esta empresa."])
    if substitui and substitui.situacao != "autorizada":
        raise ErroEmissao(["Só é possível substituir uma nota autorizada."])
    dados, nota = montar(db, e, cliente, servico, valor, descricao, competencia, substitui, cod_motivo, motivo,
                         retencoes, extras)
    nota.situacao = "enviando"
    for campo, valor_ in (marcas or {}).items():
        setattr(nota, campo, valor_)
    db.add(nota)
    db.commit()     # reserva o número antes de falar com a Sefin

    try:
        with abrir_certificado(db, e) as cert:
            lei = D.leiaute(nota.leiaute)
            raiz, ident = lei.montar_dps(dados)
            nota.xml_dps = assinar(raiz, ident, cert)
            sefin = criar_sefin(e.ambiente, cert)
            res = sefin.emitir(nota.xml_dps, ident)
            # Número já usado por outra nota (emitida fora do app): pula para o seguinte.
            pulos = 0
            while res.situacao == "rejeitada" and pulos < 5 and sefin.consultar_dps(ident):
                pulos += 1
                nota.numero_dps = dados.numero = proximo_numero(db, e, minimo=dados.numero + 1)
                nota.id_dps = D.id_dps(e.cod_municipio, e.cnpj, e.serie, dados.numero)
                db.commit()
                raiz, ident = lei.montar_dps(dados)
                nota.xml_dps = assinar(raiz, ident, cert)
                res = sefin.emitir(nota.xml_dps, ident)
    except ErroEmissao:
        db.delete(nota)
        db.commit()
        raise
    _aplicar(nota, res)
    from .parametros_municipais import aprender
    aprender(e, dados, {x.codigo.upper() for x in res.erros})
    concluir_substituicao(db, nota)
    db.commit()
    return nota


EMITIDAS = ("autorizada", "substituida", "cancelada")


def concluir_substituicao(db: Session, nota: m.Nota):
    """Substituta autorizada: a nota original passa a 'substituida' (o portal já a substituiu)."""
    # a substituta foi autorizada em algum momento (mesmo que depois tenha sido substituída/cancelada)
    if nota.situacao not in EMITIDAS or not nota.substitui_id:
        return
    original = db.get(m.Nota, nota.substitui_id)
    if not original or original.situacao != "autorizada":
        return
    original.situacao = "substituida"
    snap = nota.snapshot or {}
    db.add(m.Evento(nota_id=original.id, tipo="substituicao", cod_motivo=snap.get("cod_motivo", "99"),
                    motivo=snap.get("motivo") or f"Substituída pela NFS-e nº {nota.numero_nfse or '—'}",
                    situacao="registrado"))


def corrigir_substituicoes(db: Session) -> int:
    """Conserta notas antigas: original ainda 'autorizada' com substituta já autorizada."""
    subs = db.scalars(select(m.Nota).where(m.Nota.situacao.in_(EMITIDAS), m.Nota.substitui_id.is_not(None))
                      .order_by(m.Nota.id)).all()
    n = 0
    for s in subs:
        orig = db.get(m.Nota, s.substitui_id)
        if orig and orig.situacao == "autorizada":
            concluir_substituicao(db, s)
            n += 1
    db.commit()
    return n


def _aplicar(nota: m.Nota, res):
    nota.tentativas = (nota.tentativas or 0) + res.tentativas
    if res.situacao == "autorizada" and nota.situacao != "autorizada" and not nota.email_situacao:
        nota.email_situacao = "pendente"      # o envio por e-mail ao cliente sai em segundo plano
    nota.situacao = res.situacao
    nota.erros = [{"codigo": x.codigo, "descricao": x.descricao, "mensagem": x.mensagem} for x in res.erros]
    if res.situacao == "autorizada":
        nota.chave = res.chave
        nota.xml_nfse = res.xml_nfse
        nota.numero_nfse = numero_nfse(res.xml_nfse)
        nota.autorizada_em = dt.datetime.now(dt.timezone.utc)


def numero_nfse(xml: bytes | None) -> str | None:
    if not xml:
        return None
    from lxml import etree
    el = etree.fromstring(xml).find(".//{%s}nNFSe" % D.NS)
    return el.text if el is not None else None


def op_simples_da_nota(nota: m.Nota) -> int | None:
    """opSimpNac informado na DPS original (lido do XML guardado)."""
    if not nota.xml_dps:
        return None
    from lxml import etree
    el = etree.fromstring(nota.xml_dps).find(".//{%s}opSimpNac" % D.NS)
    return int(el.text) if el is not None and el.text and el.text.isdigit() else None


def substituicao_restrita(nota: m.Nota, e: m.Empresa) -> bool:
    """
    Regra E0063 do portal: se a nota original foi emitida como ME/EPP (opSimpNac=3) e a empresa
    continua ME/EPP ou passou a MEI, a substituta não pode mudar dCompet, tomador (CPF/CNPJ/NIF) nem vServ.
    """
    original = op_simples_da_nota(nota)
    if original is None:
        original = e.op_simples
    return original == D.ME_EPP and e.op_simples in (D.MEI, D.ME_EPP)


REENVIAVEIS = ("rejeitada", "pendente", "enviando")


def problemas_e0063(antiga: m.Nota, e: m.Empresa, valor, competencia, documento) -> list[str]:
    """O que a substituta não pode mudar pela regra E0063 (lista vazia = ok)."""
    if not substituicao_restrita(antiga, e):
        return []
    p = []
    if Decimal(valor) != Decimal(antiga.valor):
        p.append("o valor do serviço")
    if competencia and competencia != antiga.competencia:
        p.append("a data de competência")
    if (antiga.snapshot or {}).get("documento") and documento != antiga.snapshot.get("documento"):
        p.append("o CPF/CNPJ do cliente")
    return p


def mensagem_e0063(p: list[str]) -> list[str]:
    return ["Pela regra do portal (E0063), empresa do Simples (ME/EPP) não pode mudar "
            + ", ".join(p) + " ao substituir uma nota.",
            "Para corrigir isso, cancele a nota original (se ainda estiver no prazo do município) "
            "e emita uma nova com os dados certos. Confirme antes com seu contador: há municípios, como o DF, que só "
            "preveem cancelamento de serviço não prestado ou de nota em duplicidade."]


def reenviar(db: Session, e: m.Empresa, nota: m.Nota, ajustes: dict | None = None,
             marcas: dict | None = None) -> m.Nota:
    """
    Reenvia uma nota que não foi emitida.
    - Pendente/enviando: pergunta ao portal se já virou nota; se não, reenvia o mesmo XML
      (mesmo número de DPS, para nunca gerar nota em duplicidade).
    - Recusada: o portal não registrou essa DPS, então monta de novo com os cadastros
      atuais e os ajustes informados, reaproveitando o número quando ele estiver livre.
      Se for a substituta de uma nota autorizada, continua vinculada a ela.
    """
    ajustes = {k: v for k, v in (ajustes or {}).items() if v not in (None, "")}
    if nota.situacao not in REENVIAVEIS:
        raise ErroEmissao(["Só notas recusadas ou aguardando o portal podem ser reenviadas."])
    if nota.situacao in ("pendente", "enviando"):
        if ajustes:
            raise ErroEmissao(["Esta nota ainda pode estar no portal: confira antes de alterar."])
        return atualizar_pendente(db, e, nota)
    if nota.ambiente != e.ambiente:
        raise ErroEmissao([f"Esta nota é do ambiente de {'produção' if nota.ambiente == 'producao' else 'testes'}. "
                           "Troque o ambiente em Minha empresa para reenviá-la."])
    snap = nota.snapshot or {}
    substitui = db.get(m.Nota, nota.substitui_id) if nota.substitui_id else None
    if substitui and substitui.situacao != "autorizada":
        raise ErroEmissao(["A nota que esta substituiria não está mais autorizada. Exclua este rascunho."])
    cod_motivo = ajustes.get("codigo") or snap.get("cod_motivo", "99")
    motivo = ajustes.get("motivo") or snap.get("motivo", "")
    if substitui and not 15 <= len(motivo.strip()) <= 255:
        raise ErroEmissao(["Informe o motivo da substituição (entre 15 e 255 caracteres)."])
    cliente = db.get(m.Cliente, ajustes.get("cliente_id", nota.cliente_id))
    servico = db.get(m.Servico, ajustes.get("servico_id", nota.servico_id))
    if not cliente or not servico or cliente.empresa_id != e.id or servico.empresa_id != e.id:
        raise ErroEmissao(["O cliente ou o serviço desta nota foi removido. Escolha outro ou exclua este rascunho."])
    valor = Decimal(ajustes.get("valor", nota.valor))
    descricao = ajustes.get("descricao", nota.descricao)
    competencia = ajustes.get("competencia", nota.competencia)
    if substitui:
        prob = problemas_e0063(substitui, e, valor, competencia, cliente.documento or cliente.nif)
        if prob:
            raise ErroEmissao(mensagem_e0063(prob))
    # confere antes (sem enviar nada); se faltar algo, a nota recusada continua como está
    retencoes = ajustes.get("retencoes") if "retencoes" in ajustes else snap.get("retencoes")
    extras = ajustes.get("extras") if "extras" in ajustes else snap.get("extras")
    montar(db, e, cliente, servico, valor, descricao, competencia, substitui, cod_motivo, motivo, retencoes, extras)
    db.delete(nota)     # a DPS recusada não existe no portal: libera o número para o reenvio
    db.flush()
    return emitir(db, e, cliente, servico, valor, descricao, competencia, substitui, cod_motivo, motivo, retencoes,
                  extras, marcas=marcas)


def excluir_rascunho(db: Session, nota: m.Nota):
    """Só nota recusada ou esperando aprovação: o portal não recebeu a DPS, não há nada fiscal a desfazer."""
    if nota.situacao not in ("rejeitada", "em_aprovacao"):
        raise ErroEmissao(["Só notas recusadas podem ser excluídas. Notas autorizadas se cancelam; "
                           "notas aguardando o portal precisam ser conferidas antes."])
    db.delete(nota)
    db.commit()


def atualizar_pendente(db: Session, e: m.Empresa, nota: m.Nota) -> m.Nota:
    """Para nota 'pendente': pergunta à Sefin se a DPS virou nota; se não, reenvia o mesmo XML."""
    if nota.ambiente == "producao" and not producao_liberada(e):
        raise ErroEmissao(["A emissão em produção ainda não foi liberada para esta empresa."])
    with abrir_certificado(db, e) as cert:
        sefin = criar_sefin(nota.ambiente, cert)   # o XML guardado é do ambiente da nota
        chave = sefin.consultar_dps(nota.id_dps)
        res = sefin.consultar_nfse(chave) if chave else sefin.emitir(nota.xml_dps, nota.id_dps)
    _aplicar(nota, res)
    concluir_substituicao(db, nota)   # antes faltava aqui: a original ficava "autorizada"
    db.commit()
    return nota


def descobrir_numeracao(db: Session, e: m.Empresa, aplicar: bool = True) -> dict:
    """
    Descobre o próximo número de DPS na série do Drux e, com `aplicar`, já grava na empresa.
    A série do Drux é a da empresa (padrão 1, faixa de webservice 1 a 49999); notas de
    outros canais (prefeitura, Emissor Web) só aparecem como informação.
    Se a Sefin não confirmar os números usados, nada é gravado e "confirmada" volta False.
    """
    from . import numeracao as N
    avisos, resumo = [], {}
    serie = e.serie if N.serie_do_app(e.serie) else config.serie_padrao
    with abrir_certificado(db, e) as cert:
        try:
            series = N.pelo_adn(criar_adn(e.ambiente, cert), e.cnpj,
                                pausa=0 if config.simular_sefin else 1.0, resumo=resumo)
            fonte = "adn"
        except Exception:   # ADN fora do ar ou sem permissão: segue só com a Sefin
            log.warning("Lista de notas do ADN indisponível", exc_info=True)
            series, fonte = {}, "sefin"
        info = series.setdefault(serie, {"ultimo": 0, "notas": 0})
        try:
            info["ultimo"] = N.pela_sefin(criar_sefin(e.ambiente, cert), e.cod_municipio, e.cnpj, serie, info["ultimo"])
            confirmada = True
        except Exception:
            log.warning("Consulta de DPS na Sefin falhou", exc_info=True)
            confirmada = False
    if not confirmada:
        aplicar = False
        avisos.append("O portal não respondeu à conferência da numeração agora, então mantivemos o número que já "
                      "estava. Tente de novo em alguns minutos, antes de emitir.")
    elif fonte == "sefin":
        avisos.append("A lista de notas do portal não está disponível agora, mas isso não impede a emissão: "
                      "conferimos a série do Drux número a número e a próxima DPS está certa.")
    # notas do próprio app ainda não distribuídas pelo portal também contam
    do_app = db.scalar(select(func.max(m.Nota.numero_dps)).where(
        m.Nota.empresa_id == e.id, m.Nota.ambiente == e.ambiente, m.Nota.serie == serie,
        m.Nota.situacao.notin_(("rejeitada",)))) or 0
    ultimo = max(info["ultimo"], do_app)
    lista = sorted(({"serie": k, "canal": v.pop("origem", None) or N.canal(k), "do_drux": k == serie, **v}
                    for k, v in series.items() if v["ultimo"] or k == serie),
                   key=lambda x: (not x["do_drux"], -x["ultimo"]))
    if any(not x["do_drux"] for x in lista):
        avisos.append("As outras séries da lista são de notas emitidas por outros canais (sistema da prefeitura, "
                      "site do Emissor Nacional ou outro programa). O Drux não usa essas séries: ele tem a sua própria.")
    if confirmada and fonte == "adn" and not resumo.get("notas_emitidas"):
        avisos.append(f"O portal não devolveu nenhuma nota emitida por este CNPJ neste ambiente "
                      f"({resumo.get('documentos', 0)} documento(s) lido(s)). A série do Drux foi conferida número a número.")
    if aplicar:
        e.serie, e.numero_inicial = serie, ultimo + 1
    db.commit()
    return {"fonte": fonte, "ambiente": e.ambiente, "series": lista, "avisos": avisos, "resumo": resumo,
            "aplicado": aplicar, "confirmada": confirmada, "serie": serie, "ultimo": ultimo, "proximo": ultimo + 1}


def trocar_ambiente(db: Session, e: m.Empresa, ambiente: str):
    """Guarda a numeração do ambiente que sai e recupera a do que entra."""
    if ambiente == e.ambiente:
        return
    mapa = dict(e.numeracao_ambientes or {})
    mapa[e.ambiente] = {"serie": e.serie, "numero_inicial": e.numero_inicial}
    destino = mapa.get(ambiente, {"serie": config.serie_padrao, "numero_inicial": 1})
    e.numeracao_ambientes = mapa
    e.ambiente, e.serie, e.numero_inicial = ambiente, destino["serie"], destino["numero_inicial"]
    db.commit()


def cancelar(db: Session, e: m.Empresa, nota: m.Nota, cod_motivo: str, motivo: str) -> m.Evento:
    if nota.situacao != "autorizada":
        raise ErroEmissao(["Só é possível cancelar uma nota autorizada."])
    if not 15 <= len(motivo.strip()) <= 255:
        raise ErroEmissao(["Explique o motivo do cancelamento (de 15 a 255 caracteres)."])
    with abrir_certificado(db, e) as cert:
        lei = D.leiaute(nota.leiaute)
        raiz, ident = lei.montar_cancelamento(AMBIENTES[e.ambiente][1], e.cnpj, nota.chave,
                                              cod_motivo, motivo.strip(), config.ver_aplic)
        xml = assinar(raiz, ident, cert)
        res = criar_sefin(e.ambiente, cert).registrar_evento(nota.chave, xml)
    ev = m.Evento(nota_id=nota.id, tipo="cancelamento", cod_motivo=cod_motivo, motivo=motivo.strip(),
                  situacao="registrado" if res.situacao == "ok" else "rejeitado",
                  xml_pedido=xml, xml_evento=res.xml_evento,
                  erros=[{"codigo": x.codigo, "mensagem": x.mensagem} for x in res.erros])
    db.add(ev)
    if res.situacao == "ok":
        nota.situacao = "cancelada"
    db.commit()
    if res.situacao != "ok":
        raise ErroEmissao([x.mensagem for x in res.erros] or ["O portal recusou o cancelamento."])
    return ev


def nome_arquivo(nota: m.Nota) -> str:
    """Nome (sem extensão) dos arquivos da nota: a chave de acesso, como no portal nacional."""
    return nota.chave or f"NFSe-{nota.numero_nfse or nota.id}"


def danfse(nota: m.Nota) -> bytes:
    from .motor import danfse as gerador
    if not nota.xml_nfse:
        raise ErroEmissao(["Esta nota ainda não foi autorizada."])
    marca = nota.situacao if nota.situacao in ("cancelada", "substituida") else None
    with tempfile.TemporaryDirectory() as pasta:
        xml, pdf = Path(pasta, "nfse.xml"), Path(pasta, "danfse.pdf")
        xml.write_bytes(nota.xml_nfse)
        gerador.gerar(xml, pdf, marca)
        return pdf.read_bytes()
