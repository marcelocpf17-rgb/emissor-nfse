"""Rotas da API usadas pelas telas."""
from __future__ import annotations

import datetime as dt
import io
import re
import zipfile
from decimal import Decimal
from typing import Optional

import requests
from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response, StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import extract, func, select
from sqlalchemy.orm import Session

from .. import codigos_fiscais as K
from .. import contas as A
from .. import emissao as E
from .. import operacoes as O
from .. import models as m
from .. import planos as L
from .. import contador as T
from ..config import config
from ..consulta_cnpj import CnpjNaoEncontrado, ConsultaIndisponivel, consultar
from ..db import obter_sessao
from ..margem import completar_vendas, minimo
from ..motor.certificado import Certificado, CertificadoInvalido
from ..motor.ibscbs import CINDOP
from ..pendencias import pendencias
from .. import segunda_etapa as S
from ..seguranca import confere_senha, cofre, criar_acesso_pdf, criar_desafio, criar_token, hash_senha, ler_acesso_pdf, ler_token

api = APIRouter(prefix="/api")
bearer = HTTPBearer(auto_error=False)
LIMITE_MEI = Decimal("81000")


def so_digitos(v: Optional[str]) -> Optional[str]:
    return re.sub(r"[^0-9A-Za-z]", "", v).upper() if v else v


def erro(status: int, mensagens):
    raise HTTPException(status, detail={"mensagens": mensagens if isinstance(mensagens, list) else [mensagens]})


def ip_cliente(req: Request) -> str | None:
    """IP de quem acessa. O X-Forwarded-For pode ser forjado; o cabeçalho da hospedagem, não."""
    ip = req.headers.get(config.cabecalho_ip) if config.cabecalho_ip else None
    return (ip or (req.client.host if req.client else None) or "")[:45] or None


# ------------------------------------------------------------------ autenticação
def usuario_atual(cred: HTTPAuthorizationCredentials = Depends(bearer),
                  db: Session = Depends(obter_sessao)) -> m.Usuario:
    uid, versao = (ler_token(cred.credentials) if cred else None) or (None, None)
    u = db.get(m.Usuario, uid) if uid else None
    if not u or versao != (u.versao_sessao or 0):
        erro(401, "Sua sessão expirou. Entre novamente.")
    return u


def exigir_email_confirmado(u: m.Usuario):
    """Antes de guardar certificado ou chaves do banco: a conta precisa ser recuperável por quem a criou."""
    if A.falta_confirmar(u):
        erro(403, f"Confirme primeiro o seu e-mail ({u.email}). Use o aviso no alto da tela para receber o link.")


def mesma_empresa(req: Request, u: m.Usuario = Depends(usuario_atual)):
    """A tela diz com qual empresa foi aberta. Se a pessoa trocou de empresa em outra aba, nada é gravado na errada."""
    tela = req.headers.get("x-empresa")
    if tela and tela != str(u.empresa_id or ""):
        erro(412, "Você trocou de empresa em outra aba ou aparelho. Recarregue a página para continuar.")


def empresa_atual(u: m.Usuario = Depends(usuario_atual), db: Session = Depends(obter_sessao),
                  _: None = Depends(mesma_empresa)) -> m.Empresa:
    e = db.get(m.Empresa, u.empresa_id) if u.empresa_id else None
    if not e:
        erro(409, "Cadastre os dados da sua empresa primeiro.")
    if not O.vinculo(db, u, e.id):
        erro(403, "Você não tem acesso a esta empresa.")
    return e


def contexto(req: Request, u: m.Usuario = Depends(usuario_atual), e: m.Empresa = Depends(empresa_atual),
             db: Session = Depends(obter_sessao)) -> O.Contexto:
    """Quem está pedindo, em qual empresa, com qual perfil e por qual canal (as telas = "tela")."""
    v = O.vinculo(db, u, e.id)
    return O.Contexto(db=db, empresa=e, usuario=u, perfil=v.perfil, origem="tela",
                      ip=ip_cliente(req))


def empresa_gestao(ctx: O.Contexto = Depends(contexto)) -> m.Empresa:
    """Empresa atual, para quem pode mudar dados da empresa, certificado e ambiente."""
    if not O.pode(ctx.perfil, "empresa"):
        erro(403, f"Seu perfil ({ctx.perfil}) não permite {O.NOMES_ACAO['empresa']}.")
    return ctx.empresa


def empresa_cadastros(ctx: O.Contexto = Depends(contexto)) -> m.Empresa:
    """Empresa atual, para quem pode mudar clientes e serviços e enviar notas por e-mail."""
    try:
        O.exigir(ctx, "cadastros")
    except O.ErroPermissao as ex:
        falha(ex)
    return ctx.empresa


def falha(ex: E.ErroEmissao):
    status = 403 if isinstance(ex, O.ErroPermissao) else 404 if isinstance(ex, O.ErroNaoEncontrado) \
        else 409 if isinstance(ex, O.ErroChaveRepetida) else 428 if isinstance(ex, O.ErroPendencias) else 400
    erro(status, ex.mensagens)


class Cadastro(BaseModel):
    nome: str = Field(min_length=2)
    email: EmailStr
    senha: str = Field(min_length=8)
    aceite_termos: bool = False


def conferir_senha_nova(senha: str):
    if len(senha) < 8:
        erro(400, "A senha precisa ter pelo menos 8 caracteres.")
    if len(senha.encode()) > 72:          # limite do bcrypt
        erro(400, "A senha é longa demais. Use até 72 caracteres.")


class Entrar(BaseModel):
    email: EmailStr
    senha: str


@api.post("/auth/cadastro")
def cadastro(d: Cadastro, req: Request, tarefas: BackgroundTasks, db: Session = Depends(obter_sessao)):
    if not d.aceite_termos:
        erro(400, "Para criar a conta, é preciso aceitar os Termos de Uso.")
    conferir_senha_nova(d.senha)
    if db.scalar(select(m.Usuario).where(m.Usuario.email == d.email.lower())):
        erro(409, "Já existe uma conta com esse e-mail.")
    u = m.Usuario(nome=d.nome, email=d.email.lower(), senha_hash=hash_senha(d.senha))
    db.add(u)
    db.flush()
    ip = ip_cliente(req)
    E.registrar(db, "cadastro", usuario_id=u.id, ip=ip)
    A.aceitar_termos(db, u, ip)
    link = A.criar_link(db, u, "confirmar")
    E.registrar(db, "confirmacao_pedida", usuario_id=u.id, ip=ip)
    db.commit()
    tarefas.add_task(A.enviar, A.mensagem_confirmar(u, link))
    return {"token": criar_token(u.id, u.versao_sessao), "nome": u.nome}


