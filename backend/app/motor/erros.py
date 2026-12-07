"""Tradução das rejeições da Sefin para linguagem simples (vai crescendo com o uso)."""

MENSAGENS = {
    "E999": "O portal nacional ficou instável por um momento. O app tenta de novo sozinho; "
            "se continuar, aguarde alguns minutos.",
    "E1235": "O formato da nota não foi aceito pelo portal (o leiaute pode ter mudado). "
             "Nossa equipe já foi avisada.",
    "E0120": "A inscrição municipal não deve ser informada para essa empresa. "
             "Desmarque a opção 'Informar inscrição municipal' no cadastro da empresa.",
    "E0625": "A alíquota do ISS não deve ser informada para empresas do Simples sem retenção.",
    "E0010": "A série da nota está fora da faixa permitida. Confira a série no cadastro da empresa.",
    "E0004": "O identificador da nota não confere com os dados. Nossa equipe já foi avisada.",
    "E0714": "A assinatura digital não foi aceita. Confira se o certificado está válido.",
    "E2400": "O identificador consultado está em formato inválido.",
    "E0345": "O código NBS não combina com o código de serviço escolhido.",
    "E0660": "A classificação tributária (cClassTrib) não combina com o NBS do serviço.",
}

RETENTAVEIS = {"E999"}


def traduzir(codigo: str, descricao: str = "") -> str:
    base = MENSAGENS.get((codigo or "").upper())
    if base:
        return base
    return f"O portal recusou a nota ({codigo}): {descricao}".strip()
