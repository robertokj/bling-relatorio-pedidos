"""Autenticação OAuth 2.0 (authorization code) na API v3 do Bling.

Fluxo:
1. `python -m bling_report auth` abre a tela de autorização do Bling.
2. O Bling redireciona para BLING_REDIRECT_URI com ?code=...&state=...
3. O code (válido por cerca de 30 segundos) é trocado por access_token e refresh_token.
4. Os tokens são gravados no .env. A cada execução, o access_token é renovado
   automaticamente quando está perto de expirar ou quando a API devolve 401.

O refresh_token vale 30 dias. Se ficar mais de 30 dias sem rodar, refaça o passo 1.
"""

from __future__ import annotations

import logging
import os
import secrets
import threading
import time
import webbrowser
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Callable, Protocol
from urllib.parse import parse_qs, urlencode, urlparse

import requests
from dotenv import set_key

from bling_report.config import AUTHORIZE_URL, TOKEN_URL, Settings

log = logging.getLogger(__name__)

# Renova o token um pouco antes de expirar, para não falhar no meio da extração.
MARGEM_RENOVACAO_S = 120

# O Bling descontinuou o token opaco: o header abaixo pede tokens no modelo JWT.
HEADERS_OAUTH = {"Accept": "1.0", "enable-jwt": "1"}


class AuthError(RuntimeError):
    """Falha de autenticação que exige ação do usuário."""


@dataclass
class TokenSet:
    access_token: str
    refresh_token: str
    expires_at: float  # epoch em segundos

    @classmethod
    def from_response(cls, payload: dict, agora: float) -> "TokenSet":
        try:
            return cls(
                access_token=payload["access_token"],
                refresh_token=payload["refresh_token"],
                expires_at=agora + float(payload.get("expires_in", 0)),
            )
        except KeyError as exc:
            raise AuthError(f"Resposta de token sem o campo {exc}.") from exc


class TokenStore(Protocol):
    def load(self) -> TokenSet | None: ...
    def save(self, tokens: TokenSet) -> None: ...


class EnvTokenStore:
    """Guarda os tokens no próprio .env, único local com dados sensíveis."""

    CHAVES = ("BLING_ACCESS_TOKEN", "BLING_REFRESH_TOKEN", "BLING_TOKEN_EXPIRES_AT")

    def __init__(self, env_path: Path):
        self.env_path = Path(env_path)

    def load(self) -> TokenSet | None:
        access, refresh, expira = (os.getenv(c, "").strip() for c in self.CHAVES)
        if not refresh:
            return None
        try:
            expires_at = float(expira) if expira else 0.0
        except ValueError:
            expires_at = 0.0
        return TokenSet(access, refresh, expires_at)

    def save(self, tokens: TokenSet) -> None:
        if not self.env_path.exists():
            self.env_path.touch(mode=0o600)
        valores = (tokens.access_token, tokens.refresh_token, str(int(tokens.expires_at)))
        for chave, valor in zip(self.CHAVES, valores):
            set_key(str(self.env_path), chave, valor, quote_mode="never")
            os.environ[chave] = valor