@api.post("/auth/entrar")
def entrar(d: Entrar, req: Request, db: Session = Depends(obter_sessao)):
    u = db.scalar(select(m.Usuario).where(m.Usuario.email == d.email.lower()))
    ip = ip_cliente(req)
    if S.senha_bloqueada(db, u, ip):
        erro(429, "Muitas tentativas erradas. Espere 15 minutos e tente de novo.")
    if not u or not confere_senha(d.senha, u.senha_hash):
        E.registrar(db, "senha_errada", u.empresa_id if u else None, u.id if u else None, ip)
        db.commit()
        erro(401, "E-mail ou senha incorretos.")
    if S.ativa(u):
        return {"segunda_etapa": True, "desafio": criar_desafio(u.id, u.versao_sessao)}
    E.registrar(db, "login", u.empresa_id, u.id, ip)
    db.commit()
    return {"token": criar_token(u.id, u.versao_sessao), "nome": u.nome}


@api.get("/eu")
def eu(u: m.Usuario = Depends(usuario_atual), db: Session = Depends(obter_sessao)):
    v = O.vinculo(db, u, u.empresa_id) if u.empresa_id else None
    e = db.get(m.Empresa, u.empresa_id) if v else None
    plano = L.plano(e) if e else config.plano_inicial
    return {"nome": u.nome, "email": u.email, "tem_empresa": bool(e),
            "empresa_id": e.id if e else None, "perfil": v.perfil if v else None, "segunda_etapa": S.ativa(u),
            "falta_confirmar_email": A.falta_confirmar(u), "confirmacao_enviada": A.confirmacao_enviada(db, u),
            "falta_aceitar_termos": u.termos_versao != A.TERMOS_VERSAO,
            "plano": plano, "modulos": sorted(L.PLANOS[plano]), "administrador": L.administrador(db, u),
            # quem deixou o módulo de notas ainda precisa chegar às que já emitiu
            "tem_notas": bool(e and db.scalar(select(m.Nota.id).where(m.Nota.empresa_id == e.id).limit(1)))}


# ------------------------------------------------------------------ consultas públicas
@api.get("/cep/{cep}")
def buscar_cep(cep: str, _: m.Usuario = Depends(usuario_atual)):
    cep = so_digitos(cep)
    try:
        r = requests.get(f"https://viacep.com.br/ws/{cep}/json/", timeout=10)
        d = r.json()
    except (requests.RequestException, ValueError):
        erro(502, "Não foi possível consultar o CEP agora. Preencha o endereço manualmente.")
    if d.get("erro"):
        erro(404, "CEP não encontrado.")
    return {"cep": cep, "logradouro": d.get("logradouro"), "bairro": d.get("bairro"),
            "cidade": d.get("localidade"), "uf": d.get("uf"), "cod_municipio": d.get("ibge")}


@api.get("/cnpj/{cnpj}")
def buscar_cnpj(cnpj: str, _: m.Usuario = Depends(usuario_atual)):
    try:
        return consultar(so_digitos(cnpj))
    except CnpjNaoEncontrado:
        erro(404, "CNPJ não encontrado. Confira os números ou preencha manualmente.")
    except ConsultaIndisponivel as ex:
        erro(502, f"Não foi possível consultar o CNPJ agora. Tente de novo em um minuto ou preencha manualmente. ({ex})")


# ------------------------------------------------------------------ empresa
class EmpresaIn(BaseModel):
    cnpj: str
    razao_social: str
    nome_fantasia: Optional[str] = None
    cod_municipio: str
    uf: Optional[str] = None
    op_simples: int = Field(ge=1, le=3)
    reg_ap_trib_sn: Optional[int] = None
    apuracao_lucro: Optional[str] = None   # fora do Simples: presumido ou real
    reg_esp_trib: int = 0
    inscricao_municipal: Optional[str] = None
    informar_im: bool = False
    fone: Optional[str] = None
    email: Optional[str] = None
    ambiente: str = "restrita"
    serie: str = "1"
    numero_inicial: int = 1
    p_tot_trib_sn: Optional[Decimal] = None
    enviar_email_auto: bool = True

    @field_validator("email")
    @classmethod
    def minusculo(cls, v):
        return v.strip().lower() if v else v

    @field_validator("cnpj", "cod_municipio", "fone")
    @classmethod
    def limpar(cls, v):
        return so_digitos(v)

    @field_validator("serie")
    @classmethod
    def serie_valida(cls, v):
        v = str(int(v)) if str(v).strip().isdigit() else v
        if not str(v).isdigit() or not 1 <= int(v) <= 49999:
            raise ValueError("a série do app deve ficar entre 1 e 49999 (faixa de aplicativo próprio)")
        return v

    @field_validator("apuracao_lucro")
    @classmethod
    def apuracao(cls, v):
        if v in (None, ""):
            return None
        if v not in ("presumido", "real"):
            raise ValueError("a apuração deve ser lucro presumido ou lucro real")
        return v

    @field_validator("ambiente")
    @classmethod
    def amb(cls, v):
        if v not in ("restrita", "producao"):
            raise ValueError("ambiente inválido")
        return v


def _dict(obj, campos):
    return {c: getattr(obj, c) for c in campos}


CAMPOS_EMPRESA = list(EmpresaIn.model_fields)


@api.get("/empresa")
def ver_empresa(u: m.Usuario = Depends(usuario_atual), db: Session = Depends(obter_sessao),
                _: None = Depends(mesma_empresa)):
    e = db.get(m.Empresa, u.empresa_id) if u.empresa_id and O.vinculo(db, u, u.empresa_id) else None
    return {**_dict(e, CAMPOS_EMPRESA), "proximo_numero": E.proximo_numero(db, e)} if e else None


@api.put("/empresa")
def salvar_empresa(d: EmpresaIn, u: m.Usuario = Depends(usuario_atual), db: Session = Depends(obter_sessao),
                   _: None = Depends(mesma_empresa)):
    e = db.get(m.Empresa, u.empresa_id) if u.empresa_id else None
    if e:
        v = O.vinculo(db, u, e.id)
        if not v or not O.pode(v.perfil, "empresa"):
            erro(403, "Seu perfil não permite mudar os dados desta empresa.")
    if not e:
        if db.scalar(select(m.Empresa).where(m.Empresa.cnpj == d.cnpj)):
            erro(409, "Esse CNPJ já está cadastrado por outra conta.")
        e = m.Empresa()
        db.add(e)
    novos = d.model_dump()
    trocou_ambiente = e.id is not None and novos["ambiente"] != e.ambiente
    if trocou_ambiente:
        E.trocar_ambiente(db, e, novos["ambiente"])
        novos["serie"], novos["numero_inicial"] = e.serie, e.numero_inicial
    for c, v in novos.items():
        setattr(e, c, v)
    db.flush()
    u.empresa_id = e.id
    O.vincular(db, u, e, "dono")
    db.commit()
    return {**_dict(e, CAMPOS_EMPRESA), "proximo_numero": E.proximo_numero(db, e),
            "trocou_ambiente": trocou_ambiente}


