import re

"""Tradução das rejeições da Sefin para linguagem simples (vai crescendo com o uso)."""

MENSAGENS = {
    "E999": "O portal nacional ficou instável por um momento. O app tenta de novo sozinho; "
            "se continuar, aguarde alguns minutos.",
    "E0655": "Regra do portal (E0655): quando o cliente (ou o intermediário) é pessoa física (CPF), o ISS "
             "não pode ser retido, a não ser que a prefeitura tenha uma regra própria para isso. "
             "Emita com o ISS \"Não retido\".",
    "E0322": "Regra do portal (E0322): com IBS/CBS na nota, o código NBS do serviço é obrigatório. "
             "Preencha o NBS no cadastro do serviço.",
    "E0160": "O portal recusou porque a situação no Simples Nacional informada em Minha empresa não bate com o "
             "cadastro da Receita para o mês da nota. Confira se a empresa é MEI, ME/EPP ou não optante.",
    "E0536": "Regra do portal (E0536): empresa ME/EPP do Simples não pode usar benefício municipal neste serviço, "
             "conforme o cadastro da prefeitura.",
    "E0539": "Regra do portal (E0539): a prefeitura cadastrou este serviço como tributável, então ele não pode ser "
             "marcado como \"não incidência\" do ISS. Confira o cadastro do serviço com seu contador.",
    "E0372": "Regra do portal (E0372): os dados de obra só valem para serviços de construção civil.",
    "E0392": "Regra do portal (E0392): os dados de evento só valem para serviços do item 12 ou do subitem 17.10.",
    "E1235": "O portal recusou o formato da nota (falha no esquema XML).",
    "E0120": "A inscrição municipal não deve ser informada para essa empresa. "
             "Desmarque a opção 'Informar inscrição municipal' no cadastro da empresa.",
    "E0625": "A alíquota do ISS não deve ser informada para empresas do Simples sem retenção.",
    "E0617": "Regra do portal (E0617): a cidade que recebe o ISS já tem a alíquota cadastrada no portal, então ela não "
             "deve ir na nota. Clique em \"Corrigir e reenviar\": o Drux não vai mais enviá-la.",
    "E0635": "Regra do portal (E0635): a cidade que recebe o ISS já tem a alíquota cadastrada no portal, então ela não "
             "deve ir na nota. Clique em \"Corrigir e reenviar\": o Drux não vai mais enviá-la.",
    "E0619": "Regra do portal (E0619): a cidade que recebe o ISS não está ativa no portal, então a alíquota é "
             "obrigatória. Informe a alíquota no cadastro do serviço.",
    "E0640": "Regra do portal (E0640): a cidade que recebe o ISS não está ativa no portal, então a alíquota é "
             "obrigatória. Informe a alíquota no cadastro do serviço.",
    "E0540": "Regra do portal (E0540): a prefeitura cadastrou este serviço como não sujeito ao ISS. O cadastro do serviço "
             "precisa estar como \"Não incidência\". Confirme com seu contador.",
    "E0010": "A série da nota está fora da faixa permitida. Confira a série no cadastro da empresa.",
    "E0004": "O identificador da nota não confere com os dados enviados.",
    "E0714": "A assinatura digital não foi aceita. Confira se o certificado está válido.",
    "E2400": "O identificador consultado está em formato inválido.",
    "E0345": "O código NBS não combina com o código de serviço escolhido.",
    "E0660": "A classificação tributária (cClassTrib) não combina com o NBS do serviço.",
}

RETENTAVEIS = {"E999"}


CAMPOS = {
    "email": "e-mail", "fone": "telefone", "xNome": "nome", "xLgr": "rua", "nro": "número",
    "xCpl": "complemento", "xBairro": "bairro", "CEP": "CEP", "cMun": "município (código IBGE)",
    "CPF": "CPF", "CNPJ": "CNPJ", "NIF": "NIF", "IM": "inscrição municipal", "xDescServ": "descrição do serviço",
    "cTribNac": "código de tributação nacional", "cNBS": "código NBS", "pAliq": "alíquota do ISS",
    "vServ": "valor do serviço", "pTotTribSN": "carga do Simples", "cIndOp": "indicador de operação",
    "cClassTrib": "cClassTrib", "CST": "CST", "serie": "série", "nDPS": "número da DPS",
}


def _campo_do_detalhe(detalhe: str) -> str | None:
    m = (re.search(r"element '(?:[^']*:)?(\w+)'", detalhe) or re.search(r":(\w+)' element", detalhe)
         or re.search(r"elemento '?(\w+)'?", detalhe))
    if not m:
        return None
    return CAMPOS.get(m.group(1), m.group(1))


def detalhar_esquema(detalhe: str) -> str:
    """Traduz o 'Complemento' do E1235 (mensagem técnica em inglês) para algo legível."""
    campo = _campo_do_detalhe(detalhe or "")
    if not campo:
        return ""
    if "invalid child element" in detalhe or "has incomplete content" in detalhe:
        return f" Problema no campo: {campo} (campo inesperado, fora de ordem ou faltando)."
    if "Pattern constraint" in detalhe or "invalid according to its datatype" in detalhe or "length" in detalhe.lower():
        return f" O campo {campo} está em um formato que o portal não aceita."
    return f" Problema no campo: {campo}."


REVOGACAO_INDISPONIVEL = ("O portal não conseguiu consultar a situação do certificado digital agora "
                          "(falha do próprio portal, não do seu certificado). Nada foi emitido. "
                          "Tente de novo em alguns minutos.")


def traduzir(codigo: str, descricao: str = "") -> str:
    if (codigo or "").upper() == "E0715" and "RevocationStatusUnknown" in (descricao or ""):
        return REVOGACAO_INDISPONIVEL
    base = MENSAGENS.get((codigo or "").upper())
    if base:
        if (codigo or "").upper() == "E1235":
            base += detalhar_esquema(descricao)
        return base
    return f"O portal recusou a nota ({codigo}): {descricao}".strip()
