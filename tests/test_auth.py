import base64
import os

import pytest

from bling_report.auth import AuthError, EnvTokenStore, TokenManager, _extrair_code
from bling_report.config import TOKEN_URL, carregar_settings


class Resp:
    def __init__(self, status, corpo=None):
        self.status_code = status
        self._corpo = corpo or {}

    def json(self):
        return self._corpo


class SessaoToken:
    def __init__(self, resposta):
        self.resposta = resposta
        self.posts = []

    def post(self, url, data=None, auth=None, headers=None, timeout=None):
        self.posts.append({"url": url, "data": data, "auth": auth, "headers": headers})
        return self.resposta


@pytest.fixture
def env(tmp_path, monkeypatch):
    for chave in list(os.environ):
        if chave.startswith("BLING_"):
            monkeypatch.delenv(chave)
    arquivo = tmp_path / ".env"
    arquivo.write_text(
        "BLING_CLIENT_ID=cid\nBLING_CLIENT_SECRET=segredo\n"
        "BLING_ACCESS_TOKEN=velho\nBLING_REFRESH_TOKEN=r-velho\nBLING_TOKEN_EXPIRES_AT=1000\n"
    )
    return arquivo


def test_renova_token_expirado_e_grava_no_env(env):
    settings = carregar_settings(env)
    sessao = SessaoToken(Resp(200, {"access_token": "novo", "refresh_token": "r-novo", "expires_in": 21600}))
    tm = TokenManager(settings, EnvTokenStore(env), sessao, clock=lambda: 5000.0)

    assert tm.get_access_token() == "novo"
    post = sessao.posts[0]
    assert post["url"] == TOKEN_URL
    assert post["auth"] == ("cid", "segredo")  # HTTP Basic, nunca no body
    assert post["data"] == {"grant_type": "refresh_token", "refresh_token": "r-velho"}
    conteudo = env.read_text()
    assert "BLING_ACCESS_TOKEN=novo" in conteudo
    assert "BLING_REFRESH_TOKEN=r-novo" in conteudo
    assert "BLING_TOKEN_EXPIRES_AT=26600" in conteudo


def test_token_valido_nao_chama_endpoint(env, monkeypatch):
    settings = carregar_settings(env)
    monkeypatch.setenv("BLING_TOKEN_EXPIRES_AT", "99999")  # token ainda válido
    sessao = SessaoToken(Resp(500))
    tm = TokenManager(settings, EnvTokenStore(env), sessao, clock=lambda: 5000.0)
    assert tm.get_access_token() == "velho"
    assert sessao.posts == []


def test_refresh_recusado_pede_nova_autorizacao(env):
    settings = carregar_settings(env)
    tm = TokenManager(settings, EnvTokenStore(env), SessaoToken(Resp(400)), clock=lambda: 5000.0)
    with pytest.raises(AuthError, match="python -m bling_report auth"):
        tm.get_access_token()


def test_basic_auth_codificado_como_o_bling_exige():
    esperado = base64.b64encode(b"cid:segredo").decode()
    import requests
    req = requests.Request("POST", TOKEN_URL, auth=("cid", "segredo")).prepare()
    assert req.headers["Authorization"] == f"Basic {esperado}"


def test_state_divergente_e_rejeitado():
    with pytest.raises(AuthError):
        _extrair_code("https://localhost/cb?code=abc&state=outro", "esperado")
    assert _extrair_code("https://localhost/cb?code=abc&state=ok", "ok") == "abc"
