"""Cliente HTTP somente leitura para a API v3 do Bling.

Responsabilidades:
- espaçar as chamadas para respeitar o limite de 3 requisições por segundo;
- repetir a chamada em caso de 429 (limite atingido), 5xx ou falha de rede,
  com espera exponencial e respeito ao header Retry-After;
- renovar o token uma vez quando a API devolver 401.

Só o método GET está exposto: o projeto nunca escreve no Bling.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any, Callable

import requests

from bling_report.config import API_BASE_URL

log = logging.getLogger(__name__)

ESPERA_MAXIMA_S = 60.0


class BlingAPIError(RuntimeError):
    def __init__(self, mensagem: str, status: int | None = None):
        super().__init__(mensagem)
        self.status = status


@dataclass
class Estatisticas:
    requisicoes: int = 0
    tentativas_429: int = 0
    tentativas_erro: int = 0
    renovacoes_token: int = 0
    erros: list[str] = field(default_factory=list)


class BlingClient:
    def __init__(
        self,
        token_manager,
        session: requests.Session | None = None,
        intervalo_minimo: float = 0.4,
        max_tentativas: int = 5,
        base_url: str = API_BASE_URL,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.tokens = token_manager
        self.session = session or requests.Session()
        self.intervalo_minimo = intervalo_minimo
        self.max_tentativas = max_tentativas
        self.base_url = base_url.rstrip("/")
        self._sleep = sleep
        self._clock = clock
        self._ultima_chamada: float | None = None
        self.stats = Estatisticas()

    # ------------------------------------------------------------------
    def get(self, caminho: str, params: dict[str, Any] | None = None) -> dict:
        url = f"{self.base_url}/{caminho.lstrip('/')}"
        token_renovado = False
        tentativa = 0

        while True:
            self._respeitar_intervalo()
            headers = {
                "Authorization": f"Bearer {self.tokens.get_access_token()}",
                "Accept": "application/json",
                "enable-jwt": "1",
            }
            try:
                resp = self.session.request("GET", url, params=params, headers=headers, timeout=30)
            except requests.RequestException as exc:
                resp = None
                motivo = f"falha de rede ({exc.__class__.__name__})"
            self.stats.requisicoes += 1

            if resp is not None and resp.status_code == 200:
                return resp.json()

            if resp is not None and resp.status_code == 401 and not token_renovado:
                log.warning("HTTP 401 em %s. Renovando token e repetindo.", caminho)
                self.tokens.refresh()
                self.stats.renovacoes_token += 1
                token_renovado = True
                continue

            repetivel = resp is None or resp.status_code == 429 or resp.status_code >= 500
            if repetivel and tentativa < self.max_tentativas:
                tentativa += 1
                if resp is not None:
                    motivo = f"HTTP {resp.status_code}"
                if resp is not None and resp.status_code == 429:
                    self.stats.tentativas_429 += 1
                else:
                    self.stats.tentativas_erro += 1
                espera = self._calcular_espera(resp, tentativa)
                log.warning(
                    "%s em %s. Tentativa %d de %d em %.1f s.",
                    motivo, caminho, tentativa, self.max_tentativas, espera,
                )
                self._sleep(espera)
                continue

            mensagem = self._mensagem_erro(resp, caminho, motivo if resp is None else None)
            self.stats.erros.append(mensagem)
            raise BlingAPIError(mensagem, None if resp is None else resp.status_code)

    def paginar(self, caminho: str, params: dict[str, Any], limite: int = 100, max_paginas: int = 1000):
        """Gera os registros de todas as páginas até a API devolver uma página incompleta."""
        for pagina in range(1, max_paginas + 1):
            corpo = self.get(caminho, {**params, "pagina": pagina, "limite": limite})
            dados = corpo.get("data") or []
            log.info("%s: página %d com %d registros.", caminho, pagina, len(dados))
            yield from dados
            if len(dados) < limite:
                return
        raise BlingAPIError(f"Limite de {max_paginas} páginas atingido em {caminho}.")

    # ------------------------------------------------------------------
    def _respeitar_intervalo(self) -> None:
        agora = self._clock()
        if self._ultima_chamada is not None:
            falta = self.intervalo_minimo - (agora - self._ultima_chamada)
            if falta > 0:
                self._sleep(falta)
        self._ultima_chamada = self._clock()

    @staticmethod
    def _calcular_espera(resp, tentativa: int) -> float:
        if resp is not None:
            retry_after = resp.headers.get("Retry-After")
            if retry_after:
                try:
                    return min(float(retry_after), ESPERA_MAXIMA_S)
                except ValueError:
                    pass
        return min(2 ** (tentativa - 1), ESPERA_MAXIMA_S)  # 1, 2, 4, 8, 16 s

    @staticmethod
    def _mensagem_erro(resp, caminho: str, motivo: str | None) -> str:
        if resp is None:
            return f"GET {caminho}: {motivo} após todas as tentativas."
        detalhe = ""
        try:
            erro = resp.json().get("error", {})
            detalhe = erro.get("description") or erro.get("message") or ""
        except ValueError:
            pass
        return f"GET {caminho}: HTTP {resp.status_code}. {detalhe}".strip()
