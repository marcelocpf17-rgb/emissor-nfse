"""
Certificado A1 (.pfx). O arquivo e a senha chegam do cofre só no momento do
uso; os PEMs para o mTLS ficam numa pasta temporária apagada ao sair.
"""
from __future__ import annotations

import datetime as dt
import os
import re
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from cryptography.hazmat.primitives.serialization import (
    Encoding, NoEncryption, PrivateFormat, pkcs12)
from cryptography.x509.oid import NameOID


class CertificadoInvalido(Exception):
    pass


@dataclass
class InfoCertificado:
    titular: str
    cnpj: str | None
    validade: dt.datetime
    emissor: str


class Certificado:
    def __init__(self, pfx: bytes, senha: str):
        try:
            chave, cert, cadeia = pkcs12.load_key_and_certificates(pfx, senha.encode())
        except ValueError as e:
            raise CertificadoInvalido("Senha incorreta ou arquivo não é um certificado A1 (.pfx).") from e
        if chave is None or cert is None:
            raise CertificadoInvalido("O arquivo não contém a chave privada do certificado.")
        self.cert = cert
        self.chave_pem = chave.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption())
        self.cert_pem = cert.public_bytes(Encoding.PEM)
        self.cadeia_pem = b"".join(c.public_bytes(Encoding.PEM) for c in (cadeia or []))
        self._dir = None

    # ---------------------------------------------------------- informações
    def info(self) -> InfoCertificado:
        nome = self.cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)
        titular = nome[0].value if nome else ""
        # e-CNPJ ICP-Brasil: "RAZAO SOCIAL:12345678000199" no CN
        m = re.search(r":([0-9A-Z]{14})\b", titular)
        emissor = self.cert.issuer.get_attributes_for_oid(NameOID.COMMON_NAME)
        return InfoCertificado(titular, m.group(1) if m else None,
                               self.cert.not_valid_after_utc, emissor[0].value if emissor else "")

    # ---------------------------------------------------------- mTLS
    def __enter__(self):
        self._dir = tempfile.mkdtemp(prefix="nfse-")
        os.chmod(self._dir, 0o700)
        self.arq_cert = os.path.join(self._dir, "cert.pem")
        self.arq_chave = os.path.join(self._dir, "chave.pem")
        Path(self.arq_cert).write_bytes(self.cert_pem + self.cadeia_pem)
        Path(self.arq_chave).write_bytes(self.chave_pem)
        os.chmod(self.arq_chave, 0o600)
        return self

    def __exit__(self, *exc):
        if self._dir:
            shutil.rmtree(self._dir, ignore_errors=True)
            self._dir = None