# ------------------------------------------------------------------ várias empresas por usuário
@api.get("/empresas")
def listar_empresas(u: m.Usuario = Depends(usuario_atual), db: Session = Depends(obter_sessao)):
    return [{"id": e.id, "cnpj": e.cnpj, "razao_social": e.razao_social, "perfil": perfil,
             "ativa": e.id == u.empresa_id} for e, perfil in O.empresas_do_usuario(db, u)]


@api.post("/empresas")
def nova_empresa(d: EmpresaIn, u: m.Usuario = Depends(usuario_atual), db: Session = Depends(obter_sessao)):
    """Cadastra mais uma empresa para o mesmo usuário (ele vira o dono) e passa a usá-la."""
    if db.scalar(select(m.Empresa).where(m.Empresa.cnpj == d.cnpj)):
        erro(409, "Esse CNPJ já está cadastrado.")
    e = m.Empresa(**d.model_dump())
    db.add(e)
    db.flush()
    O.vincular(db, u, e, "dono")
    u.empresa_id = e.id
    db.commit()
    return _empresa_saida(db, e)


class EmpresaAtivaIn(BaseModel):
    empresa_id: int


@api.put("/empresa/ativa")
def trocar_empresa(d: EmpresaAtivaIn, u: m.Usuario = Depends(usuario_atual), db: Session = Depends(obter_sessao)):
    """Escolhe com qual das suas empresas trabalhar agora."""
    v = O.vinculo(db, u, d.empresa_id)
    if not v:
        erro(404, "Empresa não encontrada entre as suas.")
    u.empresa_id = d.empresa_id
    db.commit()
    return {**_empresa_saida(db, db.get(m.Empresa, d.empresa_id)), "perfil": v.perfil}


# ------------------------------------------------------------------ certificado
def _info_cert(c: m.Certificado | None):
    if not c:
        return None
    dias = (E.utc(c.validade) - dt.datetime.now(dt.timezone.utc)).days
    return {"titular": c.titular, "cnpj": c.cnpj, "validade": c.validade.isoformat(),
            "dias_restantes": dias, "emissor": c.emissor, "enviado_em": c.consentimento_em.isoformat()}


@api.get("/certificado")
def ver_certificado(e: m.Empresa = Depends(empresa_atual), db: Session = Depends(obter_sessao)):
    return _info_cert(E.certificado_ativo(db, e))


@api.post("/certificado")
async def enviar_certificado(req: Request, arquivo: UploadFile = File(...), senha: str = Form(...),
                             consentimento: bool = Form(...), u: m.Usuario = Depends(usuario_atual),
                             e: m.Empresa = Depends(empresa_gestao), db: Session = Depends(obter_sessao)):
    exigir_email_confirmado(u)
    if not consentimento:
        erro(400, "É preciso autorizar o uso do certificado para emitir notas em nome da empresa.")
    pfx = await arquivo.read()
    if len(pfx) > 50_000:
        erro(400, "O arquivo é grande demais para um certificado A1.")
    try:
        info = Certificado(pfx, senha).info()
    except CertificadoInvalido as ex:
        erro(400, str(ex))
    if info.cnpj and info.cnpj[:8] != e.cnpj[:8]:
        erro(400, f"Este certificado é do CNPJ {info.cnpj}, diferente do CNPJ da empresa ({e.cnpj}).")
    if info.validade < dt.datetime.now(dt.timezone.utc):
        erro(400, "Este certificado já está vencido.")
    for antigo in db.scalars(select(m.Certificado).where(m.Certificado.empresa_id == e.id)):
        antigo.ativo = False
    c = cofre()
    reg = m.Certificado(empresa_id=e.id, pfx_cifrado=c.cifrar(pfx), senha_cifrada=c.cifrar(senha.encode()),
                        titular=info.titular, cnpj=info.cnpj, validade=info.validade, emissor=info.emissor,
                        enviado_por=u.id)
    db.add(reg)
    E.registrar(db, "envio_certificado", e.id, u.id, ip_cliente(req), info.titular[:300])
    db.commit()
    return _info_cert(reg)


@api.post("/certificado/testar")
def testar_certificado(e: m.Empresa = Depends(empresa_gestao), db: Session = Depends(obter_sessao)):
    try:
        with E.abrir_certificado(db, e) as cert:
            ficticio = e.cod_municipio + "2" + e.cnpj + "00001" + "0" * 14 + "1"
            ok, msg = E.criar_sefin(e.ambiente, cert).testar_conexao(ficticio)
    except E.ErroEmissao as ex:
        erro(400, ex.mensagens)
    db.commit()
    return {"ok": ok, "mensagem": msg}


def _empresa_saida(db, e):
    return {**_dict(e, CAMPOS_EMPRESA), "proximo_numero": E.proximo_numero(db, e)}


@api.post("/empresa/descobrir-numeracao")
def descobrir_numeracao(aplicar: bool = True, e: m.Empresa = Depends(empresa_gestao),
                        db: Session = Depends(obter_sessao)):
    try:
        r = E.descobrir_numeracao(db, e, aplicar)
    except E.ErroEmissao as ex:
        erro(400, ex.mensagens)
    return {**r, "empresa": _empresa_saida(db, e)}


class AmbienteIn(BaseModel):
    ambiente: str = Field(pattern="^(restrita|producao)$")


@api.put("/empresa/ambiente")
def mudar_ambiente(d: AmbienteIn, e: m.Empresa = Depends(empresa_gestao), db: Session = Depends(obter_sessao)):
    """Troca o ambiente na hora (sem esperar o Salvar) e devolve a numeração do ambiente novo."""
    E.trocar_ambiente(db, e, d.ambiente)
    return _empresa_saida(db, e)


# ------------------------------------------------------------------ clientes
class ClienteIn(BaseModel):
    nome: str = Field(min_length=2)
    documento: Optional[str] = None
    nif: Optional[str] = None
    cod_pais: str = "BR"
    cod_municipio: Optional[str] = None
    cidade: Optional[str] = None
    uf: Optional[str] = None
    cep: Optional[str] = None
    logradouro: Optional[str] = None
    numero: Optional[str] = None
    complemento: Optional[str] = None
    bairro: Optional[str] = None
    inscricao_municipal: Optional[str] = None
    fone: Optional[str] = None
    email: Optional[str] = None
    retem_iss: bool = False

    @field_validator("email")
    @classmethod
    def minusculo(cls, v):
        return v.strip().lower() if v else v

    @field_validator("documento", "fone", "cod_municipio")
    @classmethod
    def limpar(cls, v):
        return so_digitos(v)

    @field_validator("cep")
    @classmethod
    def limpar_cep(cls, v):
        return re.sub(r"\D", "", v) if v and len(re.sub(r"\D", "", v)) == 8 else v


CAMPOS_CLIENTE = ["id"] + list(ClienteIn.model_fields)


def _do_tenant(db, modelo, id_, e):
    obj = db.get(modelo, id_)
    if not obj or obj.empresa_id != e.id:
        erro(404, "Registro não encontrado.")
    return obj


