"""
Tabelas. Multiempresa desde o início: todo registro de negócio tem empresa_id.
CNPJ e chave de acesso são texto (já existem versões alfanuméricas).
"""
import datetime as dt
from decimal import Decimal
from typing import Optional

from sqlalchemy import (JSON, Boolean, Date, DateTime, ForeignKey, Index, Integer, LargeBinary,
                        Numeric, String, Text, UniqueConstraint)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .config import config
from .db import Base


def agora():
    return dt.datetime.now(dt.timezone.utc)


class Usuario(Base):
    __tablename__ = "usuarios"
    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(200), unique=True, index=True)
    senha_hash: Mapped[str] = mapped_column(String(200))
    criado_em: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=agora)
    # empresa ativa (a que aparece nas telas agora); as empresas que o usuário pode usar estão em Vinculo
    empresa_id: Mapped[Optional[int]] = mapped_column(ForeignKey("empresas.id"))
    # muda quando a segurança da conta muda, e com isso encerra as sessões abertas em outros aparelhos
    versao_sessao: Mapped[Optional[int]] = mapped_column(Integer, default=0)
    # verificação em duas etapas (ver segunda_etapa.py); segredos cifrados no cofre
    totp_segredo: Mapped[Optional[bytes]] = mapped_column(LargeBinary)
    totp_pendente: Mapped[Optional[bytes]] = mapped_column(LargeBinary)
    totp_ultimo_passo: Mapped[Optional[int]] = mapped_column(Integer)
    totp_em: Mapped[Optional[dt.datetime]] = mapped_column(DateTime(timezone=True))
    codigos_reserva: Mapped[Optional[list]] = mapped_column(JSON(none_as_null=True))
    # ver contas.py
    email_confirmado_em: Mapped[Optional[dt.datetime]] = mapped_column(DateTime(timezone=True))
    termos_versao: Mapped[Optional[str]] = mapped_column(String(10))
    termos_em: Mapped[Optional[dt.datetime]] = mapped_column(DateTime(timezone=True))


class LinkEmail(Base):
    """Link mandado por e-mail para trocar a senha, confirmar o endereço ou trocar o endereço (ver contas.py)."""
    __tablename__ = "links_email"
    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), index=True)
    uso: Mapped[str] = mapped_column(String(10))                       # senha | confirmar | trocar
    email: Mapped[Optional[str]] = mapped_column(String(200))          # só em "trocar": o endereço novo
    resumo: Mapped[str] = mapped_column(String(64), unique=True)       # o segredo do link nunca é gravado
    criado_em: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=agora)
    expira_em: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
    usado_em: Mapped[Optional[dt.datetime]] = mapped_column(DateTime(timezone=True))


class Vinculo(Base):
    """Usuário ligado a uma empresa, com um perfil (um usuário pode ter várias empresas)."""
    __tablename__ = "vinculos"
    __table_args__ = (UniqueConstraint("usuario_id", "empresa_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), index=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id"), index=True)
    perfil: Mapped[str] = mapped_column(String(15), default="dono")   # dono | emissor | conferente | contador
    crc: Mapped[Optional[str]] = mapped_column(String(20))            # registro no CRC, declarado pelo contador
    criado_em: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=agora)


class Convite(Base):
    """Convite mandado pela empresa ao contador dela (ver contador.py)."""
    __tablename__ = "convites"
    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id"), index=True)
    email: Mapped[str] = mapped_column(String(200))
    resumo: Mapped[str] = mapped_column(String(64), unique=True)       # o segredo do link nunca é gravado
    criado_por: Mapped[int] = mapped_column(ForeignKey("usuarios.id"))
    criado_em: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=agora)
    expira_em: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
    encerrado_em: Mapped[Optional[dt.datetime]] = mapped_column(DateTime(timezone=True))    # aceito ou cancelado
    aceito_por: Mapped[Optional[int]] = mapped_column(ForeignKey("usuarios.id"))


