"""
Importação de cadastros a partir do XML de uma NFS-e já emitida (padrão nacional),
para quem migra de outro emissor. Só lê: nada é salvo sem o usuário confirmar.
"""
from decimal import Decimal, InvalidOperation

from lxml import etree


class ErroImportacao(Exception):
    pass


def _parser():
    # sem entidades externas nem rede (proteção contra XML malicioso)
    return etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False, remove_comments=True)


def _txt(base, caminho):
    """Busca pelo nome local, sem depender do namespace ou da versão do leiaute."""
    if base is None:
        return None
    partes = "/".join(f"*[local-name()='{p}']" for p in caminho.split("/"))
    r = base.xpath(f".//{partes}")
    return r[0].text.strip() if r and r[0].text else None


def _dec(v):
    try:
        return str(Decimal(v).quantize(Decimal("0.01"))) if v else None
    except InvalidOperation:
        return None


def _int(v, padrao):
    try:
        return int(v)
    except (TypeError, ValueError):
        return padrao


def ler_xml_nfse(dados: bytes) -> dict:
    try:
        raiz = etree.fromstring(dados, _parser())
    except etree.XMLSyntaxError as e:
        raise ErroImportacao("O arquivo não é um XML válido.") from e
    inf = raiz.xpath(".//*[local-name()='infDPS']")
    if not inf:
        raise ErroImportacao("Este XML não parece ser de uma NFS-e do padrão nacional (não encontrei a DPS).")
    d = inf[0]
    serv, toma, val = (d.xpath(f"./*[local-name()='{t}']") for t in ("serv", "toma", "valores"))
    serv, toma, val = (x[0] if x else None for x in (serv, toma, val))
    if serv is None:
        raise ErroImportacao("Não encontrei os dados do serviço neste XML.")
    descricao = _txt(serv, "cServ/xDescServ") or ""
    servico = {
        "nome": (descricao[:60] or "Serviço importado").strip(),
        "descricao": descricao,
        "cod_trib_nac": _txt(serv, "cServ/cTribNac") or "",
        "cod_nbs": _txt(serv, "cServ/cNBS"),
        "valor_padrao": _dec(_txt(val, "vServPrest/vServ")),
        "trib_issqn": _int(_txt(val, "trib/tribMun/tribISSQN"), 1),
        "tp_ret_issqn": _int(_txt(val, "trib/tribMun/tpRetISSQN"), 1),
        "aliquota_iss": _dec(_txt(val, "trib/tribMun/pAliq")),
        "piscofins_cst": _txt(val, "trib/tribFed/piscofins/CST"),
        "tp_ret_piscofins": _int(_txt(val, "trib/tribFed/piscofins/tpRetPisCofins"), 0),
        "ibscbs_c_ind_op": _txt(d, "IBSCBS/cIndOp"),
        "ibscbs_cst": _txt(d, "IBSCBS/valores/trib/CST") or _txt(d, "IBSCBS/valores/trib/gIBSCBS/CST"),
        "ibscbs_c_class_trib": (_txt(d, "IBSCBS/valores/trib/cClassTrib")
                                or _txt(d, "IBSCBS/valores/trib/gIBSCBS/cClassTrib")),
    }
    cliente = None
    if toma is not None:
        cliente = {
            "nome": _txt(toma, "xNome") or "",
            "documento": _txt(toma, "CNPJ") or _txt(toma, "CPF"),
            "nif": _txt(toma, "NIF"),
            "cod_pais": _txt(toma, "end/endExt/cPais") or "BR",
            "cod_municipio": _txt(toma, "end/endNac/cMun"),
            "cep": _txt(toma, "end/endNac/CEP") or _txt(toma, "end/endExt/cEndPost"),
            "cidade": _txt(toma, "end/endExt/xCidade"),
            "logradouro": _txt(toma, "end/xLgr"),
            "numero": _txt(toma, "end/nro"),
            "complemento": _txt(toma, "end/xCpl"),
            "bairro": _txt(toma, "end/xBairro"),
            "email": _txt(toma, "email"),
            "fone": _txt(toma, "fone"),
        }
    prest = d.xpath("./*[local-name()='prest']")
    return {"servico": servico, "cliente": cliente,
            "prestador_cnpj": _txt(prest[0], "CNPJ") if prest else None,
            "numero_nota": _txt(raiz, "nNFSe")}