@api.get("/clientes")
def listar_clientes(busca: str = "", e: m.Empresa = Depends(empresa_atual), db: Session = Depends(obter_sessao)):
    q = select(m.Cliente).where(m.Cliente.empresa_id == e.id, m.Cliente.ativo.is_(True))
    if busca:
        q = q.where(m.Cliente.nome.ilike(f"%{busca}%") | m.Cliente.documento.contains(so_digitos(busca)))
    return [_dict(c, CAMPOS_CLIENTE) for c in db.scalars(q.order_by(m.Cliente.nome))]


@api.post("/clientes")
def criar_cliente(d: ClienteIn, e: m.Empresa = Depends(empresa_cadastros), db: Session = Depends(obter_sessao)):
    c = m.Cliente(empresa_id=e.id, **d.model_dump())
    db.add(c)
    db.commit()
    return _dict(c, CAMPOS_CLIENTE)


@api.put("/clientes/{id_}")
def editar_cliente(id_: int, d: ClienteIn, e: m.Empresa = Depends(empresa_cadastros), db: Session = Depends(obter_sessao)):
    c = _do_tenant(db, m.Cliente, id_, e)
    for k, v in d.model_dump().items():
        setattr(c, k, v)
    db.commit()
    return _dict(c, CAMPOS_CLIENTE)


@api.delete("/clientes/{id_}")
def remover_cliente(id_: int, e: m.Empresa = Depends(empresa_cadastros), db: Session = Depends(obter_sessao)):
    _do_tenant(db, m.Cliente, id_, e).ativo = False   # mantém o histórico das notas
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ serviços
class ServicoIn(BaseModel):
    nome: str = Field(min_length=2)
    descricao: str = Field(min_length=3)
    cod_trib_nac: str = Field(default="", pattern=r"^(\d{6})?$")    # vazio só sem o módulo de notas
    cod_nbs: Optional[str] = None
    valor_padrao: Optional[Decimal] = None
    custo: Optional[Decimal] = Field(default=None, ge=0, max_digits=15, decimal_places=2)
    trib_issqn: int = 1
    tp_ret_issqn: int = 1
    aliquota_iss: Optional[Decimal] = None
    piscofins_cst: Optional[str] = "00"
    tp_ret_piscofins: int = 0
    aliq_pis: Optional[Decimal] = Field(default=None, ge=0, le=100)
    aliq_cofins: Optional[Decimal] = Field(default=None, ge=0, le=100)
    p_trib_fed: Optional[Decimal] = Field(default=None, ge=0, le=100)
    p_trib_est: Optional[Decimal] = Field(default=None, ge=0, le=100)
    p_trib_mun: Optional[Decimal] = Field(default=None, ge=0, le=100)
    ibscbs_c_ind_op: Optional[str] = None
    ibscbs_cst: Optional[str] = None
    ibscbs_c_class_trib: Optional[str] = None

    @field_validator("cod_nbs", "ibscbs_c_ind_op", "ibscbs_cst", "ibscbs_c_class_trib")
    @classmethod
    def limpar(cls, v):
        return re.sub(r"\D", "", v) or None if v else None


CAMPOS_SERVICO = ["id"] + list(ServicoIn.model_fields)


@api.post("/importar-xml")
async def importar_xml(arquivo: UploadFile = File(...), e: m.Empresa = Depends(empresa_atual)):
    """Lê o XML de uma NFS-e (ou DPS) já emitida e devolve serviço e cliente para pré-preencher os cadastros."""
    from ..importar import ErroImportacao, ler_xml_nfse
    dados = await arquivo.read()
    if len(dados) > 2_000_000:
        erro(400, "O arquivo é grande demais para ser o XML de uma nota.")
    try:
        r = ler_xml_nfse(dados)
    except ErroImportacao as ex:
        erro(400, str(ex))
    r["outro_prestador"] = bool(r["prestador_cnpj"]) and r["prestador_cnpj"] != e.cnpj
    return r


@api.get("/cindop")
def listar_cindop(u: m.Usuario = Depends(usuario_atual)):
    """Tabela oficial de indicadores de operação do IBS/CBS (só os de NFS-e)."""
    return CINDOP


@api.get("/codigos")
def listar_codigos(u: m.Usuario = Depends(usuario_atual), db: Session = Depends(obter_sessao)):
    """Listas oficiais para o cadastro do serviço: códigos de tributação, NBS e cClassTrib aceitos em NFS-e."""
    t = K.tabela(db)
    return {"servicos": list(t["servicos"].items()), "nbs": list(t["nbs"].items()),
            "classes": [[c, x["nome"]] for c, x in t["classes"].items()], **K.situacao(db)}


@api.get("/codigos/relacao")
def relacao_codigos(cod_trib_nac: str = Query(pattern=r"^\d{6}$"), u: m.Usuario = Depends(usuario_atual),
                    db: Session = Depends(obter_sessao)):
    """O que a tabela oficial de correlação traz para este código de tributação."""
    return K.relacao(db, cod_trib_nac)


@api.get("/servicos")
def listar_servicos(e: m.Empresa = Depends(empresa_atual), db: Session = Depends(obter_sessao)):
    q = select(m.Servico).where(m.Servico.empresa_id == e.id, m.Servico.ativo.is_(True)).order_by(m.Servico.nome)
    fiscal = L.tem(e, "notas")
    return [{**_dict(s, CAMPOS_SERVICO), "valor_minimo": minimo(e, s.custo),
             "pendencias": [p for p in pendencias(e, s) if p["onde"] == "servico"] if fiscal else [],
             "avisos_codigos": K.avisos(db, s) if fiscal and s.cod_trib_nac else [],
             "conferencia": T.situacao(db, e, s) if fiscal and s.cod_trib_nac else None} for s in db.scalars(q)]


def _conferir_fiscal(d: ServicoIn, e: m.Empresa):
    """Com o módulo de notas, o código é obrigatório, e fora do Simples CST tributável precisa das alíquotas."""
    if not L.tem(e, "notas"):
        return
    if not d.cod_trib_nac:
        erro(400, "Informe o código de tributação nacional do serviço.")
    if (e.op_simples == 1 and d.piscofins_cst in ("01", "02")
            and not ((d.aliq_pis or 0) > 0 or (d.aliq_cofins or 0) > 0)):
        erro(400, "Com PIS/COFINS tributável (CST 01 ou 02), informe as alíquotas de PIS e COFINS. "
                  "Comuns: lucro presumido 0,65% e 3%; lucro real 1,65% e 7,6%. Confirme com seu contador.")


@api.post("/servicos")
def criar_servico(d: ServicoIn, e: m.Empresa = Depends(empresa_cadastros), db: Session = Depends(obter_sessao)):
    _conferir_fiscal(d, e)
    s = m.Servico(empresa_id=e.id, codigos_conferidos_em=m.agora(), **d.model_dump())
    db.add(s)
    db.commit()
    return _dict(s, CAMPOS_SERVICO)


