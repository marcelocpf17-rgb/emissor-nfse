"""Configuração lida de variáveis de ambiente (arquivo .env em desenvolvimento)."""
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

RAIZ = Path(__file__).resolve().parent.parent


class Config(BaseSettings):
    model_config = SettingsConfigDict(env_file=RAIZ / ".env", env_prefix="NFSE_", extra="ignore")

    banco: str = f"sqlite:///{RAIZ / 'dados' / 'emissor.db'}"
    pasta_arquivos: Path = RAIZ / "dados" / "arquivos"
    # Chave do cofre (Fernet, 32 bytes base64). Em produção vem do KMS/secret manager.
    chave_cofre: str = ""
    segredo_sessao: str = "troque-este-segredo-em-producao-0123456789"
    horas_sessao: int = 12
    cabecalho_ip: str = ""               # cabeçalho em que a hospedagem informa o IP real (Fly: Fly-Client-IP)
    leiaute_dps: str = "1.02"            # versão do leiaute em uso (trocar sem novo código)
    ver_aplic: str = "DRUX-0.1"
    serie_padrao: str = "1"              # série das emissões do Drux (webservice; faixa 1 a 49999)
    # Emissões com validade jurídica: precisa da liberação geral E do CNPJ da empresa na lista
    # (separados por vírgula). Lista vazia = nenhuma empresa emite em produção.
    permitir_producao: bool = False
    producao_cnpjs: str = ""
    # Planos (planos.py): o de quem se cadastra agora, e as empresas cujos donos administram os planos dos clientes
    plano_inicial: Literal["notas", "financeiro", "completo"] = "notas"
    admin_cnpjs: str = ""
    simular_sefin: bool = False          # modo demonstração: não fala com o portal nem com o banco
    url_publica: str = ""                # endereço do site, para o banco avisar os pagamentos (vazio = sem aviso)
    esperas_retentativa: tuple[int, ...] = (2, 5, 10)
    # Reenvio automático das notas "aguardando portal" (mesmo XML, sem risco de duplicar)
    reenvio_automatico: bool = True
    reenvio_intervalos_min: tuple[int, ...] = (5, 10, 20, 30, 60, 120)
    reenvio_limite_horas: int = 48
    # Ambientes (tpAmb) que já usam o XSD da NT 009 de 20/10/2026, com CST e cClassTrib
    # direto em IBSCBS/valores/trib. Os demais seguem o leiaute anterior (trib/gIBSCBS/CST).
    # Desde 08/12/2026 o XSD de produção (pacote 20261208) também tem CST/cClassTrib direto em trib.
    ibscbs_trib_direto: tuple[int, ...] = (1, 2)
    validar_xsd: bool = True
    conferir_codigos: bool = True        # confere todo dia as tabelas oficiais de códigos fiscais
    # E-mail da nota ao cliente (SMTP de um serviço como Brevo, Resend ou Amazon SES)
    smtp_host: str = ""
    smtp_porta: int = 587
    smtp_usuario: str = ""
    smtp_senha: str = ""
    email_remetente: str = "Drux <notas@drux.com.br>"
    email_simulado: bool = False         # testes: guarda os e-mails em memória em vez de enviar             # confere a DPS no XSD oficial antes de enviar


config = Config()
