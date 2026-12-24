"""
Cliente da API da Sefin Nacional.

Emissão segura: a DPS é enviada; se a resposta não chegar (timeout, 5xx ou
E999 de instabilidade), o cliente primeiro pergunta GET /dps/{id} se a nota já
existe e só reenvia o MESMO XML (mesmo Id) se ela não existir. Assim não há
nota duplicada.
"""
from __future__ import annotations

import base64
import gzip
import json
import re
import time
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Optional

import requests

from .erros import RETENTAVEIS, traduzir

AMBIENTES = {
    # nome: (URL base, tpAmb)
    "restrita": ("https://sefin.producaorestrita.nfse.gov.br/SefinNacional", 2),
    # desde 08/12/2026 a produção só aceita o leiaute 1.02 no endereço v2; o antigo ficou para o 1.01
    "producao": ("https://sefin.nfse.gov.br/v2", 1),
}


@dataclass
class Erro:
    codigo: str
    descricao: str
    mensagem: str


@dataclass
class Resultado:
    situacao: str                       # autorizada | rejeitada | pendente | ok
    http: Optional[int] = None
    chave: Optional[str] = None
    xml_nfse: Optional[bytes] = None
    xml_evento: Optional[bytes] = None
    erros: list[Erro] = field(default_factory=list)
    resposta: Optional[dict] = None
    tentativas: int = 1
    versao_sefin: Optional[str] = None


def gz64(xml: bytes) -> str:
    return base64.b64encode(gzip.compress(xml)).decode()


def de_gz64(texto: str) -> bytes:
    return gzip.decompress(base64.b64decode(texto))


def _campo(corpo: dict, *nomes):
    """A Sefin alterna maiúsculas entre versões; busca o campo sem diferenciar."""
    baixo = {k.lower(): v for k, v in (corpo or {}).items()}
    for n in nomes:
        if n.lower() in baixo:
            return baixo[n.lower()]
    return None


def _erros(corpo: dict) -> list[Erro]:
    lista = _campo(corpo, "erros", "erro") or []
    if isinstance(lista, dict):
        lista = [lista]
    saida = []
    for e in lista:
        cod = str(_campo(e, "codigo", "code") or "")
        desc = str(_campo(e, "descricao", "mensagem", "message") or "")
        comp = _campo(e, "complemento")
        if comp:
            desc = f"{desc} ({comp})"
        saida.append(Erro(cod, desc, traduzir(cod, desc)))
    return saida


COMUNICACAO = {
    401: ("ACESSO_NEGADO", "O portal não aceitou o certificado digital na conexão (HTTP 401). Nada foi emitido."),
    403: ("ACESSO_NEGADO",
          "O portal bloqueou a conexão (HTTP 403, acesso negado) antes de ler a nota. Nada foi emitido. "
          "Causas comuns: certificado revogado ou de outro CNPJ, ou bloqueio temporário do portal depois de "
          "muitos envios seguidos. Use \"Testar conexão com o portal\" em Minha empresa e, se estiver tudo certo, "
          "aguarde alguns minutos e clique em \"Conferir no portal\"."),
    407: ("ACESSO_NEGADO", "A conexão com o portal foi bloqueada no caminho (HTTP 407). Nada foi emitido."),
    429: ("MUITAS_TENTATIVAS", "O portal pediu para esperar: muitos envios em pouco tempo (HTTP 429). "
                               "Nada foi emitido. Aguarde alguns minutos e clique em \"Conferir no portal\"."),
}


def falha_de_comunicacao(status: int, corpo) -> Optional[Erro]:
    """Respostas que não vêm da Sefin (página HTML do servidor, bloqueio, limite): a DPS não foi processada."""
    tem_erros_sefin = isinstance(corpo, dict) and bool(_erros(corpo))
    if status in COMUNICACAO and not tem_erros_sefin:
        cod, msg = COMUNICACAO[status]
        return Erro(cod, f"HTTP {status}: {_resumo_html(corpo)}", msg)
    if status >= 500 and not tem_erros_sefin:
        return Erro("PORTAL_FORA", f"HTTP {status}: {_resumo_html(corpo)}",
                    f"O portal está fora do ar ou instável (HTTP {status}). Nada foi emitido. "
                    "A nota será conferida antes de qualquer reenvio.")
    return None


