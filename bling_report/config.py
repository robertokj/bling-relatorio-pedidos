"""Configuração lida do arquivo .env.

Todas as credenciais e tokens vivem somente no .env (que está no .gitignore).
Nada sensível é gravado em outro arquivo, log ou relatório.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

API_BASE_URL = "https://api.bling.com.br/Api/v3"
AUTHORIZE_URL = "https://www.bling.com.br/Api/v3/oauth/authorize"
TOKEN_URL = "https://api.bling.com.br/Api/v3/oauth/token"

# Limite documentado pelo Bling: 3 requisições por segundo e 120.000 por dia,
# contados para a conta inteira. 0,4 s entre chamadas deixa margem de segurança.
INTERVALO_MINIMO_PADRAO = 0.4
MAX_TENTATIVAS_PADRAO = 5
LIMITE_POR_PAGINA = 100  # máximo aceito pelo endpoint /pedidos/vendas


class ConfigError(RuntimeError):
    """Configuração ausente ou inválida."""


def _bool(valor: str | None, padrao: bool = False) -> bool:
    if valor is None or valor.strip() == "":
        return padrao
    return valor.strip().lower() in {"1", "true", "sim", "yes", "s"}


def _float(valor: str | None, padrao: float) -> float:
    try:
        return float(valor) if valor not in (None, "") else padrao
    except ValueError as exc:
        raise ConfigError(f"Valor numérico inválido no .env: {valor!r}") from exc


@dataclass
class Settings:
    env_path: Path
    client_id: str
    client_secret: str
    redirect_uri: str
    incluir_cancelados: bool
    intervalo_minimo: float
    max_tentativas: int

    def exigir_credenciais(self) -> None:
        faltando = [
            nome
            for nome, valor in (
                ("BLING_CLIENT_ID", self.client_id),
                ("BLING_CLIENT_SECRET", self.client_secret),
            )
            if not valor
        ]
        if faltando:
            raise ConfigError(
                "Variáveis ausentes no .env: " + ", ".join(faltando)
                + ". Copie .env.example para .env e preencha."
            )


def carregar_settings(env_path: str | Path = ".env") -> Settings:
    env_path = Path(env_path)
    if env_path.exists():
        load_dotenv(env_path, override=True)
    return Settings(
        env_path=env_path,
        client_id=os.getenv("BLING_CLIENT_ID", "").strip(),
        client_secret=os.getenv("BLING_CLIENT_SECRET", "").strip(),
        redirect_uri=os.getenv("BLING_REDIRECT_URI", "").strip(),
        incluir_cancelados=_bool(os.getenv("INCLUIR_CANCELADOS_NO_FATURAMENTO")),
        intervalo_minimo=max(
            _float(os.getenv("BLING_INTERVALO_MINIMO"), INTERVALO_MINIMO_PADRAO), 0.34
        ),
        max_tentativas=int(_float(os.getenv("BLING_MAX_TENTATIVAS"), MAX_TENTATIVAS_PADRAO)),
    )
