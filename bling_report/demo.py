"""Modo demonstração: uma API do Bling fictícia, em memória.

Permite rodar o pipeline completo (paginação, limite de requisições, retry em 429,
consolidação e Excel) sem credenciais e sem nenhum dado real. Os pedidos seguem
o formato de resposta do endpoint GET /pedidos/vendas da API v3.
"""

from __future__ import annotations

import json
import random
from datetime import date, timedelta
from urllib.parse import urlparse

EMPRESA_FICTICIA = "Casa Aurora Utilidades (fictícia)"

CANAIS = [  # id, descrição, peso no volume, ticket médio aproximado, taxa de cancelamento
    (204578101, "Loja virtual (site próprio)", 0.22, 210.0, 0.04),
    (204578102, "Mercado Livre", 0.34, 145.0, 0.06),
    (204578103, "Shopee", 0.27, 78.0, 0.09),
    (204578104, "Amazon", 0.08, 165.0, 0.04),
    (204578105, "Magalu", 0.05, 130.0, 0.05),
    (0, None, 0.04, 260.0, 0.02),  # venda direta, sem canal vinculado
]

SITUACOES = {
    6: {"id": 6, "nome": "Em aberto", "idHerdado": 0},
    9: {"id": 9, "nome": "Atendido", "idHerdado": 0},
    12: {"id": 12, "nome": "Cancelado", "idHerdado": 0},
    15: {"id": 15, "nome": "Em andamento", "idHerdado": 0},
    24: {"id": 24, "nome": "Verificado", "idHerdado": 0},
    # Situação personalizada: herda de "Atendido" e por isso entra nessa categoria.
    812345: {"id": 812345, "nome": "Enviado à transportadora", "idHerdado": 9},
}

NOMES = ["Ana", "Bruno", "Carla", "Diego", "Elisa", "Fábio", "Gabriela", "Heitor", "Isabela",
         "João", "Larissa", "Marcos", "Natália", "Otávio", "Paula", "Rafael", "Sofia", "Tiago",
         "Vitória", "William"]
SOBRENOMES = ["Teste", "Exemplo", "Fictício", "Demonstração", "Modelo", "Amostra"]


def _ultima_sexta_novembro(ano: int) -> date:
    d = date(ano, 11, 30)
    while d.weekday() != 4:
        d -= timedelta(days=1)
    return d


def gerar_pedidos(inicio: date, fim: date, seed: int = 2026) -> list[dict]:
    rng = random.Random(seed + inicio.toordinal())
    pedidos, numero, id_base = [], 48210, 19876540000
    dias = (fim - inicio).days + 1
    for n in range(dias):
        dia = inicio + timedelta(days=n)
        volume = 72 * (0.8 if dia.weekday() >= 5 else 1.0)
        if dia == _ultima_sexta_novembro(dia.year):
            volume *= 2.6  # Black Friday
        elif abs((dia - _ultima_sexta_novembro(dia.year)).days) == 1:
            volume *= 1.5
        for _ in range(int(rng.gauss(volume, volume * 0.08))):
            loja_id, _, _, ticket, tx_cancel = rng.choices(CANAIS, weights=[c[2] for c in CANAIS])[0]
            produtos = round(max(19.9, rng.lognormvariate(0, 0.55) * ticket * 0.87), 2)
            frete = round(rng.choice([0, 0, 14.9, 19.9, 24.9]), 2) if loja_id in (204578101, 0) else 0.0
            desconto = round(produtos * rng.choice([0, 0, 0, 0.05, 0.10]), 2)
            idade = (fim - dia).days
            situacao = _sortear_situacao(rng, idade, tx_cancel)
            numero += 1
            id_base += rng.randint(3, 40)
            pedidos.append({
                "id": id_base,
                "numero": numero,
                "numeroLoja": _numero_loja(rng, loja_id),
                "data": dia.isoformat(),
                "dataSaida": dia.isoformat() if situacao in (9, 812345) else "0000-00-00",
                "dataPrevista": (dia + timedelta(days=3)).isoformat(),
                "totalProdutos": produtos,
                "total": round(produtos + frete - desconto, 2),
                "contato": {
                    "id": 17000000000 + rng.randint(1, 9999),
                    "nome": f"{rng.choice(NOMES)} {rng.choice(SOBRENOMES)}",
                    "tipoPessoa": "F",
                    "numeroDocumento": "000.000.000-00",
                },
                "situacao": {"id": situacao, "valor": 0},
                "loja": {"id": loja_id},
            })
    return pedidos