class Conferencia(Base):
    """O que o contador respondeu sobre os códigos de um serviço. Só recebe linhas novas: é o histórico."""
    __tablename__ = "conferencias"
    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id"), index=True)
    servico_id: Mapped[int] = mapped_column(ForeignKey("servicos.id"), index=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"))
    nome: Mapped[str] = mapped_column(String(120))                     # como estavam no dia da conferência
    crc: Mapped[Optional[str]] = mapped_column(String(20))
    resultado: Mapped[str] = mapped_column(String(10))                 # conferido | corrigir
    observacao: Mapped[Optional[str]] = mapped_column(String(500))
    impressao: Mapped[str] = mapped_column(String(64))                 # muda se algum dado conferido mudar
    dados: Mapped[dict] = mapped_column(JSON)                          # os códigos que ele viu
    em: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=agora)


class Empresa(Base):
    __tablename__ = "empresas"
    id: Mapped[int] = mapped_column(primary_key=True)
    cnpj: Mapped[str] = mapped_column(String(14), unique=True)
    razao_social: Mapped[str] = mapped_column(String(200))
    nome_fantasia: Mapped[Optional[str]] = mapped_column(String(200))
    cod_municipio: Mapped[str] = mapped_column(String(7))
    uf: Mapped[Optional[str]] = mapped_column(String(2))
    op_simples: Mapped[int] = mapped_column(Integer)               # 1 não optante, 2 MEI, 3 ME/EPP
    reg_ap_trib_sn: Mapped[Optional[int]] = mapped_column(Integer)
    apuracao_lucro: Mapped[Optional[str]] = mapped_column(String(10))   # fora do Simples: presumido ou real
    reg_esp_trib: Mapped[int] = mapped_column(Integer, default=0)
    inscricao_municipal: Mapped[Optional[str]] = mapped_column(String(30))
    informar_im: Mapped[bool] = mapped_column(Boolean, default=False)
    fone: Mapped[Optional[str]] = mapped_column(String(20))
    email: Mapped[Optional[str]] = mapped_column(String(200))
    ambiente: Mapped[str] = mapped_column(String(10), default="restrita")
    serie: Mapped[str] = mapped_column(String(5), default="1")
    numero_inicial: Mapped[int] = mapped_column(Integer, default=1)   # para quem já emitiu antes
    # série e próximo número guardados por ambiente; os campos acima valem para o ambiente atual
    numeracao_ambientes: Mapped[Optional[dict]] = mapped_column(JSON)
    p_tot_trib_sn: Mapped[Optional[Decimal]] = mapped_column(Numeric(5, 2))
    enviar_email_auto: Mapped[Optional[bool]] = mapped_column(Boolean, default=True)
    # nota automática (ver nota_automatica.py): quem ligou e em qual ambiente; em outro ambiente ela não vale
    nota_automatica_por: Mapped[Optional[int]] = mapped_column(ForeignKey("usuarios.id", use_alter=True))
    nota_automatica_ambiente: Mapped[Optional[str]] = mapped_column(String(10))
    nota_automatica_quando: Mapped[Optional[str]] = mapped_column(String(12))   # recebimento (padrão) | venda
    # valor mínimo de venda (ver margem.py)
    margem_tipo: Mapped[Optional[str]] = mapped_column(String(10))   # percentual | reais; vazio = não definida
    margem_minima: Mapped[Optional[Decimal]] = mapped_column(Numeric(15, 2))
    imposto_estimado: Mapped[Optional[Decimal]] = mapped_column(Numeric(5, 2))   # vazio = a carga do Simples informada
    # módulos contratados (ver planos.py): notas | financeiro | completo; vazio = empresa de antes dos planos, completo
    plano: Mapped[Optional[str]] = mapped_column(String(12), default=lambda: config.plano_inicial)
    financeiro_desde: Mapped[Optional[dt.datetime]] = mapped_column(DateTime(timezone=True))   # só se veio depois
    notas_desde: Mapped[Optional[dt.datetime]] = mapped_column(DateTime(timezone=True))
    criado_em: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=agora)