@api.put("/servicos/{id_}")
def editar_servico(id_: int, d: ServicoIn, e: m.Empresa = Depends(empresa_cadastros), db: Session = Depends(obter_sessao)):
    s = _do_tenant(db, m.Servico, id_, e)
    _conferir_fiscal(d, e)
    novo_custo = "custo" in d.model_fields_set and d.custo != s.custo
    for k, v in d.model_dump(exclude=set() if "custo" in d.model_fields_set else {"custo"}).items():
        setattr(s, k, v)
    s.codigos_conferidos_em = m.agora()
    if novo_custo:
        completar_vendas(db, s)
    db.commit()
    return _dict(s, CAMPOS_SERVICO)


@api.delete("/servicos/{id_}")
def remover_servico(id_: int, e: m.Empresa = Depends(empresa_cadastros), db: Session = Depends(obter_sessao)):
    _do_tenant(db, m.Servico, id_, e).ativo = False
    db.commit()
    return {"ok": True}


@api.get("/aliquota-iss")
def aliquota_iss(cod_trib_nac: str = Query(pattern=r"^\d{6}$"), trib_issqn: int = Query(1, ge=1, le=4),
                 tp_ret_issqn: int = Query(1, ge=1, le=3), retencao_da_nota: bool = False, cliente_id: Optional[int] = None,
                 local: str = Query("empresa", pattern="^(empresa|municipio|exterior)$"),
                 cod_municipio_prest: Optional[str] = Query(None, pattern=r"^\d{7}$"),
                 e: m.Empresa = Depends(empresa_atual), db: Session = Depends(obter_sessao)):
    """Alíquota do ISS da cidade onde o imposto é devido, e se ela vai na nota."""
    from ..motor.dps import Servico
    from ..parametros_municipais import explicar
    cli = _do_tenant(db, m.Cliente, cliente_id, e) if cliente_id else None
    if tp_ret_issqn == 1 and not retencao_da_nota and cli and cli.retem_iss:
        tp_ret_issqn = 2
    sv = Servico(cod_trib_nac=cod_trib_nac, descricao="", valor=Decimal(0), trib_issqn=trib_issqn,
                 tp_ret_issqn=tp_ret_issqn,
                 cod_local_prestacao=(cod_municipio_prest or "") if local == "municipio" else e.cod_municipio,
                 cod_pais_prestacao="??" if local == "exterior" else None)
    r = explicar(db, e, sv, cli.cod_municipio if cli else None)
    db.commit()
    return r


# ------------------------------------------------------------------ notas
class RetencoesIn(BaseModel):
    """Retenções informadas na própria nota (vazio = usa o que está no cadastro do serviço)."""
    tp_ret_issqn: Optional[int] = Field(default=None, ge=1, le=3)
    aliquota_iss: Optional[Decimal] = Field(default=None, ge=0, le=100)
    irrf: Optional[Decimal] = Field(default=None, ge=0)
    cp: Optional[Decimal] = Field(default=None, ge=0)
    csll: Optional[Decimal] = Field(default=None, ge=0)
    pis: Optional[Decimal] = Field(default=None, ge=0)
    cofins: Optional[Decimal] = Field(default=None, ge=0)


class ComExtIn(BaseModel):
    md_prestacao: Optional[int] = Field(default=None, ge=0, le=4)
    vinc_prest: Optional[int] = None
    tp_moeda: Optional[str] = None
    v_serv_moeda: Optional[Decimal] = Field(default=None, ge=0)   # antigo (antes da NT 009 2.12); vira vFatura
    n_fatura: Optional[str] = Field(default=None, max_length=20)
    v_fatura: Optional[Decimal] = Field(default=None, ge=0)
    n_cont_cambio: Optional[str] = Field(default=None, max_length=20)
    mec_af_comex_p: Optional[str] = None
    mec_af_comex_t: Optional[str] = None
    mov_temp_bens: Optional[int] = None
    mdic: Optional[int] = Field(default=None, ge=0, le=1)


class EventoIn(BaseModel):
    nome: Optional[str] = Field(default=None, max_length=255)
    dt_ini: Optional[dt.date] = None
    dt_fim: Optional[dt.date] = None
    id_evento: Optional[str] = Field(default=None, max_length=30)
    cep: Optional[str] = None
    logradouro: Optional[str] = None
    numero: Optional[str] = None
    bairro: Optional[str] = None


class ExtrasIn(BaseModel):
    """Descontos, local da prestação e informações complementares da nota."""
    desc_incond: Optional[Decimal] = Field(default=None, ge=0)
    desc_cond: Optional[Decimal] = Field(default=None, ge=0)
    info_compl: Optional[str] = Field(default=None, max_length=2000)
    local: Optional[str] = Field(default=None, pattern="^(empresa|municipio|exterior)$")
    cod_municipio_prest: Optional[str] = None
    cod_pais_prest: Optional[str] = None
    comext: Optional[ComExtIn] = None
    tp_imunidade: Optional[int] = Field(default=None, ge=0, le=9)
    exig_susp_tipo: Optional[int] = Field(default=None, ge=1, le=2)
    exig_susp_processo: Optional[str] = Field(default=None, max_length=30)
    bm_numero: Optional[str] = Field(default=None, max_length=14)
    bm_v_red: Optional[Decimal] = Field(default=None, ge=0)
    bm_p_red: Optional[Decimal] = Field(default=None, ge=0, le=100)
    ajuste_bc_p: Optional[Decimal] = Field(default=None, ge=0, le=100)
    ajuste_bc_v: Optional[Decimal] = Field(default=None, ge=0)
    interm_cliente_id: Optional[int] = None
    obra_insc_imob: Optional[str] = Field(default=None, max_length=30)
    obra_cno: Optional[str] = Field(default=None, max_length=30)
    obra_cib: Optional[str] = Field(default=None, max_length=30)
    evento: Optional[EventoIn] = None


class EmitirIn(BaseModel):
    cliente_id: int
    servico_id: int
    valor: Decimal = Field(gt=0)
    descricao: Optional[str] = None
    competencia: Optional[dt.date] = None
    retencoes: Optional[RetencoesIn] = None
    extras: Optional[ExtrasIn] = None
    # chave única do pedido: repetir a mesma chave devolve a nota já criada, sem duplicar
    chave_pedido: Optional[str] = Field(default=None, min_length=8, max_length=80, pattern=r"^[A-Za-z0-9._:-]+$")
    venda_id: Optional[int] = None      # venda que esta nota documenta
    # só prepara a nota; ela vai para a Sefin quando uma pessoa aprovar (POST /notas/{id}/aprovar)
    aguardar_aprovacao: bool = False
    # a pessoa viu as informações fiscais que faltam e confirmou (sem isso: HTTP 428)
    ciente_pendencias: bool = False

    def ret(self):
        return self.retencoes.model_dump() if self.retencoes else None

    def ext(self):
        return self.extras.model_dump() if self.extras else None

    def pedido(self, chave_cabecalho: Optional[str] = None) -> O.Pedido:
        return O.Pedido(cliente_id=self.cliente_id, servico_id=self.servico_id, valor=self.valor,
                        descricao=self.descricao, competencia=self.competencia, retencoes=self.ret(),
                        extras=self.ext(), chave=self.chave_pedido or chave_cabecalho,
                        venda_id=self.venda_id, ciente_pendencias=self.ciente_pendencias)


