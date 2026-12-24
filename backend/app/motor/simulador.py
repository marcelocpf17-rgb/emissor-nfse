"""
Sefin simulada: responde como a API real, sem rede e sem certificado verdadeiro.
Usada nos testes e no modo de demonstração (NFSE_SIMULAR_SEFIN=true).
"""
import base64
import datetime as dt
import gzip
import json

import requests
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID
from lxml import etree

NS = "http://www.sped.fazenda.gov.br/nfse"


def gerar_pfx(cnpj="36565605000177", dias=365, senha="senha-teste"):
    """Certificado A1 FICTÍCIO (autoassinado), só para testes e demonstração."""
    chave = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    nome = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"EMPRESA TESTE LTDA:{cnpj}")])
    agora = dt.datetime.now(dt.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(nome).issuer_name(nome)
            .public_key(chave.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(agora - dt.timedelta(days=1)).not_valid_after(agora + dt.timedelta(days=dias))
            .sign(chave, hashes.SHA256()))
    return pkcs12.serialize_key_and_certificates(
        b"teste", chave, cert, None, serialization.BestAvailableEncryption(senha.encode()))


class Resp:
    def __init__(self, status, corpo):
        self.status_code = status
        self._c = corpo
        self.text = json.dumps(corpo)

    def json(self):
        return self._c


class RespHtml(Resp):
    """Página HTML do servidor (ex.: IIS 403), sem JSON."""
    def __init__(self, status, html):
        self.status_code = status
        self.text = html

    def json(self):
        raise ValueError("não é JSON")


HTML_403 = ('<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Strict//EN" "x">\r\n<html><head>'
            '<title>403 - Forbidden: Access is denied.</title></head><body><h2>403 - Forbidden: '
            'Access is denied.</h2></body></html>')


class SefinFalsa:
    """Imita as rotas usadas. `roteiro` define respostas por envio (ex.: E999 antes de autorizar)."""

    def __init__(self):
        self.roteiro = []
        self.envios = []
        self.notas = {}           # id_dps -> chave
        self.xmls = []            # NFS-e na ordem de geração (para a distribuição do ADN)
        self.eventos = []
        self.contador = 0
        self.convenios = {}       # código IBGE -> 1 (ativo) ou 0
        self.aliquotas = {}       # (código IBGE, "01.03.02.000") -> lista de vigências
        self.parametros_fora = False
        self.consultas_parametros = []

    def _parametros(self, url):
        self.consultas_parametros.append(url)
        if self.parametros_fora:
            raise requests.Timeout("simulado")
        partes = url.split("/parametrizacao/")[1].split("/")
        if partes[-1] == "convenio":
            if partes[0] not in self.convenios:
                return Resp(404, {"mensagem": "Convênio não encontrado"})
            return Resp(200, {"parametrosConvenio": {"aderenteAmbienteNacional": self.convenios[partes[0]]}})
        vig = self.aliquotas.get((partes[0], partes[1]))
        return Resp(200, {"aliquotas": {partes[1]: vig}}) if vig else Resp(404, {"mensagem": "Não encontrada"})

    def _autorizar(self, xml_dps):
        dps = etree.fromstring(xml_dps)
        inf = dps.find(f"{{{NS}}}infDPS")
        ident = inf.get("Id")
        if ident in self.notas:
            raise AssertionError("DPS duplicada enviada!")
        self.contador += 1
        cnpj = ident[11:25]
        chave = ident[3:10] + "21" + cnpj + str(self.contador).zfill(22) + "ABC1" + "9"   # padrão TSChaveNFSe
        self.notas[ident] = chave
        nfse = etree.Element(f"{{{NS}}}NFSe", nsmap={None: NS}, versao="1.02")
        infn = etree.SubElement(nfse, f"{{{NS}}}infNFSe", Id="NFS" + chave)
        for tag, val in (("xLocEmi", "Brasília"), ("nNFSe", str(self.contador)), ("cStat", "100"),
                         ("dhProc", dt.datetime.now().isoformat())):
            etree.SubElement(infn, f"{{{NS}}}{tag}").text = val
        infn.append(dps)
        xml = etree.tostring(nfse, xml_declaration=True, encoding="UTF-8")
        self.xmls.append((chave, xml))
        return chave, xml

    def post(self, url, json=None, timeout=None):
        if url.endswith("/eventos"):
            self.eventos.append(url)
            return Resp(201, {"eventoXmlGZipB64": base64.b64encode(gzip.compress(b"<evento/>")).decode()})
        xml = gzip.decompress(base64.b64decode(json["dpsXmlGZipB64"]))
        self.envios.append(xml)
        if self.roteiro:
            passo = self.roteiro.pop(0)
            if passo == "403":
                return RespHtml(403, HTML_403)
            if passo == "E999":
                return Resp(400, {"erros": [{"Codigo": "E999", "Descricao": "Falha no banco de dados"}]})
            if passo == "E1235":
                return Resp(400, {"erros": [{"Codigo": "E1235", "Descricao": "Falha no esquema XML do DF-e.",
                                             "Complemento": "The element 'trib' has invalid child element 'gIBSCBS'."}]})
            if passo == "E0617":
                return Resp(400, {"erros": [{"Codigo": "E0617", "Descricao": "Aliquota nao permitida"}]})
            if passo == "E0625":
                return Resp(400, {"erros": [{"Codigo": "E0625", "Descricao": "Aliquota nao deve ser informada"}]})
            if passo == "TIMEOUT_DEPOIS_DE_AUTORIZAR":
                self._autorizar(xml)
                raise requests.Timeout("simulado")
        chave, nfse = self._autorizar(xml)
        return Resp(201, {"chaveAcesso": chave, "versaoAplicativo": "1.8.0",
                          "nfseXmlGZipB64": base64.b64encode(gzip.compress(nfse)).decode()})

    def get(self, url, timeout=None, params=None):
        if "/parametrizacao/" in url:
            return self._parametros(url)
        if "/DFe/" in url:   # ADN: lotes de até 50 documentos a partir do NSU pedido (exclusive)
            if not (params or {}).get("cnpjConsulta"):   # regra do ADN desde 03/11/2026
                return Resp(400, {"TipoConsulta": "InscricaoCertificado", "StatusProcessamento": "REJEICAO",
                                  "LoteDFe": [], "Alertas": [], "Erros": []})
            nsu = int(url.rsplit("/", 1)[1])
            lote = [{"NSU": i + 1, "ChaveAcesso": c, "TipoDocumento": "NFSE",
                     "ArquivoXml": base64.b64encode(gzip.compress(x)).decode()}
                    for i, (c, x) in enumerate(self.xmls) if i + 1 > nsu][:50]
            if not lote:
                return Resp(404, {"StatusProcessamento": "NENHUM_DOCUMENTO_LOCALIZADO"})
            return Resp(200, {"StatusProcessamento": "DOCUMENTOS_LOCALIZADOS", "LoteDFe": lote})
        if "/dps/" in url:
            ident = "DPS" + url.rsplit("/", 1)[1]
            if ident in self.notas:
                return Resp(200, {"chaveAcesso": self.notas[ident]})
            return Resp(404, {"erros": [{"Codigo": "E2", "Descricao": "nao encontrada"}]})
        chave = url.rsplit("/", 1)[1]
        return Resp(404, {}) if chave not in self.notas.values() else Resp(
            200, {"chaveAcesso": chave, "nfseXmlGZipB64": base64.b64encode(gzip.compress(
                b'<NFSe xmlns="%s"><infNFSe><nNFSe>9</nNFSe></infNFSe></NFSe>' % NS.encode())).decode()})


SIMULADORES = {"restrita": SefinFalsa(), "producao": SefinFalsa()}   # um portal simulado por ambiente