def _resumo_html(corpo) -> str:
    """Tira a página HTML do servidor e deixa só o título (ex.: '403 - Forbidden: Access is denied.')."""
    texto = corpo.get("_texto", "") if isinstance(corpo, dict) else str(corpo)
    m = re.search(r"<title>([^<]*)", texto, re.I) or re.search(r"<h2>([^<]*)", texto, re.I)
    return (m.group(1) if m else re.sub(r"\s+", " ", re.sub(r"<[^>]*>?", " ", texto))).strip()[:200]


class ConsultaRecusada(RuntimeError):
    """O portal respondeu a uma consulta com algo que não é nem o resultado nem "não encontrado"."""

    def __init__(self, servico: str, r):
        corpo = Sefin._json(r)
        erros = _erros(corpo)
        self.http = r.status_code
        # texto técnico: vai para o registro do servidor, não para a tela
        super().__init__(f"{servico} respondeu HTTP {r.status_code}: "
                         f"{erros[0].mensagem if erros else (r.text or '').strip()[:300]}")


class Sefin:
    def __init__(self, ambiente: str, cert=None, sessao=None, esperas=(2, 5, 10), timeout=60):
        if ambiente not in AMBIENTES:
            raise ValueError(f"Ambiente desconhecido: {ambiente}")
        self.base, self.tp_amb = AMBIENTES[ambiente]
        self.esperas = esperas
        self.timeout = timeout
        if sessao is None:
            sessao = requests.Session()
            sessao.cert = (cert.arq_cert, cert.arq_chave)
            sessao.headers.update({"Accept": "application/json"})
        self.http = sessao

    # ------------------------------------------------------------ util
    @staticmethod
    def _json(r):
        try:
            return r.json()
        except ValueError:
            return {"_texto": r.text[:2000]}

    def _resultado_nfse(self, r, tentativas=1) -> Resultado:
        corpo = self._json(r)
        falha = falha_de_comunicacao(r.status_code, corpo)
        if falha:
            # o portal nem processou a DPS: não é recusa da nota
            return Resultado("pendente", http=r.status_code, resposta=corpo, tentativas=tentativas,
                             erros=[falha])
        res = Resultado("rejeitada", http=r.status_code, resposta=corpo, tentativas=tentativas,
                        versao_sefin=_campo(corpo, "versaoAplicativo"))
        xml = _campo(corpo, "nfseXmlGZipB64")
        if r.status_code in (200, 201) and xml:
            res.situacao = "autorizada"
            res.xml_nfse = de_gz64(xml)
            res.chave = _campo(corpo, "chaveAcesso")
        else:
            res.erros = _erros(corpo) or [Erro(str(r.status_code), str(corpo)[:300],
                                               traduzir(str(r.status_code), str(corpo)[:300]))]
        return res

    @staticmethod
    def _revogacao_indisponivel(res: Resultado) -> bool:
        """E0715 porque o portal não conseguiu consultar a revogação do certificado: falha do portal, não do certificado."""
        return any(e.codigo.upper() == "E0715" and "RevocationStatusUnknown" in (e.descricao or "") for e in res.erros)

    @staticmethod
    def _instavel(res: Resultado) -> bool:
        if Sefin._revogacao_indisponivel(res):
            return True
        # 5xx e E999 merecem nova tentativa; bloqueio de acesso (401/403/429) não: insistir piora
        return ((res.http or 0) >= 500 or any(e.codigo.upper() in RETENTAVEIS for e in res.erros)) \
            and not any(e.codigo in ("ACESSO_NEGADO", "MUITAS_TENTATIVAS") for e in res.erros)

    # ------------------------------------------------------------ rotas
    def consultar_dps(self, ident: str) -> Optional[str]:
        """Devolve a chave da NFS-e se a DPS já virou nota; None se não virou."""
        r = self.http.get(f"{self.base}/dps/{ident.removeprefix('DPS')}", timeout=30)
        if r.status_code == 200:
            # basta o 200 para saber que a DPS virou nota; a chave vem quando o portal a informa
            return _campo(self._json(r), "chaveAcesso", "chave", "chNFSe") or "existe"
        return None

    def dps_usada(self, ident: str) -> bool:
        """Como consultar_dps, mas só diz que a DPS está livre quando o portal responde 404.
        Qualquer outra resposta (recusa, bloqueio, portal fora do ar) é falha da consulta."""
        r = self.http.get(f"{self.base}/dps/{ident.removeprefix('DPS')}", timeout=30)
        if r.status_code in (200, 404):
            return r.status_code == 200
        raise ConsultaRecusada("Sefin", r)

    def consultar_nfse(self, chave: str) -> Resultado:
        r = self.http.get(f"{self.base}/nfse/{chave}", timeout=30)
        return self._resultado_nfse(r)

    def emitir(self, xml_assinado: bytes, ident: str) -> Resultado:
        corpo = {"dpsXmlGZipB64": gz64(xml_assinado)}
        tentativas = 0
        ultimo = None
        for i, espera in enumerate((0, *self.esperas)):
            if i:
                time.sleep(espera)
                # antes de reenviar, confere se a anterior já virou nota
                try:
                    chave = self.consultar_dps(ident)
                except requests.RequestException:
                    chave = None
                if chave:
                    res = self.consultar_nfse(chave)
                    res.tentativas = tentativas
                    return res
            tentativas += 1
            try:
                r = self.http.post(f"{self.base}/nfse", json=corpo, timeout=self.timeout)
            except requests.RequestException as e:
                ultimo = Resultado("pendente", tentativas=tentativas,
                                   erros=[Erro("TIMEOUT", str(e), "Sem resposta do portal. "
                                               "A nota será conferida antes de qualquer reenvio.")])
                continue
            res = self._resultado_nfse(r, tentativas)
            if not self._instavel(res):
                return res
            ultimo = res
        if ultimo and ultimo.situacao == "rejeitada" and self._instavel(ultimo):
            ultimo.situacao = "pendente"   # instabilidade: não é rejeição definitiva
        return ultimo

    def registrar_evento(self, chave: str, xml_assinado: bytes) -> Resultado:
        corpo = {"pedidoRegistroEventoXmlGZipB64": gz64(xml_assinado)}
        r = self.http.post(f"{self.base}/nfse/{chave}/eventos", json=corpo, timeout=self.timeout)
        dados = self._json(r)
        res = Resultado("rejeitada", http=r.status_code, resposta=dados, chave=chave)
        xml = _campo(dados, "eventoXmlGZipB64")
        if r.status_code in (200, 201):
            res.situacao = "ok"
            res.xml_evento = de_gz64(xml) if xml else None
        else:
            res.erros = _erros(dados)
        return res

    def testar_conexao(self, ident_ficticio: str) -> tuple[bool, str]:
        try:
            r = self.http.get(f"{self.base}/dps/{ident_ficticio}", timeout=30)
        except requests.exceptions.SSLError:
            return False, "O portal recusou o certificado na conexão."
        except requests.RequestException as e:
            return False, f"Não foi possível conectar ao portal: {e}"
        if r.status_code in (401, 403, 495, 496):
            return False, "Certificado recusado: confira se é um e-CNPJ ICP-Brasil válido."
        if r.status_code == 429 or r.status_code >= 500:
            return False, f"O portal nacional está instável agora (HTTP {r.status_code}). Tente de novo em alguns minutos."
        return True, "Conexão com o portal nacional funcionando."