class MotivoIn(BaseModel):
    codigo: str = "1"
    motivo: str = Field(min_length=15, max_length=255)


class SubstituirIn(EmitirIn, MotivoIn):
    codigo: str = "99"


def _rotulo(n: m.Nota) -> str:
    """Identifica a nota nas mensagens: DPS (é o número que o portal usa), NFS-e se houver, cliente e valor."""
    nfse = f", NFS-e nº {n.numero_nfse}" if n.numero_nfse else ""
    cli = (n.snapshot or {}).get("cliente") or ""
    valor = f"R$ {n.valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".") if n.valor is not None else ""
    extra = " · ".join(x for x in (cli, valor) if x)
    return f"DPS nº {n.numero_dps}{nfse}" + (f" ({extra})" if extra else "")


def _erro_atual(x: dict) -> dict:
    """Refaz a tradução com o texto atual (notas antigas guardaram mensagens desatualizadas)."""
    from ..motor.erros import traduzir
    if re.fullmatch(r"E\d+", x.get("codigo") or ""):
        return {**x, "mensagem": traduzir(x["codigo"], x.get("descricao", ""))}
    if (x.get("codigo") or "").isdigit():
        from ..motor.sefin import falha_de_comunicacao
        f = falha_de_comunicacao(int(x["codigo"]), {"_texto": x.get("descricao", "")})
        if f:
            return {"codigo": f.codigo, "descricao": f.descricao, "mensagem": f.mensagem}
    return x


def _nota(n: m.Nota, completo=False):
    from ..email_nota import motivo_salvo
    d = {"id": n.id, "situacao": n.situacao, "numero_nfse": n.numero_nfse,
         # nota esperando aprovação ainda não tem número de DPS (é escolhido no envio)
         "numero_dps": n.numero_dps if (n.numero_dps or 0) > 0 else None,
         "venda_id": n.venda_id, "origem": n.origem or "tela", "chave_pedido": n.chave_pedido,
         "aprovado_em": n.aprovado_em.isoformat() if n.aprovado_em else None, "aprovado_via": n.aprovado_via,
         "serie": n.serie, "chave": n.chave, "cliente": n.snapshot.get("cliente"),
         "cliente_id": n.cliente_id, "servico_id": n.servico_id,
         "documento": n.snapshot.get("documento"), "descricao": n.descricao, "valor": str(n.valor),
         "competencia": n.competencia.isoformat(), "criado_em": n.criado_em.isoformat(),
         "ambiente": n.ambiente, "erros": [_erro_atual(x) for x in (n.erros or [])],
         "substitui_id": n.substitui_id, "retencoes": (n.snapshot or {}).get("retencoes") or {},
         "extras": (n.snapshot or {}).get("extras") or {},
         "email_situacao": n.email_situacao, "email_para": n.email_para,
         "email_em": n.email_em.isoformat() if n.email_em else None,
         "email_erro": n.email_erro,
         "email_motivo": motivo_salvo(n.email_erro) if n.email_situacao == "erro" else None,
         "email_proxima": n.email_proxima.isoformat() if n.email_proxima else None,
         "proxima_tentativa": n.proxima_tentativa.isoformat() if n.proxima_tentativa
         and n.situacao in ("pendente", "enviando") else None}
    if n.substitui_id:
        from sqlalchemy.orm import object_session
        orig = object_session(n).get(m.Nota, n.substitui_id)
        d["substitui_numero"] = orig.numero_nfse if orig else None
    if completo:
        d["eventos"] = [{"tipo": ev.tipo, "motivo": ev.motivo, "situacao": ev.situacao,
                         "criado_em": ev.criado_em.isoformat(), "erros": ev.erros or []} for ev in n.eventos]
        d["leiaute"] = n.leiaute
        d["id_dps"] = n.id_dps
        d["tentativas"] = n.tentativas
        from sqlalchemy.orm import object_session
        if n.substitui_id:
            orig = object_session(n).get(m.Nota, n.substitui_id)
            d["substitui"] = {"id": orig.id, "numero_nfse": orig.numero_nfse, "valor": str(orig.valor),
                              "competencia": orig.competencia.isoformat(), "situacao": orig.situacao} if orig else None
            d["motivo_substituicao"] = (n.snapshot or {}).get("motivo")
            if orig and orig.situacao == "autorizada":
                emp = object_session(n).get(m.Empresa, n.empresa_id)
                d["substituicao_restrita"] = E.substituicao_restrita(orig, emp)
        if n.situacao == "autorizada":
            d["substituicao_restrita"] = E.substituicao_restrita(n, object_session(n).get(m.Empresa, n.empresa_id))
    return d


def _chave_cabecalho(req: Request) -> Optional[str]:
    v = (req.headers.get("Idempotency-Key") or "").strip()
    if v and not re.fullmatch(r"[A-Za-z0-9._:-]{8,80}", v):
        erro(400, "Idempotency-Key inválida: use de 8 a 80 letras, números, ponto, hífen, dois-pontos ou _.")
    return v or None


@api.post("/notas")
def emitir_nota(d: EmitirIn, req: Request, ctx: O.Contexto = Depends(contexto)):
    try:
        n = O.emitir(ctx, d.pedido(_chave_cabecalho(req)), d.aguardar_aprovacao)
    except E.ErroEmissao as ex:
        falha(ex)
    return _nota(n, True)


@api.post("/notas/previa")
def previa_nota(d: EmitirIn, ctx: O.Contexto = Depends(contexto)):
    """Pré-validação sem enviar: devolve o que vai na nota ou a lista do que falta."""
    try:
        return O.previa(ctx, d.pedido())
    except E.ErroEmissao as ex:
        falha(ex)


class AprovarIn(BaseModel):
    ciente_pendencias: bool = False


@api.post("/notas/{id_}/aprovar")
def aprovar_nota(id_: int, d: Optional[AprovarIn] = None, ctx: O.Contexto = Depends(contexto)):
    """Uma pessoa aprova o envio de uma nota preparada (por ela, pela recorrência ou por uma IA)."""
    try:
        n = O.aprovar(ctx, O.nota_da_empresa(ctx, id_), bool(d and d.ciente_pendencias))
    except E.ErroEmissao as ex:
        falha(ex)
    return _nota(n, True)


