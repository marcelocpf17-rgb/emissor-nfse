"""Assinatura XMLDSig enveloped (RSA-SHA256, C14N, Signature sem prefixo), aceita pela Sefin."""
from lxml import etree
from signxml import XMLSigner, methods

DSIG = "http://www.w3.org/2000/09/xmldsig#"
C14N = "http://www.w3.org/TR/2001/REC-xml-c14n-20010315"


def assinar(raiz, ident: str, cert) -> bytes:
    signer = XMLSigner(method=methods.enveloped, signature_algorithm="rsa-sha256",
                       digest_algorithm="sha256", c14n_algorithm=C14N)
    signer.namespaces = {None: DSIG}
    assinado = signer.sign(raiz, key=cert.chave_pem, cert=cert.cert_pem, reference_uri="#" + ident)
    # Base64 sem quebras de linha (alguns validadores se confundem)
    for tag in ("SignatureValue", "X509Certificate"):
        for el in assinado.iter(f"{{{DSIG}}}{tag}"):
            el.text = "".join(el.text.split())
    return etree.tostring(assinado, xml_declaration=True, encoding="UTF-8")