# ------------------------------------------------------------------ ADN (distribuição)
AMBIENTES_ADN = {
    "restrita": "https://adn.producaorestrita.nfse.gov.br/contribuintes",
    "producao": "https://adn.nfse.gov.br/contribuintes",
}


def _decodificar_xml(valor) -> bytes | None:
    """O ADN manda o XML em GZip+Base64; aceita também Base64 puro ou XML em texto."""
    if not valor:
        return None
    if isinstance(valor, str) and valor.lstrip().startswith("<"):
        return valor.encode("utf-8")
    try:
        bruto = base64.b64decode(valor)
    except Exception:
        return None
    try:
        return gzip.decompress(bruto)
    except OSError:
        return bruto if bruto.lstrip().startswith(b"<") else None


class Adn:
    """
    Distribuição de documentos por NSU (GET /DFe/{NSU}): devolve as NFS-e em que o
    CNPJ é emitente, tomador ou intermediário. Usada para descobrir a numeração já usada.
    O ADN limita a frequência de chamadas (HTTP 429), então há uma pausa entre lotes.
    """

    def __init__(self, ambiente: str, cert=None, sessao=None, pausa: float = 1.0):
        self.base = AMBIENTES_ADN[ambiente]
        self.pausa = pausa
        if sessao is None:
            sessao = requests.Session()
            sessao.cert = (cert.arq_cert, cert.arq_chave)
            sessao.headers.update({"Accept": "application/json"})
        self.http = sessao

    # O ADN rejeita algumas combinações (HTTP 400); a primeira que funcionar fica guardada.
    VARIACOES = ({"lote": "true"}, {})

    def _get(self, nsu, params):
        for tentativa in range(3):
            r = self.http.get(f"{self.base}/DFe/{int(nsu)}", params=params, timeout=60)
            if r.status_code == 429 or r.status_code >= 500:
                time.sleep(self.pausa * (tentativa + 2))
                continue
            return r
        return r

    def lote(self, nsu: int, cnpj: str) -> tuple[list[dict], bool]:
        """Devolve (documentos, terminou). Cada documento: {nsu, chave, tipo, xml}."""
        # Desde 03/11/2026 o ADN recusa (HTTP 400, REJEICAO, sem código de erro) a consulta
        # sem cnpjConsulta, mesmo quando o certificado é da própria empresa.
        extra = {"cnpjConsulta": cnpj}
        tentativas = [getattr(self, "_variacao", None)] if getattr(self, "_variacao", None) is not None \
            else list(self.VARIACOES)
        r = None
        for i, var in enumerate(tentativas):
            # o NSU começa em 1 em algumas versões: com 400 no NSU 0, tenta o 1
            for n in ((nsu, 1) if nsu == 0 else (nsu,)):
                r = self._get(n, {**var, **extra})
                if r.status_code != 400:
                    self._variacao = var
                    break
            if r.status_code != 400:
                break
        if r.status_code == 404:
            return [], True
        corpo = Sefin._json(r)
        if r.status_code != 200:
            raise ConsultaRecusada("ADN", r)
        itens = _campo(corpo, "LoteDFe") or []
        docs = []
        for it in itens:
            xml = _decodificar_xml(_campo(it, "ArquivoXml"))
            docs.append({"nsu": int(_campo(it, "NSU") or 0), "chave": _campo(it, "ChaveAcesso"),
                         "tipo": str(_campo(it, "TipoDocumento") or ""), "xml": xml})
        return docs, not docs