@api.get("/notas")
def listar_notas(situacao: Optional[str] = None, busca: str = "", inicio: Optional[dt.date] = None,
                 fim: Optional[dt.date] = None, e: m.Empresa = Depends(empresa_atual),
                 db: Session = Depends(obter_sessao)):
    """Só as notas do ambiente em uso: as de teste não se misturam com as de produção."""
    q = select(m.Nota).where(m.Nota.empresa_id == e.id, m.Nota.ambiente == e.ambiente)
    if situacao:
        q = q.where(m.Nota.situacao == situacao)
    if inicio:
        q = q.where(m.Nota.competencia >= inicio)
    if fim:
        q = q.where(m.Nota.competencia <= fim)
    notas = [_nota(n) for n in db.scalars(q.order_by(m.Nota.id.desc()).limit(500))]
    if busca:
        b = busca.lower()
        notas = [n for n in notas if b in (n["cliente"] or "").lower() or b in (n["descricao"] or "").lower()
                 or b == (n["numero_nfse"] or "") or b.removeprefix("dps").strip() == str(n["numero_dps"] or "")]
    return notas


@api.get("/notas/{id_}")
def ver_nota(id_: int, e: m.Empresa = Depends(empresa_atual), db: Session = Depends(obter_sessao)):
    return _nota(_do_tenant(db, m.Nota, id_, e), True)


class EmailIn(BaseModel):
    para: Optional[str] = None


@api.post("/notas/{id_}/email")
def enviar_email(id_: int, d: EmailIn, e: m.Empresa = Depends(empresa_cadastros), db: Session = Depends(obter_sessao)):
    from ..email_nota import enviar
    n = _do_tenant(db, m.Nota, id_, e)
    try:
        enviar(db, e, n, d.para or (n.cliente.email if n.cliente else ""))
    except E.ErroEmissao as ex:
        erro(400, ex.mensagens)
    return _nota(n, True)


@api.get("/config/email")
def config_email(_: m.Usuario = Depends(usuario_atual)):
    from ..email_nota import configurado
    return {"configurado": configurado()}


@api.get("/notas/{id_}/pdf")
def pdf_nota(id_: int, e: m.Empresa = Depends(empresa_atual), db: Session = Depends(obter_sessao)):
    return _resposta_pdf(_do_tenant(db, m.Nota, id_, e))


def _resposta_pdf(n: m.Nota) -> Response:
    try:
        pdf = E.danfse(n)
    except E.ErroEmissao as ex:
        erro(400, ex.mensagens)
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="{E.nome_arquivo(n)}.pdf"',
                             "Cache-Control": "private", "Referrer-Policy": "no-referrer"})


@api.get("/notas/{id_}/pdf/endereco")
def endereco_pdf(id_: int, u: m.Usuario = Depends(usuario_atual), e: m.Empresa = Depends(empresa_atual),
                 db: Session = Depends(obter_sessao)):
    """Endereço temporário terminado em <chave>.pdf, para o navegador abrir e salvar com o nome certo."""
    n = _do_tenant(db, m.Nota, id_, e)
    if not n.xml_nfse:
        erro(400, "Esta nota ainda não foi autorizada.")
    acesso = criar_acesso_pdf(u.id, u.versao_sessao, n.id)
    return {"numero": n.numero_nfse, "url": f"/api/notas/{n.id}/pdf/{acesso}/{E.nome_arquivo(n)}.pdf"}


@api.get("/notas/{id_}/pdf/{acesso}/{arquivo}", include_in_schema=False)
def pdf_por_endereco(id_: int, acesso: str, arquivo: str, db: Session = Depends(obter_sessao)):
    uid, versao = ler_acesso_pdf(acesso, id_) or (None, None)
    u = db.get(m.Usuario, uid) if uid else None
    n = db.get(m.Nota, id_)
    if not u or versao != (u.versao_sessao or 0) or not n or not O.vinculo(db, u, n.empresa_id):
        erro(401, "Este endereço venceu. Abra o PDF de novo pelo Drux.")
    return _resposta_pdf(n)


@api.get("/notas/{id_}/xml")
def xml_nota(id_: int, e: m.Empresa = Depends(empresa_atual), db: Session = Depends(obter_sessao)):
    n = _do_tenant(db, m.Nota, id_, e)
    if not n.xml_nfse:
        erro(400, "Esta nota ainda não foi autorizada.")
    return Response(n.xml_nfse, media_type="application/xml",
                    headers={"Content-Disposition": f'attachment; filename="{E.nome_arquivo(n)}.xml"'})


@api.post("/notas/{id_}/cancelar")
def cancelar_nota(id_: int, d: MotivoIn, ctx: O.Contexto = Depends(contexto)):
    try:
        n = O.nota_da_empresa(ctx, id_)
        O.cancelar(ctx, n, d.codigo, d.motivo)
    except E.ErroEmissao as ex:
        falha(ex)
    return _nota(n, True)


@api.post("/notas/{id_}/substituir")
def substituir_nota(id_: int, d: SubstituirIn, req: Request, ctx: O.Contexto = Depends(contexto)):
    try:
        n = O.substituir(ctx, O.nota_da_empresa(ctx, id_), d.pedido(_chave_cabecalho(req)), d.codigo, d.motivo,
                         d.aguardar_aprovacao)
    except E.ErroEmissao as ex:
        falha(ex)
    return _nota(n, True)


class ReenviarIn(BaseModel):
    cliente_id: Optional[int] = None
    servico_id: Optional[int] = None
    valor: Optional[Decimal] = Field(default=None, gt=0)
    descricao: Optional[str] = None
    competencia: Optional[dt.date] = None
    codigo: Optional[str] = None
    motivo: Optional[str] = None
    retencoes: Optional[RetencoesIn] = None
    extras: Optional[ExtrasIn] = None


@api.post("/notas/{id_}/reenviar")
def reenviar_nota(id_: int, d: Optional[ReenviarIn] = None, ctx: O.Contexto = Depends(contexto)):
    db = ctx.db
    try:
        n = O.nota_da_empresa(ctx, id_)
        n = O.reenviar(ctx, n, ({**d.model_dump(exclude={"retencoes", "extras"}),
                                   **({"retencoes": d.retencoes.model_dump()} if d.retencoes else {}),
                                   **({"extras": d.extras.model_dump()} if d.extras else {})}) if d else None)
    except E.ErroEmissao as ex:
        db.rollback()
        falha(ex)
    return _nota(n, True)


@api.delete("/notas/{id_}")
def excluir_nota(id_: int, ctx: O.Contexto = Depends(contexto)):
    try:
        O.descartar(ctx, O.nota_da_empresa(ctx, id_))
    except E.ErroEmissao as ex:
        falha(ex)
    return {"ok": True}


