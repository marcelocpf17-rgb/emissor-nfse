"""
API do Banco Inter Empresas (extrato v2 e cobrança v3), com certificado próprio da integração (mTLS).

Referência: https://developers.inter.co. Só existem aqui as chamadas de leitura do extrato e de cobrança, e o
token é pedido apenas com essas permissões: mesmo com uma chave que pudesse mais, o Drux não consegue pagar.
"""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import io
import os
import shutil
import tempfile
import threading
import time
import zipfile
from pathlib import Path

import requests
from cryptography import x509
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat, load_pem_private_key

URL = "https://cdpj.partners.bancointer.com.br"
PERMISSOES = "extrato.read boleto-cobranca.read boleto-cobranca.write"
COBRANCAS = "/cobranca/v3/cobrancas"
LIMITE_ARQUIVO = 50_000

_tokens: dict[str, tuple[str, float]] = {}      # o token vale 60 min e o banco limita quantos podem ser pedidos
_trava_token = threading.Lock()


class ErroInter(Exception):
    """incerto: o banco pode ter feito o que foi pedido, apesar da falha (queda no meio da resposta)."""
    def __init__(self, mensagem: str, incerto: bool = False):
        super().__init__(mensagem)
        self.incerto = incerto


# ------------------------------------------------------------------ arquivos da integração
def ler_arquivos(arquivos: list[bytes]) -> tuple[bytes, bytes, dt.datetime]:
    """Acha o certificado e a chave nos arquivos enviados (.crt e .key, ou o .zip do banco) e confere o par."""
    soltos: list[bytes] = []
    for dados in arquivos:
        if len(dados) > LIMITE_ARQUIVO:
            raise ErroInter("O arquivo é grande demais para uma chave do Inter.")
        if not dados.startswith(b"PK\x03\x04"):
            soltos.append(dados)
            continue
        try:
            with zipfile.ZipFile(io.BytesIO(dados)) as z:
                soltos += [z.read(i) for i in z.infolist()[:20] if not i.is_dir() and i.file_size <= LIMITE_ARQUIVO]
        except (zipfile.BadZipFile, RuntimeError, NotImplementedError) as e:
            raise ErroInter("Não foi possível abrir o arquivo .zip. Extraia e envie os dois arquivos.") from e
    cert = next((d for d in soltos if b"BEGIN CERTIFICATE" in d), None)
    chave = next((d for d in soltos if b"PRIVATE KEY" in d), None)
    if not cert or not chave:
        raise ErroInter("Envie os dois arquivos baixados do Inter: o certificado (.crt) e a chave (.key).")
    try:
        x = x509.load_pem_x509_certificate(cert)
        publica = load_pem_private_key(chave, None).public_key()
    except (ValueError, TypeError) as e:
        raise ErroInter("Os arquivos não são um certificado e uma chave válidos do Inter.") from e
    formato = (Encoding.DER, PublicFormat.SubjectPublicKeyInfo)
    if x.public_key().public_bytes(*formato) != publica.public_bytes(*formato):
        raise ErroInter("O certificado e a chave não são da mesma integração.")
    if x.not_valid_after_utc < dt.datetime.now(dt.timezone.utc):
        raise ErroInter("Este certificado do Inter já venceu. Gere outro no Internet Banking.")
    return cert, chave, x.not_valid_after_utc


def _explicar(r) -> str:
    try:
        d = r.json()
        itens = [f"{v.get('propriedade') or ''}: {v.get('razao') or ''}".strip(": ") for v in d.get("violacoes") or []]
        texto = "; ".join(i for i in itens if i) or d.get("detail") or d.get("title") or ""
    except (ValueError, AttributeError):
        texto = ""
    return str(texto)[:300]