class TokenManager:
    def __init__(
        self,
        settings: Settings,
        store: TokenStore,
        session: requests.Session | None = None,
        clock: Callable[[], float] = time.time,
    ):
        self.settings = settings
        self.store = store
        self.session = session or requests.Session()
        self.clock = clock
        self._tokens: TokenSet | None = None

    # ---- uso normal -------------------------------------------------------
    def get_access_token(self) -> str:
        if self._tokens is None:
            self._tokens = self.store.load()
        if self._tokens is None:
            raise AuthError(
                "Nenhum token encontrado no .env. Rode: python -m bling_report auth"
            )
        if not self._tokens.access_token or self._expirado(self._tokens):
            log.info("Access token expirado ou perto de expirar. Renovando.")
            self.refresh()
        return self._tokens.access_token

    def _expirado(self, tokens: TokenSet) -> bool:
        return tokens.expires_at - MARGEM_RENOVACAO_S <= self.clock()

    def refresh(self) -> TokenSet:
        if self._tokens is None:
            self._tokens = self.store.load()
        if self._tokens is None:
            raise AuthError("Sem refresh_token. Rode: python -m bling_report auth")
        novo = self._post_token(
            {"grant_type": "refresh_token", "refresh_token": self._tokens.refresh_token}
        )
        self._tokens = novo
        self.store.save(novo)
        log.info("Token renovado com sucesso.")
        return novo

    # ---- autorização inicial ---------------------------------------------
    def authorize_url(self, state: str) -> str:
        query = {"response_type": "code", "client_id": self.settings.client_id, "state": state}
        if self.settings.redirect_uri:
            query["redirect_uri"] = self.settings.redirect_uri
        return f"{AUTHORIZE_URL}?{urlencode(query)}"

    def exchange_code(self, code: str) -> TokenSet:
        tokens = self._post_token({"grant_type": "authorization_code", "code": code})
        self._tokens = tokens
        self.store.save(tokens)
        return tokens

    # ---- chamada ao endpoint de token ------------------------------------
    def _post_token(self, data: dict) -> TokenSet:
        self.settings.exigir_credenciais()
        resp = self.session.post(
            TOKEN_URL,
            data=data,
            auth=(self.settings.client_id, self.settings.client_secret),  # HTTP Basic
            headers=HEADERS_OAUTH,
            timeout=30,
        )
        if resp.status_code in (400, 401):
            raise AuthError(
                f"O Bling recusou o token (HTTP {resp.status_code}). Se o refresh_token "
                "tiver mais de 30 dias ou o code tiver expirado, rode de novo: "
                "python -m bling_report auth"
            )
        if resp.status_code >= 300:
            raise AuthError(f"Erro HTTP {resp.status_code} no endpoint de token.")
        return TokenSet.from_response(resp.json(), self.clock())


# ---------------------------------------------------------------------------
# Fluxo interativo de autorização (comando "auth")
# ---------------------------------------------------------------------------

def _extrair_code(url_ou_code: str, state_esperado: str) -> str:
    texto = url_ou_code.strip()
    if "code=" not in texto:
        return texto
    query = parse_qs(urlparse(texto).query)
    if query.get("state", [""])[0] != state_esperado:
        raise AuthError("O parâmetro state não confere. Autorização descartada por segurança.")
    return query["code"][0]


def _capturar_callback_local(redirect_uri: str, state: str, timeout_s: int = 300) -> str:
    """Sobe um servidor HTTP local só para receber o redirecionamento do Bling."""
    alvo = urlparse(redirect_uri)
    resultado: dict[str, str] = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            url = urlparse(self.path)
            if url.path != (alvo.path or "/"):
                self.send_response(404)
                self.end_headers()
                return
            query = parse_qs(url.query)
            resultado["state"] = query.get("state", [""])[0]
            resultado["code"] = query.get("code", [""])[0]
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(
                "<h3>Autorização recebida. Pode fechar esta aba e voltar ao terminal.</h3>".encode()
            )

        def log_message(self, *args):  # silencia o log padrão do http.server
            return

    servidor = HTTPServer((alvo.hostname or "localhost", alvo.port or 80), Handler)
    servidor.timeout = 1
    limite = time.time() + timeout_s
    while "code" not in resultado and time.time() < limite:
        servidor.handle_request()
    servidor.server_close()

    if "code" not in resultado or not resultado["code"]:
        raise AuthError("Tempo esgotado aguardando o retorno do Bling.")
    if resultado["state"] != state:
        raise AuthError("O parâmetro state não confere. Autorização descartada por segurança.")
    return resultado["code"]


def autorizar_interativo(manager: TokenManager, manual: bool = False) -> None:
    settings = manager.settings
    settings.exigir_credenciais()
    state = secrets.token_urlsafe(16)
    url = manager.authorize_url(state)

    print("\n1) Abra esta URL, entre com a conta de TESTE do Bling e autorize o app:\n")
    print(f"   {url}\n")
    threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()

    local = urlparse(settings.redirect_uri).hostname in {"localhost", "127.0.0.1"}
    if local and not manual:
        print(f"2) Aguardando o retorno em {settings.redirect_uri} ...")
        code = _capturar_callback_local(settings.redirect_uri, state)
    else:
        print("2) Depois de autorizar, copie a URL completa para onde o Bling redirecionou")
        print("   e cole abaixo RAPIDAMENTE (o code expira em cerca de 30 segundos).")
        code = _extrair_code(input("   URL ou code: "), state)

    manager.exchange_code(code)
    print("\nTokens gravados no .env. Pronto para gerar relatórios.")