class Certificado(Base):
    __tablename__ = "certificados"
    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id"), index=True)
    pfx_cifrado: Mapped[bytes] = mapped_column(LargeBinary)
    senha_cifrada: Mapped[bytes] = mapped_column(LargeBinary)
    titular: Mapped[str] = mapped_column(String(300))
    cnpj: Mapped[Optional[str]] = mapped_column(String(14))
    validade: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
    emissor: Mapped[Optional[str]] = mapped_column(String(300))
    ativo: Mapped[bool] = mapped_column(Boolean, default=True)
    consentimento_em: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=agora)
    enviado_por: Mapped[Optional[int]] = mapped_column(ForeignKey("usuarios.id"))


class Cliente(Base):
    __tablename__ = "clientes"
    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id"), index=True)
    nome: Mapped[str] = mapped_column(String(200))
    documento: Mapped[Optional[str]] = mapped_column(String(14))
    nif: Mapped[Optional[str]] = mapped_column(String(40))
    cod_pais: Mapped[str] = mapped_column(String(2), default="BR")
    cod_municipio: Mapped[Optional[str]] = mapped_column(String(7))
    cidade: Mapped[Optional[str]] = mapped_column(String(100))
    uf: Mapped[Optional[str]] = mapped_column(String(60))
    cep: Mapped[Optional[str]] = mapped_column(String(15))
    logradouro: Mapped[Optional[str]] = mapped_column(String(200))
    numero: Mapped[Optional[str]] = mapped_column(String(20))
    complemento: Mapped[Optional[str]] = mapped_column(String(100))
    bairro: Mapped[Optional[str]] = mapped_column(String(100))
    inscricao_municipal: Mapped[Optional[str]] = mapped_column(String(30))
    fone: Mapped[Optional[str]] = mapped_column(String(20))
    email: Mapped[Optional[str]] = mapped_column(String(200))
    retem_iss: Mapped[bool] = mapped_column(Boolean, default=False)
    ativo: Mapped[bool] = mapped_column(Boolean, default=True)


class Servico(Base):
    __tablename__ = "servicos"
    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id"), index=True)
    nome: Mapped[str] = mapped_column(String(120))
    descricao: Mapped[str] = mapped_column(Text)
    cod_trib_nac: Mapped[str] = mapped_column(String(6))   # vazio só em empresa sem o módulo de notas
    cod_nbs: Mapped[Optional[str]] = mapped_column(String(9))
    valor_padrao: Mapped[Optional[Decimal]] = mapped_column(Numeric(15, 2))
    custo: Mapped[Optional[Decimal]] = mapped_column(Numeric(15, 2))   # o que a empresa paga por venda; nunca vai na nota
    trib_issqn: Mapped[int] = mapped_column(Integer, default=1)
    tp_ret_issqn: Mapped[int] = mapped_column(Integer, default=1)
    aliquota_iss: Mapped[Optional[Decimal]] = mapped_column(Numeric(5, 2))
    piscofins_cst: Mapped[Optional[str]] = mapped_column(String(2), default="00")
    tp_ret_piscofins: Mapped[int] = mapped_column(Integer, default=0)
    # empresas fora do Simples: PIS/COFINS de apuração própria e tributos aproximados (Lei 12.741)
    aliq_pis: Mapped[Optional[Decimal]] = mapped_column(Numeric(5, 2))
    aliq_cofins: Mapped[Optional[Decimal]] = mapped_column(Numeric(5, 2))
    p_trib_fed: Mapped[Optional[Decimal]] = mapped_column(Numeric(5, 2))
    p_trib_est: Mapped[Optional[Decimal]] = mapped_column(Numeric(5, 2))
    p_trib_mun: Mapped[Optional[Decimal]] = mapped_column(Numeric(5, 2))
    ibscbs_c_ind_op: Mapped[Optional[str]] = mapped_column(String(6))
    ibscbs_cst: Mapped[Optional[str]] = mapped_column(String(3))
    ibscbs_c_class_trib: Mapped[Optional[str]] = mapped_column(String(6))
    # quando a pessoa salvou os códigos pela última vez (não repete aviso de mudança anterior a isso)
    codigos_conferidos_em: Mapped[Optional[dt.datetime]] = mapped_column(DateTime(timezone=True))
    ativo: Mapped[bool] = mapped_column(Boolean, default=True)


