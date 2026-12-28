"""Senha esquecida, confirmação do e-mail e aceite dos termos."""
import datetime as dt
import re
from pathlib import Path

import pyotp
import pytest
from sqlalchemy import select

EMAIL, SENHA, NOVA = "teste@exemplo.com", "senha-forte-1", "outra-senha-2"
NOVO = {"nome": "Ana", "email": "ana@exemplo.com", "senha": "senha-da-ana", "aceite_termos": True}


@pytest.fixture
def caixa(api, monkeypatch):
    """Liga o envio simulado e devolve a caixa de saída."""
    from app import email_nota
    from app.config import config
    monkeypatch.setattr(config, "email_simulado", True)
    monkeypatch.setattr(config, "url_publica", "https://drux.com.br")
    email_nota.ENVIADOS.clear()
    return email_nota.ENVIADOS


def link(msg, caminho):
    return re.search(rf"https://drux\.com\.br{caminho}#(\S+)", msg.get_content())[1]


def pedir(api, caixa, email=EMAIL):
    assert api.post("/api/auth/esqueci-senha", json={"email": email}).json() == {"ok": True}
    return link(caixa[-1], "/nova-senha")


def trocar(api, segredo, senha=NOVA):
    return api.post("/api/auth/nova-senha", json={"link": segredo, "senha": senha})


def entrar(api, senha):
    return api.post("/api/auth/entrar", json={"email": EMAIL, "senha": senha})


def vencer_links():
    from app import db, models as m
    with db.Sessao() as s:
        for x in s.scalars(select(m.LinkEmail)):
            x.expira_em = m.agora() - dt.timedelta(seconds=1)
        s.commit()


def test_troca_a_senha_uma_vez_e_encerra_as_sessoes(api, caixa):
    antigo, segredo = pedir(api, caixa), pedir(api, caixa, "Teste@Exemplo.com")
    assert caixa[-1]["To"] == EMAIL
    assert trocar(api, segredo, "curta").status_code == 400       # e o link continua valendo
    assert trocar(api, segredo, "ç" * 40).status_code == 400
    r = trocar(api, segredo)
    assert r.json() == {"ok": True}                               # não abre a sessão sozinho
    assert "foi trocada" in caixa[-1]["Subject"]
    assert api.get("/api/eu").status_code == 401
    assert entrar(api, SENHA).status_code == 401
    assert entrar(api, NOVA).json()["token"]
    assert trocar(api, segredo).status_code == trocar(api, antigo).status_code == 400


def test_link_vencido_inventado_ou_de_outro_uso_nao_troca(api, caixa):
    api.post("/api/conta/confirmar-email")
    assert trocar(api, link(caixa[-1], "/confirmar-email")).status_code == 400
    assert trocar(api, "inventado").status_code == 400
    segredo = pedir(api, caixa)
    vencer_links()
    assert trocar(api, segredo).status_code == 400
    assert entrar(api, SENHA).status_code == 200


def test_o_segredo_do_link_nao_fica_no_banco(api, caixa):
    from app import db, models as m
    segredo = pedir(api, caixa)
    with db.Sessao() as s:
        assert segredo not in [x.resumo for x in s.scalars(select(m.LinkEmail))]


def test_nao_revela_quem_tem_conta_e_limita_os_pedidos(api, caixa):
    r = api.post("/api/auth/esqueci-senha", json={"email": "ninguem@exemplo.com"})
    assert r.status_code == 200 and r.json() == {"ok": True} and not caixa
    for _ in range(5):
        assert api.post("/api/auth/esqueci-senha", json={"email": EMAIL}).json() == {"ok": True}
    assert len(caixa) == 3
    for _ in range(14):
        api.post("/api/auth/esqueci-senha", json={"email": "ninguem@exemplo.com"})
    assert api.post("/api/auth/esqueci-senha", json={"email": EMAIL}).status_code == 429


def test_quem_errou_a_senha_muitas_vezes_entra_depois_de_trocar(api, caixa):
    for _ in range(5):
        entrar(api, "errada")
    assert entrar(api, SENHA).status_code == 429
    trocar(api, pedir(api, caixa))
    assert entrar(api, NOVA).status_code == 200