# ------------------------------------------------------------------ parâmetros municipais
AMBIENTES_PARAMETROS = {
    "restrita": "https://adn.producaorestrita.nfse.gov.br/parametrizacao",
    "producao": "https://adn.nfse.gov.br/parametrizacao",
}


class Parametros:
    """API de Parâmetros Municipais: convênio e alíquota do ISS de cada cidade (só consulta)."""

    def __init__(self, ambiente: str, cert=None, sessao=None, timeout: float = 8):
        self.base = AMBIENTES_PARAMETROS[ambiente]
        self.timeout = timeout
        if sessao is None:
            sessao = requests.Session()
            sessao.cert = (cert.arq_cert, cert.arq_chave)
            sessao.headers.update({"Accept": "application/json"})
        self.http = sessao

    def _get(self, caminho: str) -> Optional[dict]:
        """Corpo da resposta, ou None quando o portal diz que não há cadastro (404 em JSON)."""
        r = self.http.get(f"{self.base}/{caminho}", timeout=self.timeout)
        corpo = Sefin._json(r)
        if r.status_code not in (200, 404) or not isinstance(corpo, dict) or "_texto" in corpo:
            raise RuntimeError(f"Parâmetros municipais: HTTP {r.status_code}")
        return corpo if r.status_code == 200 else None

    def convenio_ativo(self, cod_municipio: str) -> Optional[bool]:
        corpo = self._get(f"{cod_municipio}/convenio")
        if corpo is None:
            return False        # cidade sem convênio cadastrado
        dados = _campo(corpo, "parametrosConvenio")
        valor = _campo(dados, "aderenteAmbienteNacional")
        # TipoSimNao: 1 sim, 0 não, -1 não informado
        return {"1": True, "true": True, "0": False, "false": False}.get(str(valor).lower())

    def aliquota(self, cod_municipio: str, cod_trib_nac: str, dia: str) -> Optional[tuple]:
        """(alíquota ou None, incide?) em vigor no dia; None se a cidade não cadastrou o serviço."""
        c = cod_trib_nac
        codigo = f"{c[:2]}.{c[2:4]}.{c[4:6]}.000"       # a API só aceita com pontos e o complemento municipal
        mapa = _campo(self._get(f"{cod_municipio}/{codigo}/{dia}/aliquota"), "aliquotas") or {}
        vigentes = []
        for lista in mapa.values():
            for a in lista or []:
                inicio, fim = str(_campo(a, "DtIni") or "")[:10], str(_campo(a, "DtFim") or "")[:10]
                if inicio <= dia and (not fim or dia <= fim):
                    vigentes.append((inicio, a))
        if not vigentes:
            return None
        a = max(vigentes, key=lambda v: v[0])[1]
        incide = not str(_campo(a, "Incidencia") or "").strip().upper().startswith("N")
        valor = _campo(a, "Aliq")
        return (Decimal(str(valor)) if incide and valor is not None else None), incide