@api.post("/notas/reenviar")
def reenviar_todas(ctx: O.Contexto = Depends(contexto)):
    """Reenvia, uma a uma, as notas do ambiente atual que não foram emitidas."""
    e, db = ctx.empresa, ctx.db
    if not O.pode(ctx.perfil, "emitir"):
        erro(403, f"Seu perfil ({ctx.perfil}) não permite {O.NOMES_ACAO['emitir']}.")
    ids = db.scalars(select(m.Nota.id).where(m.Nota.empresa_id == e.id, m.Nota.ambiente == e.ambiente,
                                             m.Nota.situacao.in_(E.REENVIAVEIS)).order_by(m.Nota.id)).all()
    resultado = {"emitidas": 0, "ainda_com_erro": 0, "aguardando": 0, "mensagens": []}
    for id_ in ids:
        n = db.get(m.Nota, id_)
        try:
            n = O.reenviar(ctx, n)
        except E.ErroEmissao as ex:
            db.rollback()
            resultado["ainda_com_erro"] += 1
            resultado["mensagens"] += [f"{_rotulo(n)}: {x}" for x in ex.mensagens]
            continue
        chave = {"autorizada": "emitidas", "pendente": "aguardando"}.get(n.situacao, "ainda_com_erro")
        resultado[chave] += 1
        if n.situacao in ("rejeitada", "pendente"):
            resultado["mensagens"] += [f"{_rotulo(n)}: {x['mensagem']}" for x in (n.erros or [])]
        if any(x.get("codigo") in ("ACESSO_NEGADO", "MUITAS_TENTATIVAS") for x in (n.erros or [])):
            resultado["mensagens"].append("Parei o reenvio para não piorar o bloqueio do portal. Tente de novo em alguns minutos.")
            break
    return resultado


@api.post("/notas/{id_}/atualizar")
def atualizar_nota(id_: int, ctx: O.Contexto = Depends(contexto)):
    try:
        n = O.nota_da_empresa(ctx, id_)
        if n.situacao not in ("pendente", "enviando"):
            erro(400, "Só notas pendentes precisam ser atualizadas.")
        O.atualizar_pendente(ctx, n)
    except E.ErroEmissao as ex:
        falha(ex)
    return _nota(n, True)


# ------------------------------------------------------------------ painel e exportação
@api.get("/painel")
def painel(ctx: O.Contexto = Depends(contexto)):
    e, db = ctx.empresa, ctx.db
    hoje = dt.date.today()
    validas = select(func.coalesce(func.sum(m.Nota.valor), 0), func.count()).where(
        m.Nota.empresa_id == e.id, m.Nota.ambiente == e.ambiente, m.Nota.situacao == "autorizada")
    mes = db.execute(validas.where(extract("year", m.Nota.competencia) == hoje.year,
                                   extract("month", m.Nota.competencia) == hoje.month)).one()
    ano = db.execute(validas.where(extract("year", m.Nota.competencia) == hoje.year)).one()
    total_ano = Decimal(ano[0])
    alertas = []
    if e.op_simples == 2 and L.tem(e, "notas") and total_ano >= LIMITE_MEI * Decimal("0.8"):
        alertas.append(f"Você já faturou {total_ano / LIMITE_MEI:.0%} do limite anual do MEI (R$ 81 mil).")
    cert = _info_cert(E.certificado_ativo(db, e))
    if not cert and L.tem(e, "notas"):
        alertas.append("Envie o certificado digital A1 para começar a emitir.")
    elif cert and cert["dias_restantes"] <= 30:
        alertas.append(f"O certificado digital vence em {cert['dias_restantes']} dias. Providencie a renovação.")
    pendentes = db.scalar(select(func.count()).where(m.Nota.empresa_id == e.id, m.Nota.ambiente == e.ambiente,
                                                     m.Nota.situacao.in_(("pendente", "enviando"))))
    if pendentes:
        alertas.append(f"{pendentes} nota(s) aguardando confirmação do portal.")
    from ..financeiro import sem_nota
    notas = L.tem(e, "notas")
    devidas = db.scalar(select(func.count()).select_from(m.Venda).where(*sem_nota(e))) if L.tem(e, "financeiro") else 0
    if devidas:
        alertas.append(f"{devidas} venda(s) com serviço prestado e nota ainda não emitida. Emita em Vendas.")
    from ..banco import alertas as alertas_banco
    from ..nota_automatica import alertas as alertas_nota
    alertas += alertas_banco(db, e) + alertas_nota(db, e)
    if e.ambiente == "restrita" and notas:
        alertas.append("Ambiente de testes: as notas não têm validade jurídica.")
    # uma linha por informação que falta, com os serviços em que ela falta
    faltas: dict[str, dict] = {}
    rever: list[str] = []
    for s in db.scalars(select(m.Servico).where(m.Servico.empresa_id == e.id, m.Servico.ativo.is_(True))) if notas else ():
        for p in pendencias(e, s):
            faltas.setdefault(p["campo"], {**p, "servicos": []})["servicos"].append(s.nome)
        if s.cod_trib_nac and K.avisos(db, s):
            rever.append(s.nome)
    if rever:
        alertas.append(f"As tabelas oficiais de códigos fiscais mudaram e afetam: {', '.join(rever)}. "
                       "Confira em Serviços com seu contador.")
    if notas:
        alertas += T.alertas(db, e, ctx.perfil)
    return {"pendencias": list(faltas.values()),
            "mes": {"total": str(mes[0]), "quantidade": mes[1]},
            "ano": {"total": str(total_ano), "quantidade": ano[1]},
            "limite_mei": str(LIMITE_MEI) if e.op_simples == 2 and notas else None,
            "certificado": cert, "alertas": alertas, "empresa": e.razao_social, "ambiente": e.ambiente,
            "passos": {
                "empresa": True,
                "certificado": cert is not None or not notas,
                "cliente": bool(db.scalar(select(func.count()).where(m.Cliente.empresa_id == e.id, m.Cliente.ativo.is_(True)))),
                "servico": bool(db.scalar(select(func.count()).where(m.Servico.empresa_id == e.id, m.Servico.ativo.is_(True)))),
            }}


@api.get("/exportar")
def exportar(inicio: dt.date, fim: dt.date, e: m.Empresa = Depends(empresa_atual),
             db: Session = Depends(obter_sessao)):
    notas = db.scalars(select(m.Nota).where(m.Nota.empresa_id == e.id, m.Nota.ambiente == e.ambiente,
                                            m.Nota.xml_nfse.is_not(None),
                                            m.Nota.competencia >= inicio, m.Nota.competencia <= fim))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n in notas:
            nome = f"{n.competencia:%Y-%m}/{E.nome_arquivo(n)}" + ("" if n.situacao == "autorizada" else f"-{n.situacao}")
            z.writestr(nome + ".xml", n.xml_nfse)
            try:
                z.writestr(nome + ".pdf", E.danfse(n))
            except Exception:
                pass
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/zip", headers={
        "Content-Disposition": f'attachment; filename="notas-{"teste-" if e.ambiente == "restrita" else ""}{inicio}-a-{fim}.zip"'})


@api.get("/sistema")
def sistema(db: Session = Depends(obter_sessao)):
    from ..motor.dps import LEIAUTES
    return {"leiaute_em_uso": config.leiaute_dps,
            "leiautes": {k: v.observacao for k, v in LEIAUTES.items()},
            "producao_liberada": config.permitir_producao,
            "codigos_conferidos_em": K.situacao(db)["conferido_em"]}