def test_trocar_a_senha_mantem_as_duas_etapas_e_o_bloqueio_do_codigo(api, caixa):
    p = api.post("/api/conta/segunda-etapa/preparar", json={"senha": SENHA}).json()
    api.post("/api/conta/segunda-etapa/ligar", json={"codigo": pyotp.TOTP(p["chave"]).now()})
    trocar(api, pedir(api, caixa))
    r = entrar(api, NOVA).json()
    assert r["segunda_etapa"] and "token" not in r
    for _ in range(5):
        api.post("/api/auth/segunda-etapa", json={"desafio": r["desafio"], "codigo": "000000"})
    trocar(api, pedir(api, caixa), SENHA)
    d = entrar(api, SENHA).json()["desafio"]
    assert api.post("/api/auth/segunda-etapa", json={"desafio": d, "codigo": "000000"}).status_code == 429


def test_falha_no_envio_nao_muda_a_resposta(api, caixa, monkeypatch):
    from app import email_nota

    def fora(_):
        raise OSError("sem rede")
    monkeypatch.setattr(email_nota, "_mandar", fora)
    assert api.post("/api/auth/esqueci-senha", json={"email": EMAIL}).json() == {"ok": True}
    r = api.post("/api/conta/confirmar-email")                    # aqui a pessoa já está na conta: vê o motivo
    assert r.status_code == 502 and "não conseguiu falar" in r.json()["detail"]["mensagens"][0]


def test_sem_envio_configurado_avisa_e_nao_trava_nada(api):
    assert api.post("/api/auth/esqueci-senha", json={"email": EMAIL}).status_code == 503
    assert api.get("/api/eu").json()["falta_confirmar_email"] is False


def test_cadastro_manda_a_confirmacao_e_o_certificado_espera_por_ela(empresa_pronta, caixa):
    from app.motor.simulador import gerar_pfx
    api, *_ = empresa_pronta
    tok = api.post("/api/auth/cadastro", json=NOVO).json()["token"]
    segredo = link(caixa[-1], "/confirmar-email")

    def certificado():
        return api.post("/api/certificado", files={"arquivo": ("a1.pfx", gerar_pfx())},
                        data={"senha": "senha-teste", "consentimento": "true"})
    assert api.get("/api/eu").json()["falta_confirmar_email"]     # conta de antes desta novidade
    r = certificado()
    assert r.status_code == 403 and "Confirme" in r.json()["detail"]["mensagens"][0]
    r = api.post("/api/banco", data={"client_id": "x" * 10, "segredo": "x" * 10, "consentimento": "true"},
                 files={"arquivos": ("a.crt", b"x")})
    assert r.status_code == 403 and "Confirme" in r.json()["detail"]["mensagens"][0]
    api.post("/api/conta/confirmar-email")
    meu = link(caixa[-1], "/confirmar-email")
    for _ in range(2):                                            # abrir o link de novo não é erro
        assert api.post("/api/auth/confirmar-email", json={"link": meu}).status_code == 200
    assert certificado().status_code == 200

    ana = {"Authorization": f"Bearer {tok}"}
    assert api.get("/api/eu", headers=ana).json()["falta_confirmar_email"]
    assert api.post("/api/auth/confirmar-email", json={"link": segredo}).status_code == 200
    assert api.get("/api/eu", headers=ana).json()["falta_confirmar_email"] is False


def test_reenvio_da_confirmacao_tem_limite_e_o_link_vence(api, caixa):
    for _ in range(3):
        codigo = api.post("/api/conta/confirmar-email").status_code
        ultimo = codigo
    # o cadastro já contou como o primeiro envio
    assert ultimo == 429 and len(caixa) == 2
    vencer_links()
    assert api.post("/api/auth/confirmar-email", json={"link": link(caixa[-1], "/confirmar-email")}).status_code == 400


def pedir_troca(api, novo="nbn@exemplo.com", senha=SENHA, **mais):
    return api.post("/api/conta/email", json={"email": novo, "senha": senha, **mais})


def confirmar(api, segredo):
    return api.post("/api/auth/confirmar-email", json={"link": segredo})