class TabelaCodigos(Base):
    """Tabelas oficiais dos códigos fiscais em uso (uma linha só). Ver codigos_fiscais.py."""
    __tablename__ = "tabela_codigos"
    id: Mapped[int] = mapped_column(primary_key=True)
    dados: Mapped[Optional[str]] = mapped_column(Text, deferred=True) # JSON (grande: só é lido quando muda)
    identidade: Mapped[Optional[str]] = mapped_column(String(12))     # muda quando o conteúdo muda
    removidas: Mapped[Optional[dict]] = mapped_column(JSON)           # "subitem|nbs|tipo|código": quando saiu
    mudou_em: Mapped[Optional[dt.datetime]] = mapped_column(DateTime(timezone=True))
    conferido_em: Mapped[Optional[dt.datetime]] = mapped_column(DateTime(timezone=True))
    tentado_em: Mapped[Optional[dt.datetime]] = mapped_column(DateTime(timezone=True))
    erro: Mapped[Optional[str]] = mapped_column(String(300))


class Nota(Base):
    __tablename__ = "notas"
    __table_args__ = (UniqueConstraint("empresa_id", "ambiente", "serie", "numero_dps"),
                      # o mesmo pedido (mesma chave) nunca vira duas notas
                      Index("ux_notas_chave_pedido", "empresa_id", "chave_pedido", unique=True))
    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id"), index=True)
    cliente_id: Mapped[int] = mapped_column(ForeignKey("clientes.id"))
    servico_id: Mapped[int] = mapped_column(ForeignKey("servicos.id"))
    ambiente: Mapped[str] = mapped_column(String(10))
    leiaute: Mapped[str] = mapped_column(String(10))
    serie: Mapped[str] = mapped_column(String(5))
    numero_dps: Mapped[int] = mapped_column(Integer)
    id_dps: Mapped[str] = mapped_column(String(45), index=True)
    # em_aprovacao | rascunho | enviando | autorizada | rejeitada | pendente | cancelada | substituida
    # (em_aprovacao: preparada, ainda sem número de DPS definitivo, esperando uma pessoa aprovar)
    situacao: Mapped[str] = mapped_column(String(15), default="rascunho", index=True)
    chave: Mapped[Optional[str]] = mapped_column(String(50), index=True)
    numero_nfse: Mapped[Optional[str]] = mapped_column(String(15))
    descricao: Mapped[str] = mapped_column(Text)
    valor: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    competencia: Mapped[dt.date] = mapped_column(Date)
    snapshot: Mapped[dict] = mapped_column(JSON)            # dados exatos enviados
    xml_dps: Mapped[Optional[bytes]] = mapped_column(LargeBinary)
    xml_nfse: Mapped[Optional[bytes]] = mapped_column(LargeBinary)
    erros: Mapped[Optional[list]] = mapped_column(JSON)
    substitui_id: Mapped[Optional[int]] = mapped_column(ForeignKey("notas.id"))
    tentativas: Mapped[int] = mapped_column(Integer, default=0)
    # reenvio automático das notas "aguardando portal"
    tentativas_auto: Mapped[Optional[int]] = mapped_column(Integer, default=0)
    proxima_tentativa: Mapped[Optional[dt.datetime]] = mapped_column(DateTime(timezone=True))
    # e-mail ao cliente: pendente | enviado | erro | sem_email | desligado | nao_configurado
    email_situacao: Mapped[Optional[str]] = mapped_column(String(20))
    email_para: Mapped[Optional[str]] = mapped_column(String(200))
    email_em: Mapped[Optional[dt.datetime]] = mapped_column(DateTime(timezone=True))
    email_erro: Mapped[Optional[str]] = mapped_column(String(300))
    email_tentativas: Mapped[Optional[int]] = mapped_column(Integer, default=0)     # do envio automático
    email_proxima: Mapped[Optional[dt.datetime]] = mapped_column(DateTime(timezone=True))
    # de onde veio o pedido e quem aprovou o envio
    chave_pedido: Mapped[Optional[str]] = mapped_column(String(80))
    venda_id: Mapped[Optional[int]] = mapped_column(ForeignKey("vendas.id"), index=True)
    origem: Mapped[Optional[str]] = mapped_column(String(15), default="tela")   # tela | planilha | recorrencia | ia | api
    criado_por: Mapped[Optional[int]] = mapped_column(ForeignKey("usuarios.id"))
    aprovado_por: Mapped[Optional[int]] = mapped_column(ForeignKey("usuarios.id"))
    aprovado_em: Mapped[Optional[dt.datetime]] = mapped_column(DateTime(timezone=True))
    aprovado_via: Mapped[Optional[str]] = mapped_column(String(15))
    criado_em: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=agora, index=True)
    autorizada_em: Mapped[Optional[dt.datetime]] = mapped_column(DateTime(timezone=True))
    cliente: Mapped[Cliente] = relationship()
    eventos: Mapped[list["Evento"]] = relationship(back_populates="nota", order_by="Evento.id")


