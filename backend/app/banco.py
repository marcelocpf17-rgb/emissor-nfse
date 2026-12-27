"""
Conta da empresa no Banco Inter: boletos das vendas e extrato.

O banco avisa quando um boleto é pago, mas o aviso não é assinado: ele só faz o Drux perguntar ao banco, e a baixa
usa a resposta do banco. O extrato confirma vendas e lançamentos; o que ele não reconhece espera a pessoa identificar.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import logging
import secrets
import threading
from collections import Counter
from decimal import Decimal

from sqlalchemy import or_, select

from . import emissao as E
from . import financeiro as F
from . import models as m
from . import operacoes as O
from .config import config
from .motor.inter import ErroInter, Inter, ler_arquivos
from .nota_automatica import agendar as agendar_nota
from .pendencias import hoje
from .seguranca import cofre

log = logging.getLogger("drux.banco")
MINIMO_BOLETO = Decimal("2.50")
DIAS_APOS_VENCIMENTO = 30           # o boleto ainda pode ser pago; depois o próprio banco cancela
INTERVALO = dt.timedelta(minutes=30)
SEM_RESPOSTA = dt.timedelta(minutes=15)
RELER_DIAS = 7                      # o banco pode incluir lançamentos com data de dias anteriores
_trava = threading.RLock()          # emissão e sincronização nunca ao mesmo tempo
_simulado = None


# ------------------------------------------------------------------ conexão
def conexao(db, empresa_id: int) -> m.ConexaoInter | None:
    return db.scalar(select(m.ConexaoInter).where(m.ConexaoInter.empresa_id == empresa_id))


def _sessao_simulada():
    global _simulado
    if _simulado is None:
        from .motor.inter_simulado import InterFalso
        _simulado = InterFalso()
    return _simulado


def criar_inter(client_id: str, segredo: str, cert: bytes, chave: bytes, conta: str | None) -> Inter:
    return Inter(client_id, segredo, cert, chave, conta, _sessao_simulada() if config.simular_sefin else None)


def abrir(con: m.ConexaoInter) -> Inter:
    if E.utc(con.validade) < m.agora():
        raise ErroInter("O certificado da integração com o Inter venceu. Gere outro no Internet Banking e envie em Minha empresa.")
    c = cofre()
    return criar_inter(c.decifrar(con.client_id_cifrado).decode(), c.decifrar(con.segredo_cifrado).decode(),
                       c.decifrar(con.certificado_cifrado), c.decifrar(con.chave_cifrada), con.conta)


def _exigir_conexao(ctx: O.Contexto) -> m.ConexaoInter:
    con = conexao(ctx.db, ctx.empresa.id)
    if not con:
        raise E.ErroEmissao(["Conecte a conta do Banco Inter em Minha empresa."])
    return con


def estado(ctx: O.Contexto) -> dict:
    O.exigir(ctx, "ver_financeiro")
    con = conexao(ctx.db, ctx.empresa.id)
    if not con:
        return {"conectado": False}
    M = m.Movimento
    pendentes = ctx.db.scalars(select(M.id).where(M.empresa_id == ctx.empresa.id, *_sem_identificacao())).all()
    return {"conectado": True, "conta": con.conta, "validade": E.utc(con.validade).isoformat(),
            "dias_restantes": (E.utc(con.validade) - m.agora()).days, "aviso_ligado": con.aviso_ligado,
            "extrato_desde": con.extrato_desde.isoformat(),
            "extrato_em": E.utc(con.extrato_em).isoformat() if con.extrato_em else None,
            "saldo": str(con.saldo) if con.saldo is not None else None, "erro": con.erro,
            "a_identificar": len(pendentes)}


def conectar(ctx: O.Contexto, client_id: str, segredo: str, arquivos: list[bytes], conta: str | None,
             desde: dt.date | None) -> dict:
    """Confere as chaves no banco antes de guardar. Reenviar troca as chaves e mantém o histórico."""
    O.exigir(ctx, "empresa")
    desde = desde or hoje().replace(day=1)
    if not hoje() - dt.timedelta(days=89) <= desde <= hoje():
        raise E.ErroEmissao(["O extrato pode ser trazido a partir de no máximo 89 dias atrás."])
    conta = "".join(c for c in conta or "" if c.isdigit()).lstrip("0") or None
    client_id, segredo = client_id.strip(), segredo.strip()
    try:
        cert, chave, validade = ler_arquivos(arquivos)
        with criar_inter(client_id, segredo, cert, chave, conta) as api:
            api.saldo()
    except ErroInter as ex:
        raise E.ErroEmissao([str(ex)])
    c, con = cofre(), conexao(ctx.db, ctx.empresa.id)
    if not con:
        con = m.ConexaoInter(empresa_id=ctx.empresa.id, segredo_aviso=secrets.token_urlsafe(32), extrato_desde=desde)
        ctx.db.add(con)
    con.client_id_cifrado, con.segredo_cifrado = c.cifrar(client_id.encode()), c.cifrar(segredo.encode())
    con.certificado_cifrado, con.chave_cifrada = c.cifrar(cert), c.cifrar(chave)
    con.validade, con.conta, con.criado_por = validade, conta, ctx.usuario.id
    con.consentimento_em, con.aviso_ligado, con.erro = m.agora(), False, None
    E.registrar(ctx.db, "inter_conectado", ctx.empresa.id, ctx.usuario.id, ctx.ip)
    ctx.db.commit()
    sincronizar(ctx.db, con)
    return estado(ctx)


def desconectar(ctx: O.Contexto):
    """Apaga as chaves. Boletos já emitidos continuam valendo no banco."""
    O.exigir(ctx, "empresa")
    with _trava:
        ctx.db.delete(_exigir_conexao(ctx))
        E.registrar(ctx.db, "inter_desconectado", ctx.empresa.id, ctx.usuario.id, ctx.ip)
        ctx.db.commit()


# ------------------------------------------------------------------ boletos
def boleto_saida(b: m.Boleto) -> dict:
    return {"id": b.id, "venda_id": b.venda_id, "situacao": b.situacao, "valor": str(b.valor),
            "vencimento": b.vencimento.isoformat(), "linha_digitavel": b.linha_digitavel, "pix": b.pix_copia_cola,
            "recebido_em": b.recebido_em.isoformat() if b.recebido_em else None,
            "valor_recebido": str(b.valor_recebido) if b.valor_recebido is not None else None,
            "aberto": b.situacao in F.BOLETO_ABERTO, "cancelando": bool(b.cancelamento_em),
            "pdf": bool(b.codigo_solicitacao and b.linha_digitavel)}


def boletos_da_venda(ctx: O.Contexto, venda_id: int) -> list[dict]:
    O.exigir(ctx, "ver")
    v = F.venda_da_empresa(ctx, venda_id)
    q = select(m.Boleto).where(m.Boleto.venda_id == v.id).order_by(m.Boleto.id.desc())
    return [boleto_saida(b) for b in ctx.db.scalars(q)]


def boleto_da_empresa(ctx: O.Contexto, id_: int) -> m.Boleto:
    return O._do_tenant(ctx, m.Boleto, id_)


def _pagador(c: m.Cliente) -> dict:
    doc, cep = c.documento or "", "".join(x for x in c.cep or "" if x.isdigit())
    faltam = [nome for ok, nome in (
        (len(doc) in (11, 14), "CPF ou CNPJ"), (len(cep) == 8, "CEP"), (c.logradouro, "endereço"),
        (c.cidade, "cidade"), (c.uf and len(c.uf) == 2, "estado")) if not ok]
    if c.cod_pais != "BR":
        raise E.ErroEmissao(["O boleto só pode ser emitido para cliente com endereço no Brasil."])
    if faltam:
        raise E.ErroEmissao([f"Para emitir o boleto, complete no cadastro do cliente: {', '.join(faltam)}."])
    dados = {"cpfCnpj": doc, "tipoPessoa": "FISICA" if len(doc) == 11 else "JURIDICA", "nome": c.nome[:100],
             "endereco": c.logradouro[:100], "numero": (c.numero or "")[:10], "complemento": (c.complemento or "")[:30],
             "bairro": (c.bairro or "")[:60], "cidade": c.cidade[:60], "uf": c.uf.upper(), "cep": cep}
    return {k: x for k, x in dados.items() if x}


def emitir_boleto(ctx: O.Contexto, venda_id: int, vencimento: dt.date, valor: Decimal | None, encargos: bool) -> m.Boleto:
    """encargos: multa de 2% e juros de 1% ao mês depois do vencimento."""
    O.exigir(ctx, "financeiro")
    db, v, con = ctx.db, F.venda_da_empresa(ctx, venda_id), _exigir_conexao(ctx)
    valor = valor if valor is not None else v.valor
    if vencimento < hoje():
        raise E.ErroEmissao(["O vencimento do boleto não pode ser no passado."])
    if not MINIMO_BOLETO <= valor <= v.valor:
        raise E.ErroEmissao(["O valor do boleto vai de R$ 2,50 até o valor da venda."])
    corpo = {"valorNominal": float(valor), "dataVencimento": vencimento.isoformat(),
             "numDiasAgenda": DIAS_APOS_VENCIMENTO, "pagador": _pagador(v.cliente),
             "formasRecebimento": ["BOLETO", "PIX"],
             "mensagem": {"linha1": " ".join(v.descricao.split())[:78]}}
    if v.numero_pedido:
        corpo["mensagem"]["linha2"] = f"Pedido {v.numero_pedido}"
    if encargos:
        corpo |= {"multa": {"codigo": "PERCENTUAL", "taxa": 2}, "mora": {"codigo": "TAXAMENSAL", "taxa": 1}}
    with _trava:
        db.refresh(v)
        if v.cancelada_em or v.recebido_em:
            raise E.ErroEmissao(["Só vendas em aberto podem ter boleto."])
        if F.boleto_aberto(db, v):
            raise E.ErroEmissao(["Esta venda já tem um boleto em aberto."])
        # gravado antes do envio: se a resposta se perder, o Drux ainda sabe o que procurar no banco
        b = m.Boleto(empresa_id=v.empresa_id, venda_id=v.id, seu_numero=f"V{v.id}-{secrets.token_hex(3).upper()}",
                     situacao="CONFIRMANDO", valor=valor, vencimento=vencimento, criado_por=ctx.usuario.id)
        venc_antes, v.vencimento = v.vencimento, vencimento
        db.add(b)
        E.registrar(db, "boleto_emitido", ctx.empresa.id, ctx.usuario.id, ctx.ip, f"venda={v.id} valor={valor}")
        db.commit()
        try:
            with abrir(con) as api:
                b.codigo_solicitacao = api.emitir({"seuNumero": b.seu_numero, **corpo})
                b.situacao = "EM_PROCESSAMENTO"
                db.commit()
                _conferir(db, api, b)
        except ErroInter as ex:
            if not b.codigo_solicitacao and not ex.incerto:
                b.situacao, v.vencimento = "FALHA_EMISSAO", venc_antes
                db.commit()
                raise E.ErroEmissao([str(ex)])
            log.warning("boleto %s ainda sem confirmação do banco: %s", b.id, ex)
    return b


def cancelar_boleto(ctx: O.Contexto, b: m.Boleto) -> m.Boleto:
    O.exigir(ctx, "financeiro")
    con = _exigir_conexao(ctx)
    with _trava:
        try:
            with abrir(con) as api:
                _conferir(ctx.db, api, b)         # pode ter sido pago agora há pouco
                if b.situacao not in F.BOLETO_ABERTO:
                    return b
                if not b.codigo_solicitacao:
                    raise ErroInter("O banco ainda está confirmando este boleto. Tente cancelar em alguns minutos.")
                api.cancelar(b.codigo_solicitacao, "Cancelado pelo emissor")
                b.cancelamento_em = m.agora()
                E.registrar(ctx.db, "boleto_cancelado", ctx.empresa.id, ctx.usuario.id, ctx.ip, f"boleto={b.id}")
                ctx.db.commit()
                try:
                    _conferir(ctx.db, api, b)
                except ErroInter:
                    pass                          # o cancelamento já foi pedido; a próxima conferência confirma
        except ErroInter as ex:
            raise E.ErroEmissao([str(ex)])
    return b


def pdf_boleto(ctx: O.Contexto, b: m.Boleto) -> bytes:
    O.exigir(ctx, "ver")
    con = _exigir_conexao(ctx)
    if not b.codigo_solicitacao:
        raise E.ErroEmissao(["O banco ainda está confirmando este boleto."])
    try:
        with abrir(con) as api:
            return api.pdf(b.codigo_solicitacao)
    except ErroInter as ex:
        raise E.ErroEmissao([str(ex)])


def _conferir(db, api: Inter, b: m.Boleto):
    """Atualiza o boleto com o que o banco responde e, se foi pago, dá baixa na venda."""
    if b.codigo_solicitacao:
        d = api.cobranca(b.codigo_solicitacao)
    else:
        d = api.procurar(b.seu_numero, b.vencimento)
        if not d:
            if m.agora() - E.utc(b.criado_em) > SEM_RESPOSTA:
                b.situacao = "FALHA_EMISSAO"
                db.commit()
            return
    cob, bol, pix = d.get("cobranca") or {}, d.get("boleto") or {}, d.get("pix") or {}
    b.codigo_solicitacao = b.codigo_solicitacao or cob.get("codigoSolicitacao")
    if bol.get("linhaDigitavel") and not b.linha_digitavel:
        # Num teste real o boleto só apareceu no DDA do pagador depois do PDF. A documentação do Inter não liga uma coisa
        # à outra, mas pedir o PDF logo que o boleto é registrado não muda nada nele e tira a dúvida.
        try:
            api.pdf(b.codigo_solicitacao)
        except ErroInter as ex:
            log.warning("PDF do boleto %s não gerado ainda: %s", b.id, ex)
    b.situacao, antes = cob.get("situacao") or b.situacao, b.situacao
    b.nosso_numero = bol.get("nossoNumero") or b.nosso_numero
    b.linha_digitavel = bol.get("linhaDigitavel") or b.linha_digitavel
    b.txid, b.pix_copia_cola = pix.get("txid") or b.txid, pix.get("pixCopiaECola") or b.pix_copia_cola
    b.conferido_em = m.agora()
    if b.situacao == "RECEBIDO" and antes != "RECEBIDO":
        b.recebido_em = min(dt.date.fromisoformat((cob.get("dataSituacao") or hoje().isoformat())[:10]), hoje())
        b.valor_recebido = Decimal(str(cob.get("valorTotalRecebido") or b.valor))
        v = b.venda
        if not v.recebido_em and not v.cancelada_em:
            v.recebido_em, v.valor_recebido = b.recebido_em, b.valor_recebido
            agendar_nota(db, v)
        E.registrar(db, "boleto_pago", b.empresa_id, None, None, f"boleto={b.id} venda={b.venda_id}")
    db.commit()


# ------------------------------------------------------------------ sincronização
def _a_conferir(empresa_id: int):
    """Os abertos e, por alguns dias, os encerrados: um pagamento feito no último dia pode ser compensado depois."""
    B = m.Boleto
    return select(B).where(B.empresa_id == empresa_id, or_(
        B.situacao.in_(F.BOLETO_ABERTO),
        B.situacao.in_(("CANCELADO", "EXPIRADO", "MARCADO_RECEBIDO"))
        & (B.vencimento > hoje() - dt.timedelta(days=DIAS_APOS_VENCIMENTO + 5))
        & (B.conferido_em < m.agora() - dt.timedelta(hours=12))))


def _conferir_boletos(db, api: Inter, boletos):
    for b in boletos:
        try:
            _conferir(db, api, b)
        except ErroInter as ex:
            db.rollback()
            if ex.incerto:
                raise                        # banco fora do ar: não adianta insistir nos outros
            log.warning("boleto %s não conferido: %s", b.id, ex)


def _pessoa(entrada: bool, d: dict) -> tuple[str | None, str | None]:
    nomes = ("nomePagador", "nomeEmpresaPagador", "nome") if entrada else (
        "nomeRecebedor", "nomeEmpresaRecebedor", "nomeDestinatario", "empresaEmissora", "estabelecimento", "nome")
    docs = ("cpfCnpjPagador", "cpfCnpj") if entrada else ("cpfCnpjRecebedor", "cpfCnpj")
    return (next((str(d[k])[:200] for k in nomes if d.get(k)), None),
            next(("".join(c for c in str(d[k]) if c.isalnum() or c == "*")[:20] for k in docs if d.get(k)), None))


def _linhas_do_historico(db, empresa_id: int) -> Counter:
    """Linhas do extrato trazidas por arquivo (historico.py). A que pagou várias vendas foi dividida em partes: soma de volta."""
    M, linhas = m.Movimento, {}
    for x in db.scalars(select(M).where(M.empresa_id == empresa_id, M.importacao.is_not(None))):
        k = x.id_transacao.split("#")[0]
        dia, entrada, valor = linhas.get(k, (x.data.isoformat(), x.entrada, F.ZERO))
        linhas[k] = (dia, entrada, valor + x.valor)
    return Counter(linhas.values())


def _ler_extrato(db, api: Inter, con: m.ConexaoInter):
    fim, M = hoje(), m.Movimento
    inicio = con.extrato_desde
    if con.extrato_em:
        inicio = max(inicio, E.utc(con.extrato_em).date() - dt.timedelta(days=RELER_DIAS))
    linhas = []
    while inicio <= fim:
        ate = min(fim, inicio + dt.timedelta(days=89))
        linhas += api.extrato(inicio, ate)
        inicio = ate + dt.timedelta(days=1)
    saldo = Decimal(str(api.saldo().get("disponivel") or 0)).quantize(F.ZERO)
    # daqui em diante só o banco de dados: nenhuma espera pela rede com a gravação aberta
    vistos = set(db.scalars(select(M.id_transacao).where(M.empresa_id == con.empresa_id)))
    iguais, do_historico = Counter(), _linhas_do_historico(db, con.empresa_id)
    regras_ = db.scalars(select(m.RegraExtrato).where(m.RegraExtrato.empresa_id == con.empresa_id)).all()
    for t in linhas:
        dia, valor = t["dataTransacao"][:10], abs(Decimal(str(t["valor"])))
        id_ = t.get("idTransacao")
        if not id_:       # sem identificador: a posição entre os lançamentos iguais do mesmo dia faz esse papel
            base = "|".join(str(t.get(k)) for k in ("dataTransacao", "tipoOperacao", "valor", "titulo", "descricao"))
            iguais[base] += 1
            id_ = "sem-id-" + hashlib.sha256(f"{base}|{iguais[base]}".encode()).hexdigest()[:40]
        id_ = str(id_)[:120]
        if id_ in vistos or not valor:
            continue
        vistos.add(id_)
        det, entrada = t.get("detalhes") or {}, t.get("tipoOperacao") == "C"
        if do_historico[(dia, entrada, valor)] > 0:      # já veio no arquivo do histórico, com outro identificador
            do_historico[(dia, entrada, valor)] -= 1
            continue
        pessoa, documento = _pessoa(entrada, det)
        x = M(empresa_id=con.empresa_id, id_transacao=id_, data=dt.date.fromisoformat(dia), entrada=entrada, valor=valor,
              titulo=(t.get("titulo") or "Movimentação")[:200], descricao=(t.get("descricao") or "")[:300] or None,
              pessoa=pessoa, documento=documento)
        db.add(x)
        if entrada:
            _ligar_ao_boleto(db, x, det)
        if not x.venda_id:
            _aplicar_regras(db, x, regras_)
    con.saldo, con.extrato_em = saldo, m.agora()
    db.commit()


def _ligar_ao_boleto(db, x: m.Movimento, det: dict):
    B = m.Boleto
    chaves = [col == str(det[k]) for col, k in ((B.nosso_numero, "nossoNumero"), (B.seu_numero, "seuNumero"),
                                               (B.txid, "txId"), (B.codigo_solicitacao, "codigoSolicitacao")) if det.get(k)]
    b = chaves and db.scalar(select(B).where(B.empresa_id == x.empresa_id, B.situacao == "RECEBIDO", or_(*chaves)))
    if b and not b.venda.cancelada_em and not db.scalar(select(m.Movimento.id).where(m.Movimento.venda_id == b.venda_id)):
        x.venda_id = b.venda_id


def sincronizar(db, con: m.ConexaoInter) -> m.ConexaoInter:
    """Confere os boletos abertos e lê o extrato. O erro fica guardado na conexão, para aparecer na tela."""
    with _trava:
        db.refresh(con)
        con.tentado_em = m.agora()
        db.commit()
        try:
            with abrir(con) as api:
                if config.url_publica and not con.aviso_ligado:
                    try:
                        api.ligar_aviso(f"{config.url_publica.rstrip('/')}/api/inter/aviso/{con.segredo_aviso}")
                        con.aviso_ligado = True
                        db.commit()
                    except ErroInter as ex:       # sem o aviso, a conferência periódica continua valendo
                        log.warning("aviso de pagamento não ligado (empresa %s): %s", con.empresa_id, ex)
                _conferir_boletos(db, api, db.scalars(_a_conferir(con.empresa_id).order_by(m.Boleto.conferido_em).limit(80)).all())
                con.boletos_em = m.agora()
                _ler_extrato(db, api, con)
            con.erro = None
        except ErroInter as ex:
            db.rollback()
            con.erro = str(ex)[:500]
        except Exception:
            db.rollback()
            log.exception("sincronização com o Inter falhou (empresa %s)", con.empresa_id)
            con.erro = "Não foi possível ler os dados do Inter agora. O Drux vai tentar de novo."
        db.commit()
    return con


def rodada(db):
    """Passada do segundo plano: sincroniza as conexões cuja hora chegou."""
    limite = m.agora() - INTERVALO
    for con in db.scalars(select(m.ConexaoInter)).all():
        if not con.tentado_em or E.utc(con.tentado_em) < limite:
            sincronizar(db, con)


def atualizar(ctx: O.Contexto) -> dict:
    O.exigir(ctx, "ver_financeiro")
    con = _exigir_conexao(ctx)
    if not con.tentado_em or m.agora() - E.utc(con.tentado_em) > dt.timedelta(seconds=30):
        sincronizar(ctx.db, con)
    return estado(ctx)


def aviso_recebido(segredo: str, codigos: list[str]):
    """O banco avisou de uma mudança: pergunta a ele a situação dos boletos citados."""
    from .db import Sessao
    with Sessao() as db:
        con = db.scalar(select(m.ConexaoInter).where(m.ConexaoInter.segredo_aviso == segredo))
        if not con:
            return
        with _trava:
            boletos = db.scalars(select(m.Boleto).where(
                m.Boleto.empresa_id == con.empresa_id, m.Boleto.situacao != "RECEBIDO",
                m.Boleto.codigo_solicitacao.in_(codigos))).all()
            if boletos:
                try:
                    with abrir(con) as api:
                        _conferir_boletos(db, api, boletos)
                except ErroInter as ex:
                    log.warning("aviso do Inter não conferido (empresa %s): %s", con.empresa_id, ex)


def alertas(db, e: m.Empresa) -> list[str]:
    con = conexao(db, e.id)
    if not con:
        return []
    dias, saida = (E.utc(con.validade) - m.agora()).days, []
    if dias < 0:
        saida.append("O certificado da integração com o Inter venceu: os boletos e o extrato pararam de atualizar.")
    elif dias <= 30:
        saida.append(f"O certificado da integração com o Inter vence em {dias} dias. Gere outro no Internet Banking.")
    marcados = db.scalars(select(m.Boleto.id).join(m.Boleto.venda).where(
        m.Boleto.empresa_id == e.id, m.Boleto.situacao == "MARCADO_RECEBIDO", m.Venda.recebido_em.is_(None),
        m.Venda.cancelada_em.is_(None))).all()
    if marcados:
        saida.append(f"{len(marcados)} boleto(s) marcado(s) como recebido(s) à mão no Inter. Confirme a baixa em Vendas.")
    return saida


# ------------------------------------------------------------------ extrato
def _sem_identificacao():
    return m.Movimento.venda_id.is_(None), m.Movimento.lancamento_id.is_(None), m.Movimento.ignorado.is_(False)


def movimento_da_empresa(ctx: O.Contexto, id_: int) -> m.Movimento:
    return O._do_tenant(ctx, m.Movimento, id_)


def movimento_saida(db, x: m.Movimento) -> dict:
    ligado = nota = None
    if x.venda_id:
        v = db.get(m.Venda, x.venda_id)
        ligado = f"Venda{f' do pedido {v.numero_pedido}' if v.numero_pedido else ''}: {v.cliente.nome}"
        nota = F.situacao_da_nota(v, F.notas_das_vendas(db, db.get(m.Empresa, x.empresa_id), [v.id]).get(v.id))
    elif x.lancamento_id:
        y = db.get(m.Lancamento, x.lancamento_id)
        ligado = f"{y.descricao} ({y.categoria})"
    boleto = x.venda_id and db.scalar(select(m.Boleto.id).where(m.Boleto.venda_id == x.venda_id, m.Boleto.situacao == "RECEBIDO"))
    return {"id": x.id, "data": x.data.isoformat(), "entrada": x.entrada, "valor": str(x.valor), "titulo": x.titulo,
            "descricao": x.descricao, "pessoa": x.pessoa, "ligado": ligado, "ignorado": x.ignorado,
            "pelo_boleto": bool(boleto), "venda_id": x.venda_id, "nota": nota}


def listar_movimentos(ctx: O.Contexto, mes: str, so_pendentes: bool) -> list[dict]:
    """Do mês, ou todos os que ainda esperam identificação."""
    O.exigir(ctx, "ver_financeiro")
    M, (ini, fim) = m.Movimento, F.periodo(mes)
    cond = _sem_identificacao() if so_pendentes else (M.data.between(ini, fim),)
    q = select(M).where(M.empresa_id == ctx.empresa.id, *cond).order_by(M.data.desc(), M.id.desc()).limit(500)
    return [movimento_saida(ctx.db, x) for x in ctx.db.scalars(q)]


def opcoes(ctx: O.Contexto, x: m.Movimento) -> list[dict]:
    """
    Vendas e lançamentos que esta linha pode confirmar: os em aberto, e os já baixados à mão com o mesmo valor e data
    próxima. As prováveis (mesmo valor ou mesmo cliente) vêm primeiro.
    """
    O.exigir(ctx, "ver_financeiro")
    db, V, L, M, perto = ctx.db, m.Venda, m.Lancamento, m.Movimento, (x.data - dt.timedelta(days=5), x.data + dt.timedelta(days=5))
    saida = []
    if x.entrada:
        ligadas = select(M.venda_id).where(M.empresa_id == x.empresa_id, M.venda_id.is_not(None))
        com_boleto = select(m.Boleto.venda_id).where(m.Boleto.empresa_id == x.empresa_id, m.Boleto.situacao.in_(F.BOLETO_ABERTO))
        vendas = db.scalars(select(V).where(
                V.empresa_id == x.empresa_id, V.cancelada_em.is_(None), V.id.not_in(ligadas), V.id.not_in(com_boleto),
                or_(V.recebido_em.is_(None), (V.valor_recebido == x.valor) & V.recebido_em.between(*perto)))
                .order_by(V.vencimento.desc()).limit(200)).all()
        notas = F.notas_das_vendas(db, ctx.empresa, [v.id for v in vendas])
        for v in vendas:
            saida.append({"tipo": "venda", "id": v.id, "texto": v.cliente.nome, "pedido": v.numero_pedido,
                          "valor": str(v.valor), "vencimento": v.vencimento.isoformat(), "baixado": bool(v.recebido_em),
                          "nota": notas[v.id].numero_nfse if v.id in notas else None,
                          "provavel": v.valor == x.valor or v.valor_recebido == x.valor
                          or bool(x.documento and x.documento == v.cliente.documento)})
    ligados = select(M.lancamento_id).where(M.empresa_id == x.empresa_id, M.lancamento_id.is_not(None))
    for y in db.scalars(select(L).where(
            L.empresa_id == x.empresa_id, L.tipo == ("receita" if x.entrada else "despesa"), L.id.not_in(ligados),
            or_(L.pago_em.is_(None) & (L.vencimento <= x.data + dt.timedelta(days=45)),
                (L.valor == x.valor) & L.pago_em.between(*perto))).order_by(L.vencimento.desc()).limit(200)):
        saida.append({"tipo": "lancamento", "id": y.id, "texto": y.descricao, "pedido": None, "valor": str(y.valor),
                      "vencimento": y.vencimento.isoformat(), "baixado": bool(y.pago_em), "provavel": y.valor == x.valor})
    return sorted(saida, key=lambda o: not o["provavel"])


def _livre(ctx: O.Contexto, x: m.Movimento):
    O.exigir(ctx, "financeiro")
    if x.venda_id or x.lancamento_id or x.ignorado:
        raise E.ErroEmissao(["Este movimento já foi identificado. Desfaça antes de mudar."])


def ligar_venda(ctx: O.Contexto, x: m.Movimento, venda_id: int) -> m.Movimento:
    _livre(ctx, x)
    v = F.venda_da_empresa(ctx, venda_id)
    if not x.entrada:
        raise E.ErroEmissao(["Só uma entrada pode confirmar o recebimento de uma venda."])
    if ctx.db.scalar(select(m.Movimento.id).where(m.Movimento.venda_id == v.id)):
        raise E.ErroEmissao(["Esta venda já está ligada a outro movimento do extrato."])
    if not v.recebido_em:
        F.receber(ctx, v, x.data, x.valor)
        x.deu_baixa = True
    x.venda_id = v.id
    if x.deu_baixa:
        agendar_nota(ctx.db, v)
    ctx.db.commit()
    return x


def ligar_lancamento(ctx: O.Contexto, x: m.Movimento, lancamento_id: int) -> m.Movimento:
    """O lançamento em aberto passa a pago, com a data e o valor que saíram (ou entraram) de verdade."""
    _livre(ctx, x)
    y = F.lancamento_da_empresa(ctx, lancamento_id)
    if (y.tipo == "receita") != x.entrada:
        raise E.ErroEmissao(["Entrada confirma receita, e saída confirma despesa."])
    if ctx.db.scalar(select(m.Movimento.id).where(m.Movimento.lancamento_id == y.id)):
        raise E.ErroEmissao(["Este lançamento já está ligado a outro movimento do extrato."])
    if not y.pago_em:
        x.deu_baixa, x.valor_antes = True, y.valor
        y.pago_em, y.valor = x.data, x.valor
    x.lancamento_id = y.id
    ctx.db.commit()
    return x


def _criar_lancamento(db, x: m.Movimento, descricao: str, categoria: str, usuario_id: int | None):
    y = m.Lancamento(empresa_id=x.empresa_id, tipo="receita" if x.entrada else "despesa", descricao=descricao,
                     categoria=categoria, pessoa=x.pessoa, valor=x.valor, vencimento=x.data, pago_em=x.data,
                     criado_por=usuario_id)
    db.add(y)
    db.flush()
    x.lancamento_id, x.criou_lancamento = y.id, True


def _texto(x: m.Movimento) -> str:
    return " ".join(filter(None, (x.pessoa, x.titulo, x.descricao)))


def _aplicar_regras(db, x: m.Movimento, regras: list[m.RegraExtrato]):
    regra = next((r for r in regras if r.entrada == x.entrada and r.texto.casefold() in _texto(x).casefold()), None)
    if not regra:
        return
    # já existe um lançamento parecido, digitado à mão: a pessoa decide, para não contar em dobro
    L, folga = m.Lancamento, dt.timedelta(days=5)
    ligados = select(m.Movimento.lancamento_id).where(m.Movimento.lancamento_id.is_not(None))
    if db.scalar(select(L.id).where(
            L.empresa_id == x.empresa_id, L.tipo == ("receita" if x.entrada else "despesa"), L.valor == x.valor,
            L.id.not_in(ligados), or_(L.pago_em.is_(None), L.pago_em.between(x.data - folga, x.data + folga))).limit(1)):
        return
    _criar_lancamento(db, x, regra.descricao, regra.categoria, regra.criado_por)


def lancar(ctx: O.Contexto, x: m.Movimento, descricao: str, categoria: str, sempre: str | None = None) -> m.Movimento:
    """
    Cria a despesa ou a receita a partir da linha do extrato. Com `sempre`, as outras linhas que esperam identificação
    e têm esse texto, e as próximas, entram do mesmo jeito.
    """
    _livre(ctx, x)
    db, M, R = ctx.db, m.Movimento, m.RegraExtrato
    sempre = " ".join((sempre or "").split())
    if sempre and sempre.casefold() not in _texto(x).casefold():
        raise E.ErroEmissao(["O texto da regra precisa aparecer neste movimento."])
    _criar_lancamento(db, x, descricao, categoria, ctx.usuario.id)
    if sempre:
        r = next((r for r in db.scalars(select(R).where(R.empresa_id == x.empresa_id, R.entrada == x.entrada))
                  if r.texto.casefold() == sempre.casefold()), None)
        if not r:
            r = R(empresa_id=x.empresa_id, entrada=x.entrada, texto=sempre)
            db.add(r)
        r.descricao, r.categoria, r.criado_por = descricao, categoria, ctx.usuario.id
        for outro in db.scalars(select(M).where(M.empresa_id == x.empresa_id, *_sem_identificacao())).all():
            _aplicar_regras(db, outro, [r])
    db.commit()
    return x


def listar_regras(ctx: O.Contexto) -> list[dict]:
    O.exigir(ctx, "ver_financeiro")
    R = m.RegraExtrato
    return [{"id": r.id, "texto": r.texto, "entrada": r.entrada, "descricao": r.descricao, "categoria": r.categoria}
            for r in ctx.db.scalars(select(R).where(R.empresa_id == ctx.empresa.id).order_by(R.texto))]


def excluir_regra(ctx: O.Contexto, id_: int):
    """Os lançamentos já feitos por ela ficam."""
    O.exigir(ctx, "financeiro")
    ctx.db.delete(O._do_tenant(ctx, m.RegraExtrato, id_))
    ctx.db.commit()


def ignorar(ctx: O.Contexto, x: m.Movimento) -> m.Movimento:
    _livre(ctx, x)
    x.ignorado = True
    ctx.db.commit()
    return x


def desfazer(ctx: O.Contexto, x: m.Movimento) -> m.Movimento:
    O.exigir(ctx, "financeiro")
    db = ctx.db
    if x.venda_id:
        if movimento_saida(db, x)["pelo_boleto"]:
            raise E.ErroEmissao(["Este movimento é o pagamento de um boleto, confirmado pelo banco."])
        if x.deu_baixa:
            F.receber(ctx, db.get(m.Venda, x.venda_id), None)
    elif x.lancamento_id:
        y = db.get(m.Lancamento, x.lancamento_id)
        if x.criou_lancamento:
            db.delete(y)
        elif x.deu_baixa:
            y.pago_em, y.valor = None, x.valor_antes
    x.venda_id = x.lancamento_id = x.valor_antes = None
    x.ignorado = x.deu_baixa = x.criou_lancamento = False
    db.commit()
    return x
