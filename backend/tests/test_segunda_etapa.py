"""Login em duas etapas, limite de tentativas e encerramento de sessões."""
import datetime as dt

import pyotp
import pytest

SENHA = "senha-forte-1"
LOGIN = {"email": "teste@exemplo.com", "senha": SENHA}


@pytest.fixture
def relogio(monkeypatch):
    """Relógio controlado: cada código TOTP vale 30 s."""
    from app import segunda_etapa as S

    class Relogio:
        t = 1_800_000_000

        def time(self):
            return self.t
    r = Relogio()
    monkeypatch.setattr(S, "time", r)
    return r


@pytest.fixture
def ligada(api, relogio):
    p = api.post("/api/conta/segunda-etapa/preparar", json={"senha": SENHA}).json()
    totp = pyotp.TOTP(p["chave"])
    r = api.post("/api/conta/segunda-etapa/ligar", json={"codigo": totp.at(relogio.t)})
    assert r.status_code == 200, r.text
    api.antigo = api.headers["Authorization"]
    api.headers["Authorization"] = f"Bearer {r.json()['token']}"
    relogio.t += 30
    return api, totp, relogio, r.json()["codigos"]


def desafio(api):
    r = api.post("/api/auth/entrar", json=LOGIN).json()
    assert r["segunda_etapa"] and "token" not in r
    return r["desafio"]


def segunda(api, codigo, d=None):
    return api.post("/api/auth/segunda-etapa", json={"desafio": d or desafio(api), "codigo": codigo})


def test_sem_segunda_etapa_o_login_continua_igual(api):
    assert api.post("/api/auth/entrar", json=LOGIN).json()["token"]
    assert api.get("/api/eu").json()["segunda_etapa"] is False


def test_preparar_exige_a_senha_e_nao_liga_sozinho(api):
    assert api.post("/api/conta/segunda-etapa/preparar", json={"senha": "outra"}).status_code == 400
    p = api.post("/api/conta/segunda-etapa/preparar", json={"senha": SENHA}).json()
    assert p["qrcode"].startswith("data:image/png;base64,")
    assert api.post("/api/conta/segunda-etapa/ligar", json={"codigo": "abc"}).status_code == 400
    assert api.post("/api/auth/entrar", json=LOGIN).json()["token"]


def test_login_pede_o_codigo_e_ele_vale_uma_vez(ligada):
    api, totp, relogio, _ = ligada
    codigo = totp.at(relogio.t)
    r = segunda(api, codigo[:3] + " " + codigo[3:])
    assert r.status_code == 200 and r.json()["token"]
    assert segunda(api, codigo).status_code == 400          # repetido
    relogio.t += 30
    assert segunda(api, totp.at(relogio.t)).status_code == 200
    assert segunda(api, totp.at(relogio.t - 90)).status_code == 400   # velho demais


def test_codigo_usado_para_ligar_nao_serve_para_entrar(ligada):
    api, totp, relogio, _ = ligada
    assert segunda(api, totp.at(relogio.t - 30)).status_code == 400


def test_desafio_nao_e_sessao_nem_sessao_e_desafio(ligada):
    api, totp, relogio, _ = ligada
    d = desafio(api)
    assert api.get("/api/eu", headers={"Authorization": f"Bearer {d}"}).status_code == 401
    sessao = api.headers["Authorization"].removeprefix("Bearer ")
    assert segunda(api, totp.at(relogio.t), sessao).status_code == 401


def test_ligar_encerra_as_outras_sessoes(ligada):
    api, *_ = ligada
    assert api.get("/api/eu", headers={"Authorization": api.antigo}).status_code == 401
    assert api.get("/api/eu").json()["segunda_etapa"] is True


def test_token_de_antes_da_atualizacao_continua_valendo(api):
    import jwt
    from app.config import config
    exp = dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=1)
    velho = jwt.encode({"sub": "1", "exp": exp}, config.segredo_sessao, algorithm="HS256")
    assert api.get("/api/eu", headers={"Authorization": f"Bearer {velho}"}).status_code == 200


