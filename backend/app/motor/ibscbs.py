"""
Desde quando o destaque de IBS/CBS na NFS-e é obrigatório.

Fonte: Ato Conjunto RFB/CGIBS 4/2026 (art. 1º, III e § 1º), com as alterações dos Atos 7/2026 e
27/2026 (este de 22/12/2026), e Comunicado Conjunto RFB/CGIBS de 23/12/2026. O calendário já mudou
três vezes e a decisão do STF de 21/12/2026 ainda depende do Plenário: se mudar de novo, ajustar só
as datas abaixo.

O que o Drux não tem como saber e por isso só avisa, sem barrar a nota:
- ME/EPP que optou pelo regime regular do IBS/CBS (segue as datas de quem está fora do Simples);
- serviço prestado ou intermediado por plataforma digital (01/03/2027);
- MEI: os atos não trazem data própria; aqui segue a do Simples.
"""
import datetime as dt
import json
from pathlib import Path

SIMPLES = dt.date(2027, 3, 1)
GERAL = dt.date(2026, 10, 1)                 # alínea "d": serviços sujeitos ao ISS em geral
DEMAIS_FORNECIMENTOS = dt.date(2027, 1, 1)   # alínea "h": 99.01 (sem ISS nem ICMS)
ESPECIFICOS = dt.date(2027, 3, 1)            # alíneas "b", "c", "e", "f" e "g"
SUBITENS_ESPECIFICOS = ("0103", "0105", "0109", "1601", "9902", "9903", "9904", "9905")


def obrigatorio_desde(op_simples: int, cod_trib_nac: str) -> dt.date:
    """op_simples: 1 = não optante, 2 = MEI, 3 = ME/EPP."""
    if op_simples != 1:
        return SIMPLES
    subitem = (cod_trib_nac or "")[:4]
    if subitem in SUBITENS_ESPECIFICOS:
        return ESPECIFICOS
    return DEMAIS_FORNECIMENTOS if subitem == "9901" else GERAL


# Códigos indicadores de operação aceitos em NFS-e (coluna indNFSe = S), do Anexo VII oficial v1.03.00.
# Tabela nova: trocar o cindop.json.
CINDOP: list[dict] = json.loads(Path(__file__).with_name("cindop.json").read_text(encoding="utf-8"))
CODIGOS_CINDOP = {c["codigo"] for c in CINDOP}

# E0932: estes códigos pedem os dados do imóvel na nota (grupo que o Drux ainda não tem),
# menos nos serviços de construção abaixo, que usam os dados de obra.
CINDOP_IMOVEL = {"020101", "020201", "020202", "020301", "020401"}
SEM_GRUPO_IMOVEL = set("070201 070202 070401 070501 070502 070601 070602 070701 070801 071701 071901".split())


def problemas_cindop(c_ind_op: str, cod_trib_nac: str) -> list[str]:
    if not c_ind_op:
        return []
    if c_ind_op not in CODIGOS_CINDOP:
        return [f"Regra do portal (E0901): o indicador de operação (cIndOp) {c_ind_op} não existe na tabela oficial "
                "para notas de serviço. Escolha um código da lista no cadastro do serviço."]
    if c_ind_op in CINDOP_IMOVEL and cod_trib_nac not in SEM_GRUPO_IMOVEL:
        return [f"Regra do portal (E0932): o indicador de operação (cIndOp) {c_ind_op} exige os dados do imóvel na "
                "nota, que o Drux ainda não envia. Confirme o código com seu contador ou emita pelo portal nacional."]
    return []