class Venda(Base):
    """
    Venda de serviço. Recebimento e prestação são fatos separados: a nota é devida quando o serviço é
    prestado, mesmo sem pagamento (DF: Decreto 25.508/2005, art. 75, § 1º; Decreto 43.982/2022, art. 3º).
    A nota aponta para a venda (Nota.venda_id), porque uma venda pode ter nota cancelada, substituída ou de teste.
    """
    __tablename__ = "vendas"
    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id"), index=True)
    cliente_id: Mapped[int] = mapped_column(ForeignKey("clientes.id"))
    servico_id: Mapped[int] = mapped_column(ForeignKey("servicos.id"))
    numero_pedido: Mapped[Optional[str]] = mapped_column(String(40), index=True)   # do sistema de gestão de pedidos
    descricao: Mapped[str] = mapped_column(Text)
    valor: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    data: Mapped[dt.date] = mapped_column(Date)
    vencimento: Mapped[dt.date] = mapped_column(Date, index=True)
    prestado_em: Mapped[Optional[dt.date]] = mapped_column(Date)
    recebido_em: Mapped[Optional[dt.date]] = mapped_column(Date, index=True)
    valor_recebido: Mapped[Optional[Decimal]] = mapped_column(Numeric(15, 2))   # difere com juros, desconto ou retenção
    # quanto a venda custou para a empresa: serve para a margem (margem.py) e nunca vira despesa no Financeiro
    custo: Mapped[Optional[Decimal]] = mapped_column(Numeric(15, 2))
    observacao: Mapped[Optional[str]] = mapped_column(String(500))
    cancelada_em: Mapped[Optional[dt.datetime]] = mapped_column(DateTime(timezone=True))
    # venda que esta corrigiu: o recebimento confirmado pelo banco veio dela
    corrige_id: Mapped[Optional[int]] = mapped_column(ForeignKey("vendas.id"), index=True)
    # excluída some das telas, mas a linha fica: o número não é reaproveitado e o boleto antigo não perde a origem
    excluida_em: Mapped[Optional[dt.datetime]] = mapped_column(DateTime(timezone=True))
    nota_auto: Mapped[Optional[str]] = mapped_column(String(10), index=True)   # pendente | feita | erro
    nota_auto_erro: Mapped[Optional[str]] = mapped_column(String(500))
    nota_quando: Mapped[Optional[str]] = mapped_column(String(12))   # recebimento | venda | manual; vazio = o da empresa
    criado_por: Mapped[Optional[int]] = mapped_column(ForeignKey("usuarios.id"))
    criado_em: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=agora)
    cliente: Mapped[Cliente] = relationship()
    servico: Mapped[Servico] = relationship()