def test_codigo_reserva_vale_uma_vez(ligada):
    api, _, _, codigos = ligada
    assert len(set(codigos)) == 10
    assert segunda(api, codigos[0].lower().replace("-", " ")).status_code == 200
    assert segunda(api, codigos[0]).status_code == 400
    assert api.get("/api/conta/segunda-etapa").json()["codigos_restantes"] == 9


def test_segredos_nao_ficam_legiveis_no_banco(ligada):
    from app import models as m
    from app.db import Sessao
    _, totp, _, codigos = ligada
    with Sessao() as db:
        u = db.get(m.Usuario, 1)
        assert totp.secret.encode() not in u.totp_segredo and u.totp_pendente is None
        assert not set(codigos) & set(u.codigos_reserva)


def test_novos_codigos_invalidam_os_antigos(ligada):
    api, totp, relogio, codigos = ligada
    r = api.post("/api/conta/segunda-etapa/codigos", json={"senha": SENHA, "codigo": totp.at(relogio.t)})
    assert r.status_code == 200
    assert segunda(api, codigos[1]).status_code == 400
    assert segunda(api, r.json()["codigos"][1]).status_code == 200


def test_desligar_exige_senha_e_codigo(ligada):
    api, totp, relogio, _ = ligada
    url = "/api/conta/segunda-etapa/desligar"
    assert api.post(url, json={"senha": "errada", "codigo": totp.at(relogio.t)}).status_code == 400
    assert api.post(url, json={"senha": SENHA, "codigo": "000000x"}).status_code == 400
    r = api.post(url, json={"senha": SENHA, "codigo": totp.at(relogio.t)})
    assert r.status_code == 200
    assert api.post("/api/auth/entrar", json=LOGIN).json()["token"]


def _envelhecer(minutos):
    from app import models as m
    from app.db import Sessao
    with Sessao() as db:
        for a in db.query(m.Acesso):
            a.em = a.em - dt.timedelta(minutes=minutos)
        db.commit()


def test_cinco_codigos_errados_bloqueiam_por_15_minutos(ligada):
    api, totp, relogio, _ = ligada
    d = desafio(api)
    for _ in range(5):
        assert segunda(api, "abc", d).status_code == 400
    assert segunda(api, totp.at(relogio.t), d).status_code == 429     # nem o certo passa
    _envelhecer(16)
    assert segunda(api, totp.at(relogio.t), d).status_code == 200


def test_cinco_senhas_erradas_bloqueiam_so_aquele_ip(api, monkeypatch):
    from app.config import config
    monkeypatch.setattr(config, "cabecalho_ip", "Fly-Client-IP")
    def entrar(senha, ip, **extra):
        return api.post("/api/auth/entrar", json={**LOGIN, "senha": senha}, headers={"Fly-Client-IP": ip, **extra})
    for i in range(5):
        # trocar o X-Forwarded-For não ajuda quem está tentando adivinhar
        assert entrar("errada", "203.0.113.1", **{"X-Forwarded-For": f"198.51.100.{i}"}).status_code == 401
    assert entrar(SENHA, "203.0.113.1").status_code == 429
    assert entrar(SENHA, "203.0.113.2").status_code == 200            # o dono, de outro lugar, entra
    _envelhecer(16)
    assert entrar(SENHA, "203.0.113.1").status_code == 200


def test_login_certo_zera_a_contagem(api):
    for _ in range(2):
        for _ in range(4):
            assert api.post("/api/auth/entrar", json={**LOGIN, "senha": "errada"}).status_code == 401
        assert api.post("/api/auth/entrar", json=LOGIN).status_code == 200


def test_ip_que_tenta_muitos_emails_e_bloqueado(api):
    for i in range(30):
        assert api.post("/api/auth/entrar", json={"email": f"x{i}@exemplo.com", "senha": "a"}).status_code == 401
    assert api.post("/api/auth/entrar", json={"email": "y@exemplo.com", "senha": "a"}).status_code == 429
