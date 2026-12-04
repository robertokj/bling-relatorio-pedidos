"""Extração de pedidos de venda, canais e situações da API v3 do Bling."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date

from bling_report.client import BlingAPIError, BlingClient
from bling_report.config import LIMITE_POR_PAGINA

log = logging.getLogger(__name__)

# Situações padrão do módulo de vendas do Bling. Usadas quando a consulta de
# nomes falha. Situações personalizadas herdam de uma destas (campo idHerdado).
SITUACOES_PADRAO = {
    6: "Em aberto",
    9: "Atendido",
    12: "Cancelado",
    15: "Em andamento",
    18: "Venda agenciada",
    21: "Em digitação",
    24: "Verificado",
}


@dataclass
class ResultadoExtracao:
    pedidos: list[dict]
    canais: dict[int, str]
    situacoes: dict[int, dict]
    duplicados_removidos: int = 0
    avisos: list[str] = field(default_factory=list)


def extrair_pedidos(client: BlingClient, inicio: date, fim: date) -> tuple[list[dict], int]:
    """Busca todos os pedidos do período, página por página, sem duplicados."""
    params = {"dataInicial": inicio.isoformat(), "dataFinal": fim.isoformat()}
    vistos: dict[int, dict] = {}
    duplicados = 0
    for pedido in client.paginar("pedidos/vendas", params, limite=LIMITE_POR_PAGINA):
        if pedido["id"] in vistos:
            duplicados += 1  # pode ocorrer se um pedido mudar durante a paginação
            continue
        vistos[pedido["id"]] = pedido
    return list(vistos.values()), duplicados


def carregar_canais(client: BlingClient, avisos: list[str]) -> dict[int, str]:
    """Mapeia o id da loja (canal de venda) para o nome cadastrado no Bling."""
    try:
        return {c["id"]: c.get("descricao") or f"Canal {c['id']}" for c in client.paginar("canais-venda", {})}
    except BlingAPIError as exc:
        msg = f"Não foi possível ler os canais de venda ({exc}). Usando 'Canal <id>'."
        log.error(msg)
        avisos.append(msg)
        return {}


def carregar_situacoes(client: BlingClient, ids: set[int], avisos: list[str]) -> dict[int, dict]:
    """Busca nome e situação herdada de cada situação presente nos pedidos."""
    situacoes: dict[int, dict] = {}
    for id_situacao in sorted(ids):
        try:
            dados = client.get(f"situacoes/{id_situacao}").get("data", {})
            situacoes[id_situacao] = {
                "nome": dados.get("nome") or SITUACOES_PADRAO.get(id_situacao, f"Situação {id_situacao}"),
                "id_herdado": dados.get("idHerdado") or 0,
            }
        except BlingAPIError as exc:
            msg = f"Situação {id_situacao} não consultada ({exc}). Usando nome padrão."
            log.error(msg)
            avisos.append(msg)
            situacoes[id_situacao] = {
                "nome": SITUACOES_PADRAO.get(id_situacao, f"Situação {id_situacao}"),
                "id_herdado": 0,
            }
    return situacoes


def extrair_tudo(client: BlingClient, inicio: date, fim: date) -> ResultadoExtracao:
    avisos: list[str] = []
    pedidos, duplicados = extrair_pedidos(client, inicio, fim)
    log.info("Pedidos lidos: %d (duplicados removidos: %d).", len(pedidos), duplicados)
    canais = carregar_canais(client, avisos)
    ids_situacao = {p.get("situacao", {}).get("id") for p in pedidos} - {None}
    situacoes = carregar_situacoes(client, ids_situacao, avisos)
    return ResultadoExtracao(pedidos, canais, situacoes, duplicados, avisos)
