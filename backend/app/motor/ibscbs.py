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