class ProdutoPedido(Base):
    """Produto do relatório de pedidos: o serviço do Drux a que ele corresponde e o último preço usado (ver pedidos.py)."""
    __tablename__ = "produtos_pedido"
    __table_args__ = (UniqueConstraint("empresa_id", "produto"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id"), index=True)
    produto: Mapped[str] = mapped_column(String(200))
    servico_id: Mapped[int] = mapped_column(ForeignKey("servicos.id"))
    valor: Mapped[Decimal] = mapped_column(Numeric(15, 2))


class Lancamento(Base):
    """Despesa, ou receita que não vem de venda de serviço (rendimento, reembolso, aporte)."""
    __tablename__ = "lancamentos"
    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id"), index=True)
    tipo: Mapped[str] = mapped_column(String(10))           # despesa | receita
    descricao: Mapped[str] = mapped_column(String(200))
    categoria: Mapped[str] = mapped_column(String(60))
    pessoa: Mapped[Optional[str]] = mapped_column(String(200))   # fornecedor, ou de quem veio
    valor: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    vencimento: Mapped[dt.date] = mapped_column(Date, index=True)
    pago_em: Mapped[Optional[dt.date]] = mapped_column(Date, index=True)
    observacao: Mapped[Optional[str]] = mapped_column(String(500))
    criado_por: Mapped[Optional[int]] = mapped_column(ForeignKey("usuarios.id"))
    criado_em: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=agora)


class ConexaoInter(Base):
    """
    Chaves da integração da empresa no Banco Inter, cifradas no cofre. O Drux só pede ao banco as permissões de
    extrato e cobrança (ver motor/inter.py): não existe caminho para pagar, transferir ou fazer Pix.
    """
    __tablename__ = "conexoes_inter"
    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id"), unique=True)
    client_id_cifrado: Mapped[bytes] = mapped_column(LargeBinary)
    segredo_cifrado: Mapped[bytes] = mapped_column(LargeBinary)
    certificado_cifrado: Mapped[bytes] = mapped_column(LargeBinary)
    chave_cifrada: Mapped[bytes] = mapped_column(LargeBinary)
    validade: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
    conta: Mapped[Optional[str]] = mapped_column(String(20))        # só quando a integração tem mais de uma conta
    segredo_aviso: Mapped[str] = mapped_column(String(64), unique=True)   # parte secreta do endereço do webhook
    aviso_ligado: Mapped[bool] = mapped_column(Boolean, default=False)
    extrato_desde: Mapped[dt.date] = mapped_column(Date)
    saldo: Mapped[Optional[Decimal]] = mapped_column(Numeric(15, 2))
    boletos_em: Mapped[Optional[dt.datetime]] = mapped_column(DateTime(timezone=True))
    extrato_em: Mapped[Optional[dt.datetime]] = mapped_column(DateTime(timezone=True))
    tentado_em: Mapped[Optional[dt.datetime]] = mapped_column(DateTime(timezone=True))
    erro: Mapped[Optional[str]] = mapped_column(String(500))
    consentimento_em: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=agora)
    criado_por: Mapped[Optional[int]] = mapped_column(ForeignKey("usuarios.id"))


class Boleto(Base):
    """Cobrança (boleto com Pix) emitida no Inter para uma venda. As situações são as do Inter, mais CONFIRMANDO."""
    __tablename__ = "boletos"
    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id"), index=True)
    venda_id: Mapped[int] = mapped_column(ForeignKey("vendas.id"), index=True)
    seu_numero: Mapped[str] = mapped_column(String(15), unique=True)
    codigo_solicitacao: Mapped[Optional[str]] = mapped_column(String(60), index=True)
    situacao: Mapped[str] = mapped_column(String(20), index=True)
    valor: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    vencimento: Mapped[dt.date] = mapped_column(Date)
    nosso_numero: Mapped[Optional[str]] = mapped_column(String(20))
    linha_digitavel: Mapped[Optional[str]] = mapped_column(String(60))
    txid: Mapped[Optional[str]] = mapped_column(String(40))
    pix_copia_cola: Mapped[Optional[str]] = mapped_column(Text)
    recebido_em: Mapped[Optional[dt.date]] = mapped_column(Date)
    valor_recebido: Mapped[Optional[Decimal]] = mapped_column(Numeric(15, 2))
    cancelamento_em: Mapped[Optional[dt.datetime]] = mapped_column(DateTime(timezone=True))   # pedido ao banco
    conferido_em: Mapped[Optional[dt.datetime]] = mapped_column(DateTime(timezone=True))
    criado_por: Mapped[Optional[int]] = mapped_column(ForeignKey("usuarios.id"))
    criado_em: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=agora)
    venda: Mapped[Venda] = relationship()