class Inter:
    """Usar com `with`: o certificado só existe em disco, numa pasta temporária, durante o uso."""

    def __init__(self, client_id: str, segredo: str, cert: bytes, chave: bytes, conta: str | None = None, sessao=None):
        self.client_id, self.segredo, self.cert, self.chave, self.conta = client_id, segredo, cert, chave, conta
        self.sessao = sessao
        self._dir = None
        self._id_token = hashlib.sha256(f"{client_id}\n{segredo}".encode()).hexdigest()

    def __enter__(self):
        if self.sessao is None:
            self._dir = tempfile.mkdtemp(prefix="inter-")      # nasce com permissão só para o dono (0700)
            arq_cert, arq_chave = os.path.join(self._dir, "c.pem"), os.path.join(self._dir, "k.pem")
            Path(arq_cert).write_bytes(self.cert)
            Path(arq_chave).write_bytes(self.chave)
            self.sessao = requests.Session()
            self.sessao.cert = (arq_cert, arq_chave)
        return self

    def __exit__(self, *exc):
        if self._dir:
            self.sessao.close()
            self.sessao = None
            shutil.rmtree(self._dir, ignore_errors=True)
            self._dir = None

    # ---------------------------------------------------------- chamadas
    def _enviar(self, metodo: str, caminho: str, **k):
        try:
            return self.sessao.request(metodo, URL + caminho, timeout=(10, 40), **k)
        except (requests.exceptions.ConnectTimeout, requests.exceptions.SSLError) as e:
            raise ErroInter("Não foi possível conectar ao Inter. Tente de novo em alguns minutos.") from e
        except requests.RequestException as e:
            raise ErroInter("O Inter não respondeu. Tente de novo em alguns minutos.", incerto=True) from e

    def _token(self) -> str:
        with _trava_token:
            token, ate = _tokens.get(self._id_token, ("", 0.0))
            if time.time() < ate:
                return token
            try:
                r = self._enviar("POST", "/oauth/v2/token", data={
                    "client_id": self.client_id, "client_secret": self.segredo,
                    "grant_type": "client_credentials", "scope": PERMISSOES})
            except ErroInter as e:
                raise ErroInter(str(e)) from e          # pedir o token não cria nada: nunca é incerto
            if r.status_code in (400, 401, 403):
                raise ErroInter("O Inter recusou as chaves. Confira o Client ID e o Client Secret, se a integração já "
                                "está ativa e se ela tem as permissões de extrato e de cobrança.")
            if r.status_code != 200:
                raise ErroInter("O Inter está indisponível agora. Tente de novo em alguns minutos.")
            d = r.json()
            _tokens[self._id_token] = (d["access_token"], time.time() + int(d.get("expires_in") or 3600) - 120)
            return d["access_token"]

    def _pedir(self, metodo: str, caminho: str, **k):
        for tentativa in (1, 2):
            cab = {"Authorization": f"Bearer {self._token()}"}
            if self.conta:
                cab["x-conta-corrente"] = self.conta
            r = self._enviar(metodo, caminho, headers=cab, **k)
            if r.status_code != 401 or tentativa == 2:
                break
            _tokens.pop(self._id_token, None)
        s = r.status_code
        if s < 300:
            try:
                return r.json() if r.text else {}
            except ValueError as e:
                raise ErroInter("O Inter mandou uma resposta que o Drux não entendeu.", incerto=True) from e
        if s == 429:
            raise ErroInter("O Inter pediu para esperar um pouco. Tente de novo em um minuto.")
        if s >= 500:
            raise ErroInter("O Inter está indisponível agora. Tente de novo em alguns minutos.", incerto=True)
        if s in (401, 403):
            raise ErroInter("O Inter negou o acesso. Confira as permissões da integração e a conta corrente.")
        raise ErroInter(f"O Inter recusou o pedido: {_explicar(r) or f'código {s}'}")

    # ---------------------------------------------------------- extrato
    def saldo(self) -> dict:
        return self._pedir("GET", "/banking/v2/saldo")

    def extrato(self, inicio: dt.date, fim: dt.date) -> list[dict]:
        """Lançamentos do período (o banco aceita até 90 dias por consulta)."""
        saida, pagina = [], 0
        while True:
            d = self._pedir("GET", "/banking/v2/extrato/completo", params={
                "dataInicio": inicio.isoformat(), "dataFim": fim.isoformat(), "pagina": pagina, "tamanhoPagina": 1000})
            saida += d.get("transacoes") or []
            pagina += 1
            if d.get("ultimaPagina", True) or pagina >= int(d.get("totalPaginas") or 1):
                return saida

    # ---------------------------------------------------------- cobrança
    def emitir(self, corpo: dict) -> str:
        codigo = self._pedir("POST", COBRANCAS, json=corpo).get("codigoSolicitacao")
        if not codigo:
            raise ErroInter("O Inter não devolveu o código do boleto.", incerto=True)
        return codigo

    def cobranca(self, codigo: str) -> dict:
        return self._pedir("GET", f"{COBRANCAS}/{codigo}")

    def procurar(self, seu_numero: str, vencimento: dt.date) -> dict | None:
        """A cobrança com este "seu número", para saber se um pedido que ficou sem resposta chegou a ser feito."""
        d = self._pedir("GET", COBRANCAS, params={
            "dataInicial": vencimento.isoformat(), "dataFinal": vencimento.isoformat(), "seuNumero": seu_numero})
        return next((c for c in d.get("cobrancas") or []
                     if (c.get("cobranca") or {}).get("seuNumero") == seu_numero), None)

    def pdf(self, codigo: str) -> bytes:
        return base64.b64decode(self._pedir("GET", f"{COBRANCAS}/{codigo}/pdf").get("pdf") or "")

    def cancelar(self, codigo: str, motivo: str):
        self._pedir("POST", f"{COBRANCAS}/{codigo}/cancelar", json={"motivoCancelamento": motivo[:50]})

    def ligar_aviso(self, url: str):
        self._pedir("PUT", f"{COBRANCAS}/webhook", json={"webhookUrl": url})
