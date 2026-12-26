"""Banco Inter simulado, com o mesmo formato de respostas da API. Usado nos testes e no modo de demonstração."""
import base64
import datetime as dt
import io
import uuid
from zoneinfo import ZoneInfo

from .simulador import Resp


def _hoje() -> dt.date:
    """O banco usa a data de Brasília, e o servidor pode estar em outro fuso."""
    return dt.datetime.now(ZoneInfo("America/Sao_Paulo")).date()


class InterFalso:
    def __init__(self):
        self.cobrancas: dict[str, dict] = {}
        self.transacoes: list[dict] = []
        self.pedidos: list[tuple[str, str]] = []
        self.escopos: list[str] = []
        self.aviso = None
        self.falhar: list = []        # respostas (ou exceções) para as próximas cobranças emitidas
        self.saldo = 10_000.0

    # ---------------------------------------------------------- o que aconteceria no banco
    def pagar(self, codigo: str, valor: str | None = None, dia: dt.date | None = None, situacao="RECEBIDO"):
        c, dia = self.cobrancas[codigo], dia or _hoje()
        valor = valor or f"{c['cobranca']['valorNominal']:.2f}"
        c["cobranca"] |= {"situacao": situacao, "dataSituacao": dia.isoformat(), "valorTotalRecebido": valor}
        if situacao == "RECEBIDO":
            self.movimentar("C", valor, "Boleto de cobrança recebido", dia, {
                "nossoNumero": c["boleto"]["nossoNumero"], "seuNumero": c["cobranca"]["seuNumero"], "nome": c["nome"]})

    def movimentar(self, operacao: str, valor: str, titulo: str, dia: dt.date | None = None, detalhes=None):
        dia = (dia or _hoje()).isoformat()
        self.transacoes.append({"idTransacao": uuid.uuid4().hex, "dataInclusao": dia, "dataTransacao": dia,
                                "tipoTransacao": "OUTROS", "tipoOperacao": operacao, "valor": valor, "titulo": titulo,
                                "descricao": "", "detalhes": detalhes or {}})

    # ---------------------------------------------------------- a API
    def request(self, metodo, url, json=None, params=None, data=None, headers=None, timeout=None):
        caminho = url.split(".com.br", 1)[1]
        self.pedidos.append((metodo, caminho))
        if caminho == "/oauth/v2/token":
            self.escopos.append(data["scope"])
            if data["client_secret"] == "errado":
                return Resp(400, {"title": "invalid_client"})
            return Resp(200, {"access_token": uuid.uuid4().hex, "expires_in": 3600, "scope": data["scope"]})
        if not (headers or {}).get("Authorization"):
            return Resp(401, {})
        if caminho == "/banking/v2/saldo":
            return Resp(200, {"disponivel": self.saldo})
        if caminho == "/banking/v2/extrato/completo":
            itens = [t for t in self.transacoes if params["dataInicio"] <= t["dataTransacao"] <= params["dataFim"]]
            return Resp(200, {"totalPaginas": 1, "ultimaPagina": True, "transacoes": itens})
        partes = caminho.removeprefix("/cobranca/v3/cobrancas").strip("/").split("/")
        if partes == ["webhook"]:
            self.aviso = json["webhookUrl"]
            return Resp(204, {})
        if partes == [""] and metodo == "POST":
            return self._emitir(json)
        if partes == [""]:
            return Resp(200, {"cobrancas": [c for c in self.cobrancas.values()
                                            if c["cobranca"]["seuNumero"] == params["seuNumero"]]})
        c = self.cobrancas.get(partes[0])
        if not c:
            return Resp(404, {"title": "Não encontrado", "status": 404})
        if partes[1:] == ["pdf"]:
            return Resp(200, {"pdf": base64.b64encode(self._pdf(c)).decode()})
        if partes[1:] == ["cancelar"]:
            c["cobranca"]["situacao"] = "CANCELADO"
            return Resp(202, {})
        return Resp(200, c)

    def _emitir(self, d):
        falha = self.falhar.pop(0) if self.falhar else None
        if isinstance(falha, Resp):
            return falha
        codigo, n = str(uuid.uuid4()), f"{len(self.cobrancas) + 1:011d}"
        self.cobrancas[codigo] = {
            "nome": d["pagador"]["nome"], "corpo": d,
            "cobranca": {"codigoSolicitacao": codigo, "seuNumero": d["seuNumero"], "situacao": "A_RECEBER",
                         "valorNominal": d["valorNominal"], "dataVencimento": d["dataVencimento"]},
            "boleto": {"nossoNumero": n, "codigoBarras": "0" * 44, "linhaDigitavel": f"07790001{n}" + "0" * 28},
            "pix": {"txid": uuid.uuid4().hex, "pixCopiaECola": f"00020126SIMULADO{n}"}}
        if isinstance(falha, Exception):      # o banco fez, mas a resposta se perdeu
            raise falha
        return Resp(200, {"codigoSolicitacao": codigo})

    @staticmethod
    def _pdf(c) -> bytes:
        from reportlab.pdfgen import canvas
        saida = io.BytesIO()
        folha = canvas.Canvas(saida)
        folha.drawString(60, 780, "BOLETO DE DEMONSTRAÇÃO, SEM VALOR")
        folha.drawString(60, 760, f"{c['nome']} - R$ {c['cobranca']['valorNominal']:.2f}")
        folha.save()
        return saida.getvalue()