class Movimento(Base):
    """
    Linha do extrato. Sozinha não entra no resumo: ela confirma uma venda ou um lançamento (que é o que conta),
    e assim o mesmo dinheiro nunca é somado duas vezes.
    """
    __tablename__ = "movimentos"
    __table_args__ = (UniqueConstraint("empresa_id", "id_transacao"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id"), index=True)
    id_transacao: Mapped[str] = mapped_column(String(120))
    data: Mapped[dt.date] = mapped_column(Date, index=True)
    entrada: Mapped[bool] = mapped_column(Boolean)
    valor: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    titulo: Mapped[str] = mapped_column(String(200))
    descricao: Mapped[Optional[str]] = mapped_column(String(300))
    pessoa: Mapped[Optional[str]] = mapped_column(String(200))
    documento: Mapped[Optional[str]] = mapped_column(String(20))
    venda_id: Mapped[Optional[int]] = mapped_column(ForeignKey("vendas.id"), index=True)
    lancamento_id: Mapped[Optional[int]] = mapped_column(ForeignKey("lancamentos.id"), index=True)
    ignorado: Mapped[bool] = mapped_column(Boolean, default=False)
    # o que a ligação mudou, para o "Desfazer" voltar exatamente ao que era
    deu_baixa: Mapped[bool] = mapped_column(Boolean, default=False)
    criou_lancamento: Mapped[bool] = mapped_column(Boolean, default=False)
    valor_antes: Mapped[Optional[Decimal]] = mapped_column(Numeric(15, 2))


class RegraExtrato(Base):
    """Linha do extrato que sempre é a mesma coisa: entra sozinha com a descrição e a categoria escolhidas."""
    __tablename__ = "regras_extrato"
    __table_args__ = (UniqueConstraint("empresa_id", "entrada", "texto"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id"), index=True)
    texto: Mapped[str] = mapped_column(String(100))         # procurado no nome, no título e na descrição da linha
    entrada: Mapped[bool] = mapped_column(Boolean)
    descricao: Mapped[str] = mapped_column(String(200))
    categoria: Mapped[str] = mapped_column(String(60))
    criado_por: Mapped[Optional[int]] = mapped_column(ForeignKey("usuarios.id"))
    criado_em: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=agora)


class Evento(Base):
    __tablename__ = "eventos"
    id: Mapped[int] = mapped_column(primary_key=True)
    nota_id: Mapped[int] = mapped_column(ForeignKey("notas.id"), index=True)
    tipo: Mapped[str] = mapped_column(String(20))           # cancelamento | substituicao
    cod_motivo: Mapped[str] = mapped_column(String(3))
    motivo: Mapped[str] = mapped_column(String(255))
    situacao: Mapped[str] = mapped_column(String(15))       # registrado | rejeitado
    xml_pedido: Mapped[Optional[bytes]] = mapped_column(LargeBinary)
    xml_evento: Mapped[Optional[bytes]] = mapped_column(LargeBinary)
    erros: Mapped[Optional[list]] = mapped_column(JSON)
    criado_em: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=agora)
    nota: Mapped[Nota] = relationship(back_populates="eventos")


class Acesso(Base):
    """Registro de acesso (Marco Civil, art. 15: guardar 6 meses) e de uso do certificado."""
    __tablename__ = "acessos"
    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[Optional[int]] = mapped_column(ForeignKey("usuarios.id"))
    empresa_id: Mapped[Optional[int]] = mapped_column(ForeignKey("empresas.id"))
    acao: Mapped[str] = mapped_column(String(60))
    ip: Mapped[Optional[str]] = mapped_column(String(45))
    detalhe: Mapped[Optional[str]] = mapped_column(String(300))
    em: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=agora, index=True)