def _sortear_situacao(rng: random.Random, idade_dias: int, tx_cancel: float) -> int:
    if rng.random() < tx_cancel:
        return 12
    if idade_dias <= 1:
        pesos = {6: 0.55, 15: 0.25, 24: 0.10, 9: 0.10}
    elif idade_dias <= 3:
        pesos = {6: 0.15, 15: 0.20, 812345: 0.25, 9: 0.40}
    else:
        pesos = {6: 0.03, 15: 0.04, 812345: 0.08, 9: 0.85}
    return rng.choices(list(pesos), weights=list(pesos.values()))[0]


def _numero_loja(rng: random.Random, loja_id: int) -> str:
    if loja_id == 204578101:
        return f"#{rng.randint(10000, 99999)}"
    if loja_id == 204578102:
        return f"20000{rng.randint(10**9, 10**10 - 1)}"
    if loja_id == 204578103:
        return f"2611{rng.randint(10**9, 10**10 - 1):X}"
    if loja_id == 204578104:
        return f"702-{rng.randint(10**6, 10**7 - 1)}-{rng.randint(10**6, 10**7 - 1)}"
    if loja_id == 204578105:
        return f"LU-{rng.randint(10**8, 10**9 - 1)}"
    return ""


# ---------------------------------------------------------------------------
class _Resposta:
    def __init__(self, status: int, corpo: dict | None = None, headers: dict | None = None):
        self.status_code = status
        self._corpo = corpo or {}
        self.headers = headers or {}
        self.text = json.dumps(self._corpo, ensure_ascii=False)

    def json(self) -> dict:
        return self._corpo


class FakeBlingSession:
    """Substitui requests.Session e responde como a API v3 do Bling."""

    def __init__(self, inicio: date, fim: date, simular_429: bool = True):
        self.pedidos = gerar_pedidos(inicio, fim)
        self.simular_429 = simular_429
        self.chamadas: list[tuple[str, dict]] = []

    def request(self, method, url, params=None, headers=None, timeout=None):
        assert method == "GET", "O projeto só lê dados do Bling."
        params = params or {}
        caminho = urlparse(url).path.split("/Api/v3/")[-1]
        self.chamadas.append((caminho, dict(params)))

        if caminho == "pedidos/vendas":
            if self.simular_429 and params.get("pagina") == 2:
                self.simular_429 = False  # devolve 429 só uma vez, para demonstrar o retry
                return _Resposta(429, {"error": {"type": "TOO_MANY_REQUESTS"}}, {"Retry-After": "1"})
            filtrados = [p for p in self.pedidos
                         if params["dataInicial"] <= p["data"] <= params["dataFinal"]]
            return _Resposta(200, {"data": self._pagina(filtrados, params)})
        if caminho == "canais-venda":
            canais = [{"id": c[0], "descricao": c[1], "tipo": "Api", "situacao": 1}
                      for c in CANAIS if c[0]]
            return _Resposta(200, {"data": self._pagina(canais, params)})
        if caminho.startswith("situacoes/"):
            sit = SITUACOES.get(int(caminho.split("/")[1]))
            return _Resposta(200, {"data": sit}) if sit else _Resposta(404, {"error": {"description": "Não encontrada"}})
        return _Resposta(404, {"error": {"description": "Recurso não simulado"}})

    @staticmethod
    def _pagina(itens: list, params: dict) -> list:
        pagina, limite = int(params.get("pagina", 1)), int(params.get("limite", 100))
        return itens[(pagina - 1) * limite: pagina * limite]


class DemoTokenManager:
    """Token fixo: no modo demo não há OAuth nem .env."""

    def get_access_token(self) -> str:
        return "token-demo"

    def refresh(self):
        return None