def test_trocar_o_email_so_vale_depois_do_link_e_mantem_a_empresa(empresa_pronta, caixa):
    api, *_ = empresa_pronta
    assert pedir_troca(api, senha="errada").status_code == 400
    assert pedir_troca(api, EMAIL).status_code == 400
    senha_antiga = pedir(api, caixa)
    assert pedir_troca(api, "outro@exemplo.com").status_code == 200
    outro = link(caixa[-1], "/confirmar-email")
    assert pedir_troca(api, "NBN@exemplo.com").status_code == 200
    assert caixa[-1]["To"] == "nbn@exemplo.com"
    segredo = link(caixa[-1], "/confirmar-email")
    antes = api.get("/api/eu").json()
    assert antes["email"] == EMAIL and entrar(api, SENHA).status_code == 200
    assert confirmar(api, segredo).json()["email"] == "nbn@exemplo.com"
    assert caixa[-1]["To"] == EMAIL and "foi trocado" in caixa[-1]["Subject"]
    enviados = len(caixa)
    assert confirmar(api, segredo).status_code == 200 and len(caixa) == enviados     # abrir de novo não faz nada
    depois = api.get("/api/eu").json()                                               # a sessão continua
    assert depois["email"] == "nbn@exemplo.com" and depois["falta_confirmar_email"] is False
    assert (depois["empresa_id"], depois["perfil"]) == (antes["empresa_id"], "dono")
    assert api.get("/api/certificado").json()
    assert entrar(api, SENHA).status_code == 401
    assert api.post("/api/auth/entrar", json={"email": "nbn@exemplo.com", "senha": SENHA}).status_code == 200
    # os links antigos não mexem mais na conta
    assert trocar(api, senha_antiga).status_code == confirmar(api, outro).status_code == 400


def test_trocar_o_email_respeita_outra_conta_as_duas_etapas_e_a_senha_nova(api, caixa):
    pedir_troca(api, NOVO["email"])
    segredo = link(caixa[-1], "/confirmar-email")
    api.post("/api/auth/cadastro", json=NOVO)
    assert confirmar(api, segredo).status_code == 400              # o endereço ganhou dono antes do link
    assert pedir_troca(api, NOVO["email"]).status_code == 409
    p = api.post("/api/conta/segunda-etapa/preparar", json={"senha": SENHA}).json()
    r = api.post("/api/conta/segunda-etapa/ligar", json={"codigo": pyotp.TOTP(p["chave"]).now()}).json()
    api.headers["Authorization"] = f"Bearer {r['token']}"
    assert pedir_troca(api).status_code == 400
    assert pedir_troca(api, codigo=r["codigos"][0]).status_code == 200
    segredo = link(caixa[-1], "/confirmar-email")
    trocar(api, pedir(api, caixa))                                 # quem recupera a senha cancela a troca pendente
    assert confirmar(api, segredo).status_code == 400


def test_o_aviso_sabe_se_o_link_ja_foi_enviado(api, caixa):
    from app import db, models as m
    with db.Sessao() as s:                                         # como nas contas de antes desta novidade
        s.query(m.LinkEmail).delete()
        s.commit()
    assert api.get("/api/eu").json()["confirmacao_enviada"] is False
    api.post("/api/conta/confirmar-email")
    assert api.get("/api/eu").json()["confirmacao_enviada"]


def test_cadastro_exige_o_aceite_e_guarda_a_versao(api):
    from app import contas, db, models as m
    assert api.post("/api/auth/cadastro", json={**NOVO, "aceite_termos": False}).status_code == 400
    assert api.post("/api/auth/cadastro", json={**NOVO, "senha": "x" * 73}).status_code == 400
    assert api.post("/api/auth/cadastro", json=NOVO).status_code == 200
    with db.Sessao() as s:
        u = s.scalar(select(m.Usuario).where(m.Usuario.email == NOVO["email"]))
        assert u.termos_versao == contas.TERMOS_VERSAO and u.termos_em
        a = s.scalar(select(m.Acesso).where(m.Acesso.usuario_id == u.id, m.Acesso.acao == "termos_aceitos"))
        assert a.detalhe == f"versão {contas.TERMOS_VERSAO}"


def test_versao_nova_dos_termos_pede_novo_aceite(api, monkeypatch):
    from app import contas
    assert api.get("/api/eu").json()["falta_aceitar_termos"] is False
    velha = contas.TERMOS_VERSAO
    monkeypatch.setattr(contas, "TERMOS_VERSAO", "9.9")
    assert api.get("/api/eu").json()["falta_aceitar_termos"]
    assert api.post("/api/conta/termos", json={"versao": velha}).status_code == 409
    assert api.post("/api/conta/termos", json={"versao": "9.9"}).status_code == 200
    assert api.get("/api/eu").json()["falta_aceitar_termos"] is False


def test_as_telas_mostram_a_versao_que_o_servidor_registra():
    from app import contas
    tela = Path(__file__).resolve().parents[2] / "frontend/src/paginas/Legal.tsx"
    assert f"VERSAO = '{contas.TERMOS_VERSAO}'" in tela.read_text(encoding="utf-8")
