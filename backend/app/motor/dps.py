"""
Montagem da DPS (Declaração de Prestação de Serviço) e do pedido de evento.

O leiaute muda sem aviso (em 07/12/2026 a Sefin passou de 1.01 para 1.02 no
meio do dia). Por isso cada versão tem sua própria função de montagem,
registrada em LEIAUTES. Para uma versão nova: copiar a função, ajustar a
ordem/campos e registrar; a versão em uso vem da configuração, sem mexer no
resto do app.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Callable, Optional

from lxml import etree

from .ibscbs import problemas_cindop

NS = "http://www.sped.fazenda.gov.br/nfse"
FUSO_BRASILIA = dt.timezone(dt.timedelta(hours=-3))
COD_BRASILIA = "5300108"

# opSimpNac: 1 = não optante, 2 = MEI, 3 = ME/EPP
NAO_OPTANTE, MEI, ME_EPP = 1, 2, 3
# tpRetISSQN: 1 = não retido, 2 = retido pelo tomador, 3 = retido pelo intermediário
NAO_RETIDO = 1


# ------------------------------------------------------------------ dados
@dataclass
class Prestador:
    cnpj: str
    cod_municipio: str
    op_simples: int                      # 1, 2 ou 3
    reg_ap_trib_sn: Optional[int] = None  # só para ME/EPP (1, 2 ou 3)
    reg_esp_trib: int = 0
    inscricao_municipal: Optional[str] = None
    informar_im: bool = False            # E0120: IM só quando o município pede
    fone: Optional[str] = None
    email: Optional[str] = None


@dataclass
class Tomador:
    nome: str
    documento: Optional[str] = None      # CPF (11) ou CNPJ (14, pode ser alfanumérico)
    nif: Optional[str] = None            # tomador no exterior
    cod_pais: Optional[str] = None       # ISO 2 letras, para exterior
    cod_municipio: Optional[str] = None
    cep: Optional[str] = None
    cod_postal_ext: Optional[str] = None
    cidade_ext: Optional[str] = None
    estado_ext: Optional[str] = None
    logradouro: Optional[str] = None
    numero: Optional[str] = None
    complemento: Optional[str] = None
    bairro: Optional[str] = None
    inscricao_municipal: Optional[str] = None
    fone: Optional[str] = None
    email: Optional[str] = None

    @property
    def exterior(self) -> bool:
        return bool(self.cod_pais) and self.cod_pais.upper() != "BR"


@dataclass
class IbsCbs:
    c_ind_op: str
    cst: str
    c_class_trib: str


@dataclass
class Servico:
    cod_trib_nac: str                    # item LC 116 em 6 dígitos (ex.: 010302)
    descricao: str
    valor: Decimal
    cod_local_prestacao: str
    cod_nbs: Optional[str] = None
    trib_issqn: int = 1                  # 1 tributável, 2 imunidade, 3 exportação, 4 não incidência
    tp_ret_issqn: int = NAO_RETIDO
    aliquota_iss: Optional[Decimal] = None
    # convênio da cidade de incidência com o Sistema Nacional (None: não consultado ou sem resposta)
    convenio_iss_ativo: Optional[bool] = None
    piscofins_cst: Optional[str] = "00"
    tp_ret_piscofins: int = 0
    p_tot_trib_sn: Optional[Decimal] = None
    ibscbs: Optional[IbsCbs] = None
    # retenções federais (valores em R$) feitas pelo tomador
    v_ret_irrf: Optional[Decimal] = None
    v_ret_cp: Optional[Decimal] = None       # contribuição previdenciária (INSS)
    v_ret_csll: Optional[Decimal] = None
    v_ret_pis: Optional[Decimal] = None
    v_ret_cofins: Optional[Decimal] = None

    # descontos, local da prestação e informações complementares
    desc_incond: Optional[Decimal] = None
    desc_cond: Optional[Decimal] = None
    cod_pais_prestacao: Optional[str] = None   # serviço prestado no exterior (ISO 2 letras)
    com_ext: Optional["ComExt"] = None
    info_compl: Optional[str] = None
    # tributação municipal especial
    tp_imunidade: Optional[int] = None         # obrigatório quando tribISSQN = 2 (imunidade)
    exig_susp_tipo: Optional[int] = None       # 1 decisão judicial, 2 processo administrativo
    exig_susp_processo: Optional[str] = None
    bm_numero: Optional[str] = None            # benefício municipal
    bm_v_red: Optional[Decimal] = None
    bm_p_red: Optional[Decimal] = None
    # ajuste (dedução/redução) da base do ISS
    ajuste_bc_p: Optional[Decimal] = None
    ajuste_bc_v: Optional[Decimal] = None
    # obra e evento
    obra_insc_imob: Optional[str] = None
    obra_cno: Optional[str] = None
    obra_cib: Optional[str] = None
    evento: Optional["Evento"] = None
    # fora do Simples: PIS/COFINS próprios e tributos aproximados (Lei 12.741)
    aliq_pis: Optional[Decimal] = None
    aliq_cofins: Optional[Decimal] = None
    p_trib_fed: Optional[Decimal] = None
    p_trib_est: Optional[Decimal] = None
    p_trib_mun: Optional[Decimal] = None

    def total_retido_federal(self) -> Decimal:
        return sum((v or Decimal(0)) for v in (self.v_ret_irrf, self.v_ret_cp, self.v_ret_csll,
                                               self.v_ret_pis, self.v_ret_cofins))


@dataclass
class Evento:
    nome: str
    dt_ini: dt.date
    dt_fim: dt.date
    id_evento: Optional[str] = None
    cep: Optional[str] = None
    logradouro: Optional[str] = None
    numero: Optional[str] = None
    bairro: Optional[str] = None


@dataclass
class ComExt:
    """Grupo comExt (comércio exterior) da DPS."""
    md_prestacao: int            # 1 transfronteiriço, 2 consumo no Brasil, 3 presença comercial, 4 mov. temporário
    vinc_prest: int = 0          # 0 sem vínculo
    tp_moeda: str = "220"        # código BACEN (220 dólar, 978 euro)
    # NT 009 item 2.12 (restrita 24/11/2026, produção 08/12/2026): sai vServMoeda, entram estes
    n_fatura: Optional[str] = None       # nº da fatura/documento (só dígitos, até 20)
    v_fatura: Optional[Decimal] = None   # valor total da fatura, na moeda informada
    n_cont_cambio: Optional[str] = None  # nº do contrato de câmbio (só dígitos, até 20)
    mec_af_comex_p: str = "01"   # 01 nenhum
    mec_af_comex_t: str = "01"
    mov_temp_bens: int = 1       # 1 não
    mdic: int = 0                # 0 não enviar ao MDIC


# E0372: grupo obra só nestes subitens
OBRA_PERMITIDA = set("070201 070202 070401 070501 070502 070601 070602 070701 070801 071701 071901 141403 141404".split())


def obra_permitida(cod_trib_nac: str) -> bool:
    return (cod_trib_nac or "") in OBRA_PERMITIDA


def evento_permitido(cod_trib_nac: str) -> bool:
    """E0392: grupo atvEvento só no item 12 ou subitem 17.10 (exceto 99.01.01)."""
    c = cod_trib_nac or ""
    return c != "990101" and (c.startswith("12") or c.startswith("1710"))


# PIS/COFINS de quem está fora do Simples (sugestão; o contador confirma)
# lucro presumido: regime cumulativo; lucro real: não cumulativo
ALIQ_PISCOFINS = {"presumido": (Decimal("0.65"), Decimal("3")), "real": (Decimal("1.65"), Decimal("7.6"))}
CST_PISCOFINS_TRIBUTAVEL = ("01", "02")


# E0455: ME/EPP no Simples só pode ajustar a base do ISS nestes subitens (sem documentos)
AJUSTE_BC_SIMPLES = set("""042201 042301 050901 060101 060201 070201 070202 070501 070502 090201 090202 100101
100102 100103 100104 100105 100201 100202 100301 100401 100402 100403 100501 100502 100601 100701 100801 100901
101001 150101 150102 150103 150104 150105 151001 151002 151003 151004 151005 160201 170501 170601 171001 171002
171101 171102 171201 210101 250301""".split())


def ajuste_bc_permitido(p: "Prestador", cod_trib_nac: str) -> bool:
    return p.op_simples != ME_EPP or cod_trib_nac in AJUSTE_BC_SIMPLES


def codigo_ret_piscofins(pis: bool, cofins: bool, csll: bool) -> int:
    """tpRetPisCofins (NT 007): qual de PIS, COFINS e CSLL foi retido."""
    return {(False, False, False): 0, (True, True, True): 3, (True, True, False): 4,
            (True, False, False): 5, (False, True, False): 6, (False, True, True): 7,
            (False, False, True): 8, (True, False, True): 9}[(pis, cofins, csll)]


def _pos(v) -> bool:
    return v is not None and Decimal(v) > 0


@dataclass
class Substituicao:
    chave: str
    cod_motivo: str = "99"
    motivo: str = ""


@dataclass
class DadosDPS:
    tp_amb: int                          # 1 produção, 2 produção restrita
    serie: str
    numero: int
    prestador: Prestador
    tomador: Tomador
    servico: Servico
    ver_aplic: str = "EMISSOR-NFSE-0.1"
    fin_nfse: int = 0
    ind_dest: int = 0
    emissao: Optional[dt.datetime] = None
    substituicao: Optional[Substituicao] = None
    competencia: Optional[dt.date] = None
    intermediario: Optional[Tomador] = None
    ibscbs_trib_direto: bool = True      # XSD de 20/10/2026: CST/cClassTrib direto em trib


# ------------------------------------------------------------------ regras
def id_dps(cod_municipio: str, cnpj: str, serie: str, numero: int) -> str:
    """DPS + IBGE(7) + tipo inscrição(1: 2=CNPJ) + CNPJ(14) + série(5) + número(15)."""
    return "DPS" + cod_municipio + "2" + cnpj.upper() + str(serie).zfill(5) + str(numero).zfill(15)


# Onde o ISS é devido (LC 116/2003, art. 3º; Anexo I do Portal Nacional, regras E1317, E1321 e E1325)
ISS_LOCAL_PRESTACAO = set("""030401 030402 030403 030501 070201 070202 070401 070501 070502 070901 070902 071001
071002 071101 071102 071201 071601 071701 071801 071901 110101 110102 110201 110401 110402 120101 120201 120301 120401
120501 120601 120701 120801 120901 120902 120903 121001 121101 121201 121401 121501 121601 121701 141401 141402 141403
141404 160101 160102 160103 160104 160201 171001 171002 200201 200301 220101""".split())
ISS_LOCAL_TOMADOR = {"170501"}
# a tabela e as regras do próprio Anexo I se contradizem nestes códigos (escolta e portos)
ISS_LOCAL_INCERTO = {"110301", "200101"}


def municipio_incidencia(cod_mun_prestador: str, serv: Servico, cod_mun_tomador: Optional[str]) -> Optional[str]:
    """Código IBGE da cidade que recebe o ISS; None quando não dá para definir com segurança."""
    cod = serv.cod_trib_nac
    prestacao = None if serv.cod_pais_prestacao else serv.cod_local_prestacao
    if cod in ISS_LOCAL_TOMADOR:
        return cod_mun_tomador or None
    if cod in ISS_LOCAL_PRESTACAO:
        return prestacao or None
    if cod in ISS_LOCAL_INCERTO:
        return cod_mun_prestador if prestacao == cod_mun_prestador else None
    return cod_mun_prestador


def iss_pela_cidade(prest: Prestador) -> bool:
    """Lucro presumido, lucro real ou ME/EPP que apura o ISS por fora: alíquota fixa do serviço na cidade."""
    return prest.op_simples == NAO_OPTANTE or (prest.op_simples == ME_EPP and prest.reg_ap_trib_sn in (2, 3))


def aliquota_obrigatoria(prest: Prestador, serv: Servico) -> Optional[bool]:
    """
    Regra do pAliq para emissão pelo prestador: True obrigatória, False proibida, None quando depende do
    convênio da cidade e ele não é conhecido.
    """
    if prest.op_simples == MEI or serv.trib_issqn != 1 or prest.reg_esp_trib:
        return False                                        # E0600, E0602, E0604
    if iss_pela_cidade(prest):
        if serv.convenio_iss_ativo is None:
            return None
        return not serv.convenio_iss_ativo                  # E0617/E0619 e E0635/E0640
    return serv.tp_ret_issqn != NAO_RETIDO                  # E0621/E0628 e E0625/E0631


def deve_informar_aliquota(prest: Prestador, serv: Servico) -> bool:
    return serv.aliquota_iss is not None and aliquota_obrigatoria(prest, serv) is not False


def deve_informar_im(prest: Prestador) -> bool:
    """E0120: no DF a IM não vai; nos demais, só se o usuário marcou que o município pede."""
    if prest.cod_municipio == COD_BRASILIA:
        return False
    return prest.informar_im and bool(prest.inscricao_municipal)


def validar(d: DadosDPS) -> list[str]:
    """Pré-validação com mensagens em português simples. Lista vazia = ok."""
    erros = []
    p, t, s = d.prestador, d.tomador, d.servico
    if len(p.cnpj) != 14:
        erros.append("O CNPJ da empresa precisa ter 14 caracteres.")
    if len(p.cod_municipio) != 7:
        erros.append("O código IBGE do município da empresa precisa ter 7 dígitos.")
    if p.op_simples == ME_EPP and not p.reg_ap_trib_sn:
        erros.append("Informe como os tributos são apurados no Simples (regime de apuração).")
    if t.exterior:
        if not t.nif:
            erros.append("Tomador no exterior: informe o NIF (identificação fiscal do país dele).")
    else:
        if not t.documento or len(t.documento) not in (11, 14):
            erros.append("O CPF (11 dígitos) ou CNPJ (14 caracteres) do cliente está incompleto.")
        if not t.cod_municipio or len(t.cod_municipio) != 7:
            erros.append("Falta o município do cliente (código IBGE).")
        if not t.cep or len(t.cep) != 8:
            erros.append("O CEP do cliente precisa ter 8 dígitos.")
    if not t.logradouro or not t.bairro:
        erros.append("Complete o endereço do cliente (rua e bairro).")
    if len(s.cod_trib_nac) != 6 or not s.cod_trib_nac.isdigit():
        erros.append("O código de tributação nacional do serviço precisa ter 6 dígitos.")
    if not s.descricao.strip():
        erros.append("Descreva o serviço prestado.")
    if s.valor <= 0:
        erros.append("O valor do serviço precisa ser maior que zero.")
    descontos = (s.desc_incond or 0) + (s.desc_cond or 0)
    if any(v is not None and Decimal(v) < 0 for v in (s.desc_incond, s.desc_cond)):
        erros.append("Os descontos não podem ser negativos.")
    if s.valor > 0 and descontos >= s.valor:
        erros.append("Os descontos não podem ser iguais ou maiores que o valor do serviço.")
    if len(s.cod_local_prestacao or "") != 7 and not s.cod_pais_prestacao:
        erros.append("O código IBGE do município onde o serviço foi prestado precisa ter 7 dígitos.")
    if s.cod_pais_prestacao and (len(s.cod_pais_prestacao) != 2 or not s.cod_pais_prestacao.isalpha()):
        erros.append("Informe o país onde o serviço foi prestado com a sigla de 2 letras (ex.: US).")
    if (s.cod_pais_prestacao or s.trib_issqn == 3) and not s.com_ext:
        erros.append("Serviço no exterior ou exportação: preencha os dados de comércio exterior (moeda e valor).")
    if s.com_ext and (not s.com_ext.tp_moeda.isdigit() or len(s.com_ext.tp_moeda) != 3):
        erros.append("Comércio exterior: informe o código da moeda do Banco Central (3 dígitos).")
    for nome, v in (("número da fatura", s.com_ext and s.com_ext.n_fatura),
                    ("número do contrato de câmbio", s.com_ext and s.com_ext.n_cont_cambio)):
        if v and (not v.isdigit() or len(v) > 20):
            erros.append(f"Comércio exterior: o {nome} deve ter só números (até 20).")
    if s.bm_numero and (not s.bm_numero.isdigit() or len(s.bm_numero) != 14):
        erros.append("Benefício municipal: o número tem 14 dígitos (código IBGE do município + tipo + sequencial), "
                     "como aparece no cadastro do benefício no portal.")
    if s.exig_susp_processo and (not s.exig_susp_processo.isdigit() or len(s.exig_susp_processo) > 30):
        erros.append("Exigibilidade suspensa: o número do processo deve ter só números (até 30 dígitos).")
    if (s.obra_cno or s.obra_cib or s.obra_insc_imob) and not obra_permitida(s.cod_trib_nac):
        erros.append("Regra do portal (E0372): os dados de obra só podem ser informados em serviços de construção "
                     "civil (subitens 7.02, 7.04, 7.05, 7.06, 7.07, 7.08, 7.17, 7.19 e 14.14.03/04).")
    if s.evento and not evento_permitido(s.cod_trib_nac):
        erros.append("Regra do portal (E0392): os dados de evento só podem ser informados em serviços do item 12 "
                     "(diversões, lazer, entretenimento) ou do subitem 17.10 (organização de feiras e congressos).")
    if s.trib_issqn == 2 and s.tp_imunidade is None:
        erros.append("Serviço imune: escolha o tipo de imunidade.")
    if s.exig_susp_tipo and not (s.exig_susp_processo or "").strip():
        erros.append("Exigibilidade suspensa: informe o número do processo.")
    if (_pos(s.ajuste_bc_p) or _pos(s.ajuste_bc_v)) and not ajuste_bc_permitido(p, s.cod_trib_nac):
        erros.append("Regra do portal (E0455): empresa do Simples (ME/EPP) só pode deduzir a base do ISS "
                     "nos serviços de construção civil, saúde, intermediação, agenciamento e alguns outros. "
                     "Este código de serviço não permite dedução.")
    if (_pos(s.ajuste_bc_p) or _pos(s.ajuste_bc_v)) and s.trib_issqn in (2, 3, 4):
        erros.append("Dedução da base do ISS não é permitida com imunidade, exportação ou não incidência.")
    if _pos(s.ajuste_bc_p) and Decimal(s.ajuste_bc_p) >= 100:
        erros.append("O percentual de dedução da base do ISS precisa ser menor que 100%.")
    if _pos(s.ajuste_bc_v) and Decimal(s.ajuste_bc_v) >= s.valor:
        erros.append("A dedução da base do ISS precisa ser menor que o valor do serviço.")
    if s.evento:
        ev = s.evento
        if not ev.nome.strip():
            erros.append("Evento: informe o nome.")
        if ev.dt_fim < ev.dt_ini:
            erros.append("Evento: a data final não pode ser antes da inicial.")
        if not ev.id_evento and not (ev.cep and len(ev.cep) == 8 and ev.logradouro and ev.bairro):
            erros.append("Evento: informe o código do evento ou o endereço (CEP, rua e bairro).")
    if d.intermediario:
        it = d.intermediario
        if not (it.nif if it.exterior else it.documento) or (not it.exterior and len(it.documento) not in (11, 14)):
            erros.append("Intermediário: o CPF/CNPJ (ou NIF) está incompleto.")
        if not it.exterior and t.documento and it.documento == t.documento:
            erros.append("O intermediário não pode ser o próprio cliente.")
    if s.info_compl and len(s.info_compl.strip()) > 2000:
        erros.append("As informações complementares podem ter no máximo 2.000 caracteres.")
    retidos = [s.v_ret_irrf, s.v_ret_cp, s.v_ret_csll, s.v_ret_pis, s.v_ret_cofins]
    if any(v is not None and Decimal(v) < 0 for v in retidos):
        erros.append("Os valores retidos não podem ser negativos.")
    iss_retido = ((s.valor - (s.desc_incond or 0)) * (s.aliquota_iss or 0) / 100) if s.tp_ret_issqn != NAO_RETIDO else 0
    if s.valor > 0 and s.total_retido_federal() + iss_retido + descontos >= s.valor:
        erros.append("O total retido não pode ser igual ou maior que o valor do serviço.")
    if s.tp_ret_issqn != NAO_RETIDO and s.aliquota_iss is None:
        erros.append("Com ISS retido, informe a alíquota do ISS." if iss_pela_cidade(p) else
                     "Com ISS retido, informe na nota a alíquota efetiva do ISS no Simples no mês anterior. "
                     "Peça esse número ao seu contador.")
    elif s.aliquota_iss is None and aliquota_obrigatoria(p, s):
        erros.append("Regra do portal (E0619/E0640): a cidade que recebe o ISS não está ativa no Portal Nacional, "
                     "então a alíquota do ISS é obrigatória. Informe a alíquota no cadastro do serviço.")
    if deve_informar_aliquota(p, s):
        if s.aliquota_iss > 5:
            erros.append("Regra do portal (E0595): a alíquota do ISS não pode passar de 5%.")
        elif not iss_pela_cidade(p) and s.aliquota_iss < Decimal("1.8"):
            erros.append("Regra do portal (E0621/E0628): empresa do Simples com ISS retido precisa informar "
                         "alíquota de pelo menos 1,8%.")
    if (p.op_simples == NAO_OPTANTE and s.piscofins_cst in CST_PISCOFINS_TRIBUTAVEL
            and not (_pos(s.aliq_pis) or _pos(s.aliq_cofins))):
        erros.append("Empresa fora do Simples com PIS/COFINS tributável (CST 01 ou 02): informe as alíquotas de "
                     "PIS e COFINS no cadastro do serviço. Comuns: lucro presumido 0,65% e 3%; lucro real "
                     "1,65% e 7,6%. Confirme com seu contador.")
    if s.ibscbs and not (s.cod_nbs or "").strip():
        erros.append("Regra do portal (E0322): com IBS/CBS na nota, o código NBS do serviço é obrigatório. "
                     "Preencha o NBS no cadastro do serviço.")
    if s.ibscbs:
        if len(s.ibscbs.c_class_trib) != 6 or not s.ibscbs.c_class_trib.startswith(s.ibscbs.cst):
            erros.append("O cClassTrib precisa ter 6 dígitos e começar pelo CST.")
        if s.ibscbs.cst in ("400", "410", "820") and s.ibscbs.c_ind_op:
            erros.append("Com esse CST o indicador de operação (cIndOp) não deve ser informado.")
        else:
            erros.extend(problemas_cindop(s.ibscbs.c_ind_op, s.cod_trib_nac))
        if s.ibscbs.cst in ("000", "200") and not s.ibscbs.c_ind_op:
            erros.append("Regra do portal (E0860): com esse CST o indicador de operação (cIndOp) é obrigatório. "
                         "Preencha no cadastro do serviço.")
    if d.substituicao:
        if len(d.substituicao.chave) != 50:
            erros.append("A chave da nota substituída precisa ter 50 caracteres.")
        if not 15 <= len(d.substituicao.motivo) <= 255:
            erros.append("O motivo da substituição deve ter entre 15 e 255 caracteres.")
    return erros


# ------------------------------------------------------------------ XML
def _sub(pai, tag, texto=None):
    el = etree.SubElement(pai, f"{{{NS}}}{tag}")
    if texto is not None:
        el.text = str(texto)
    return el


def _opc(pai, tag, valor):
    if valor not in (None, ""):
        _sub(pai, tag, valor)


def _dec(v) -> str:
    return str(Decimal(v).quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN))


def hoje() -> dt.date:
    return _agora().date()


def _agora():
    # 1 minuto para trás: a Sefin recusa dhEmi no futuro (relógio do servidor)
    return (dt.datetime.now(FUSO_BRASILIA) - dt.timedelta(minutes=1)).replace(microsecond=0)


def _pessoa(pai, tag: str, t: "Tomador", p: "Prestador"):
    """Grupo TCInfoPessoa (tomador ou intermediário)."""
    el = _sub(pai, tag)
    if t.exterior:
        _sub(el, "NIF", t.nif)
    else:
        _sub(el, "CNPJ" if len(t.documento) == 14 else "CPF", t.documento.upper())
        if t.inscricao_municipal and p.cod_municipio != COD_BRASILIA:
            _sub(el, "IM", t.inscricao_municipal)
    _sub(el, "xNome", t.nome)
    if t.logradouro:
        end = _sub(el, "end")
        if t.exterior:
            ext = _sub(end, "endExt")
            _sub(ext, "cPais", t.cod_pais.upper())
            _sub(ext, "cEndPost", t.cod_postal_ext or "0")
            _sub(ext, "xCidade", t.cidade_ext or "-")
            _sub(ext, "xEstProvReg", t.estado_ext or "-")
        else:
            nac = _sub(end, "endNac")
            _sub(nac, "cMun", t.cod_municipio)
            _sub(nac, "CEP", t.cep)
        _sub(end, "xLgr", t.logradouro)
        _sub(end, "nro", t.numero or "S/N")
        _opc(end, "xCpl", t.complemento)
        _sub(end, "xBairro", t.bairro)
    _opc(el, "fone", t.fone)
    _opc(el, "email", t.email)
    return el


def montar_dps_v102(d: DadosDPS):
    """Leiaute 1.02 (NT 009). Ordem dos elementos conferida na prova de conceito."""
    p, t, s = d.prestador, d.tomador, d.servico
    ident = id_dps(p.cod_municipio, p.cnpj, d.serie, d.numero)
    emissao = d.emissao or _agora()

    dps = etree.Element(f"{{{NS}}}DPS", nsmap={None: NS}, versao="1.02")
    inf = _sub(dps, "infDPS")
    inf.set("Id", ident)
    _sub(inf, "tpAmb", d.tp_amb)
    _sub(inf, "dhEmi", emissao.isoformat())
    _sub(inf, "verAplic", d.ver_aplic)
    _sub(inf, "serie", d.serie)
    _sub(inf, "nDPS", d.numero)
    _sub(inf, "dCompet", (d.competencia or emissao.date()).isoformat())
    _sub(inf, "tpEmit", 1)
    _sub(inf, "finNFSe", d.fin_nfse)          # NT 009: raiz, antes de cLocEmi
    _sub(inf, "cLocEmi", p.cod_municipio)
    if d.substituicao:                         # logo após cLocEmi
        g = _sub(inf, "subst")
        _sub(g, "chSubstda", d.substituicao.chave)
        _sub(g, "cMotivo", d.substituicao.cod_motivo)
        _sub(g, "xMotivo", d.substituicao.motivo)

    prest = _sub(inf, "prest")
    _sub(prest, "CNPJ", p.cnpj.upper())
    if deve_informar_im(p):
        _sub(prest, "IM", p.inscricao_municipal)
    _opc(prest, "fone", p.fone)
    _opc(prest, "email", p.email)
    reg = _sub(prest, "regTrib")
    _sub(reg, "opSimpNac", p.op_simples)
    if p.op_simples == ME_EPP:
        _opc(reg, "regApTribSN", p.reg_ap_trib_sn)
    _sub(reg, "regEspTrib", p.reg_esp_trib)

    _pessoa(inf, "toma", t, p)
    _sub(inf, "indDest", d.ind_dest)            # NT 009: raiz, logo após toma
    if d.intermediario:                         # conferido no portal: interm vem depois de indDest
        _pessoa(inf, "interm", d.intermediario, p)

    serv = _sub(inf, "serv")
    loc = _sub(serv, "locPrest")
    if s.cod_pais_prestacao:
        _sub(loc, "cPaisPrestacao", s.cod_pais_prestacao)
    else:
        _sub(loc, "cLocPrestacao", s.cod_local_prestacao)
    cserv = _sub(serv, "cServ")
    _sub(cserv, "cTribNac", s.cod_trib_nac)
    _opc(cserv, "cNBS", s.cod_nbs)              # cNBS antes de xDescServ
    _sub(cserv, "xDescServ", s.descricao)
    if s.com_ext:
        c = s.com_ext
        ce = _sub(serv, "comExt")
        _sub(ce, "mdPrestacao", c.md_prestacao)
        _sub(ce, "vincPrest", c.vinc_prest)
        _sub(ce, "tpMoeda", c.tp_moeda)
        _opc(ce, "nFatura", c.n_fatura)
        if c.v_fatura:
            _sub(ce, "vFatura", _dec(c.v_fatura))
        _sub(ce, "mecAFComexP", c.mec_af_comex_p)
        _sub(ce, "mecAFComexT", c.mec_af_comex_t)
        _sub(ce, "movTempBens", c.mov_temp_bens)
        _sub(ce, "mdic", c.mdic)
        _opc(ce, "nContCambio", c.n_cont_cambio)
    if s.obra_cno or s.obra_cib or s.obra_insc_imob:
        ob = _sub(serv, "obra")
        _opc(ob, "inscImobFisc", s.obra_insc_imob)
        if s.obra_cno:
            _sub(ob, "cObra", s.obra_cno)
        elif s.obra_cib:
            _sub(ob, "cCIB", s.obra_cib)
    if s.evento:
        ev = _sub(serv, "atvEvento")
        _sub(ev, "xNome", s.evento.nome)
        _sub(ev, "dtIni", s.evento.dt_ini.isoformat())
        _sub(ev, "dtFim", s.evento.dt_fim.isoformat())
        if s.evento.id_evento:
            _sub(ev, "idAtvEvt", s.evento.id_evento)
        else:
            en = _sub(ev, "end")
            _sub(en, "CEP", s.evento.cep)
            _sub(en, "xLgr", s.evento.logradouro)
            _sub(en, "nro", s.evento.numero or "S/N")
            _sub(en, "xBairro", s.evento.bairro)
    if s.info_compl and s.info_compl.strip():
        _sub(_sub(serv, "infoCompl"), "xInfComp", s.info_compl.strip())

    val = _sub(inf, "valores")
    _sub(_sub(val, "vServPrest"), "vServ", _dec(s.valor))
    if _pos(s.desc_incond) or _pos(s.desc_cond):
        dsc = _sub(val, "vDescCondIncond")
        if _pos(s.desc_incond):
            _sub(dsc, "vDescIncond", _dec(s.desc_incond))
        if _pos(s.desc_cond):
            _sub(dsc, "vDescCond", _dec(s.desc_cond))
    if _pos(s.ajuste_bc_p) or _pos(s.ajuste_bc_v):
        aj = _sub(val, "vAjusteBC")
        if _pos(s.ajuste_bc_p):
            _sub(aj, "pAjusteBCISSQN", _dec(s.ajuste_bc_p))
        else:
            _sub(aj, "vAjusteBCISSQN", _dec(s.ajuste_bc_v))
    trib = _sub(val, "trib")
    tmun = _sub(trib, "tribMun")
    _sub(tmun, "tribISSQN", s.trib_issqn)
    if s.trib_issqn == 2 and s.tp_imunidade is not None:
        _sub(tmun, "tpImunidade", s.tp_imunidade)
    if s.exig_susp_tipo:
        es = _sub(tmun, "exigSusp")
        _sub(es, "tpSusp", s.exig_susp_tipo)
        _sub(es, "nProcesso", s.exig_susp_processo.zfill(30))   # TSNumProcExigSuspensa: exatamente 30 dígitos
    if s.bm_numero:
        bm = _sub(tmun, "BM")
        _sub(bm, "nBM", s.bm_numero)
        if _pos(s.bm_v_red):
            _sub(bm, "vRedBCBM", _dec(s.bm_v_red))
        elif _pos(s.bm_p_red):
            _sub(bm, "pRedBCBM", _dec(s.bm_p_red))
    _sub(tmun, "tpRetISSQN", s.tp_ret_issqn)
    if deve_informar_aliquota(p, s):
        _sub(tmun, "pAliq", _dec(s.aliquota_iss))
    ret_pcc = (_pos(s.v_ret_pis), _pos(s.v_ret_cofins), _pos(s.v_ret_csll))
    tem_fed = s.piscofins_cst or any(ret_pcc) or _pos(s.v_ret_cp) or _pos(s.v_ret_irrf)
    if tem_fed:
        fed = _sub(trib, "tribFed")
        if s.piscofins_cst or any(ret_pcc):
            pc = _sub(fed, "piscofins")
            _sub(pc, "CST", s.piscofins_cst or "00")
            if p.op_simples == NAO_OPTANTE and (_pos(s.aliq_pis) or _pos(s.aliq_cofins)):
                base = Decimal(s.valor) - Decimal(s.desc_incond or 0)
                _sub(pc, "vBCPisCofins", _dec(base))
                _sub(pc, "pAliqPis", _dec(s.aliq_pis or 0))
                _sub(pc, "pAliqCofins", _dec(s.aliq_cofins or 0))
                _sub(pc, "vPis", _dec(base * Decimal(s.aliq_pis or 0) / 100))
                _sub(pc, "vCofins", _dec(base * Decimal(s.aliq_cofins or 0) / 100))
            _sub(pc, "tpRetPisCofins", codigo_ret_piscofins(*ret_pcc) if any(ret_pcc) else s.tp_ret_piscofins)
        if _pos(s.v_ret_cp):
            _sub(fed, "vRetCP", _dec(s.v_ret_cp))
        if _pos(s.v_ret_irrf):
            _sub(fed, "vRetIRRF", _dec(s.v_ret_irrf))
        if any(ret_pcc):
            # NT 007: vRetCSLL leva a SOMA de PIS + COFINS + CSLL retidos
            _sub(fed, "vRetCSLL", _dec(sum((Decimal(v or 0) for v in (s.v_ret_pis, s.v_ret_cofins, s.v_ret_csll)))))
    tot = _sub(trib, "totTrib")
    if p.op_simples in (MEI, ME_EPP) and s.p_tot_trib_sn is not None:
        _sub(tot, "pTotTribSN", _dec(s.p_tot_trib_sn))
    elif p.op_simples == NAO_OPTANTE and any(v is not None for v in (s.p_trib_fed, s.p_trib_est, s.p_trib_mun)):
        pt = _sub(tot, "pTotTrib")
        _sub(pt, "pTotTribFed", _dec(s.p_trib_fed or 0))
        _sub(pt, "pTotTribEst", _dec(s.p_trib_est or 0))
        _sub(pt, "pTotTribMun", _dec(s.p_trib_mun or 0))
    else:
        _sub(tot, "indTotTrib", 0)

    if s.ibscbs:
        g = _sub(inf, "IBSCBS")
        _opc(g, "cIndOp", s.ibscbs.c_ind_op)
        trib_ibs = _sub(_sub(g, "valores"), "trib")
        if d.ibscbs_trib_direto:
            # XSD de 20/10/2026 (NT 009): CST e cClassTrib direto em trib; gIBSCBS ficou opcional
            # e só leva cCredPres/gTribRegular/gDif, que o Drux ainda não usa.
            _sub(trib_ibs, "CST", s.ibscbs.cst)
            _sub(trib_ibs, "cClassTrib", s.ibscbs.c_class_trib)
        else:
            gi = _sub(trib_ibs, "gIBSCBS")
            _sub(gi, "CST", s.ibscbs.cst)
            _sub(gi, "cClassTrib", s.ibscbs.c_class_trib)
    return dps, ident


def montar_cancelamento_v102(tp_amb: int, cnpj_autor: str, chave: str, cod_motivo: str,
                             motivo: str, ver_aplic: str = "EMISSOR-NFSE-0.1"):
    """Pedido de registro do evento 101101 (cancelamento pelo emitente)."""
    ident = "PRE" + chave + "101101"
    ped = etree.Element(f"{{{NS}}}pedRegEvento", nsmap={None: NS}, versao="1.02")
    inf = _sub(ped, "infPedReg")
    inf.set("Id", ident)
    _sub(inf, "tpAmb", tp_amb)
    _sub(inf, "verAplic", ver_aplic)
    _sub(inf, "dhEvento", _agora().isoformat())
    _sub(inf, "CNPJAutor", cnpj_autor.upper())
    _sub(inf, "chNFSe", chave)
    ev = _sub(inf, "e101101")
    _sub(ev, "xDesc", "Cancelamento de NFS-e")
    _sub(ev, "cMotivo", cod_motivo)
    _sub(ev, "xMotivo", motivo)
    return ped, ident


@dataclass
class Leiaute:
    versao: str
    montar_dps: Callable
    montar_cancelamento: Callable
    observacao: str = ""


LEIAUTES: dict[str, Leiaute] = {
    "1.02": Leiaute("1.02", montar_dps_v102, montar_cancelamento_v102,
                    "NT 009, em produção restrita desde 07/12/2026"),
}


def leiaute(versao: str) -> Leiaute:
    if versao not in LEIAUTES:
        raise ValueError(f"Leiaute {versao} não cadastrado. Disponíveis: {', '.join(LEIAUTES)}")
    return LEIAUTES[versao]
