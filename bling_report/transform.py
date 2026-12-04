"""Transformação: normaliza os pedidos e consolida por canal, data e situação.

Regras de negócio (documentadas no README e na aba Resumo):
- Faturamento bruto = soma do campo `total` dos pedidos (produtos + frete + outras
  despesas, menos descontos), sem descontar taxas de marketplace.
- Pedidos cancelados NÃO entram no faturamento nem no ticket médio, a menos que
  INCLUIR_CANCELADOS_NO_FATURAMENTO=true.
- Ticket médio = faturamento bruto / pedidos considerados no faturamento.
- Situação: cada pedido cai em uma categoria (Em aberto, Atendido, Cancelado ou
  Outras). Situações personalizadas usam a situação padrão da qual herdam.
"""

from __future__ import annotations

import unicodedata

import pandas as pd

from bling_report.extract import ResultadoExtracao

CATEGORIAS = ["Em aberto", "Atendido", "Cancelado", "Outras"]
_CATEGORIA_POR_ID = {6: "Em aberto", 9: "Atendido", 12: "Cancelado"}
CANAL_SEM_LOJA = "Venda direta (sem canal)"

COLUNAS = [
    "id", "numero", "numero_loja", "data", "canal_id", "canal",
    "situacao_id", "situacao", "categoria", "cliente", "total_produtos", "total",
]


def _normalizar(texto: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return sem_acento.lower().strip()


def categorizar_situacao(id_situacao: int, info: dict | None) -> str:
    if id_situacao in _CATEGORIA_POR_ID:
        return _CATEGORIA_POR_ID[id_situacao]
    info = info or {}
    herdado = info.get("id_herdado") or 0
    if herdado in _CATEGORIA_POR_ID:
        return _CATEGORIA_POR_ID[herdado]
    nome = _normalizar(info.get("nome", ""))
    if "cancel" in nome:
        return "Cancelado"
    if "atendid" in nome:
        return "Atendido"
    if "em aberto" in nome:
        return "Em aberto"
    return "Outras"


def nome_canal(id_loja: int | None, canais: dict[int, str]) -> str:
    if not id_loja:
        return CANAL_SEM_LOJA
    return canais.get(id_loja, f"Canal {id_loja}")


def montar_dataframe(resultado: ResultadoExtracao) -> pd.DataFrame:
    linhas = []
    for p in resultado.pedidos:
        sit_id = (p.get("situacao") or {}).get("id")
        info = resultado.situacoes.get(sit_id, {})
        loja_id = (p.get("loja") or {}).get("id") or 0
        linhas.append({
            "id": p["id"],
            "numero": p.get("numero"),
            "numero_loja": p.get("numeroLoja") or "",
            "data": p.get("data"),
            "canal_id": loja_id,
            "canal": nome_canal(loja_id, resultado.canais),
            "situacao_id": sit_id,
            "situacao": info.get("nome", f"Situação {sit_id}"),
            "categoria": categorizar_situacao(sit_id, info),
            # Somente o nome. CPF/CNPJ e demais dados pessoais não são exportados (LGPD).
            "cliente": (p.get("contato") or {}).get("nome", ""),
            "total_produtos": float(p.get("totalProdutos") or 0),
            "total": float(p.get("total") or 0),
        })
    df = pd.DataFrame(linhas, columns=COLUNAS)
    df["data"] = pd.to_datetime(df["data"], errors="coerce").dt.date
    return df.sort_values(["data", "numero"], kind="stable").reset_index(drop=True)


def _conta_no_faturamento(df: pd.DataFrame, incluir_cancelados: bool) -> pd.Series:
    return pd.Series(True, index=df.index) if incluir_cancelados else df["categoria"] != "Cancelado"


def ordem_canais(df: pd.DataFrame, incluir_cancelados: bool = False) -> list[str]:
    """Canais ordenados do maior para o menor faturamento."""
    base = df[_conta_no_faturamento(df, incluir_cancelados)]
    fat = base.groupby("canal")["total"].sum()
    todos = pd.Series(0.0, index=sorted(df["canal"].unique())).add(fat, fill_value=0)
    return list(todos.sort_values(ascending=False, kind="stable").index)


def resumo_por_canal(df: pd.DataFrame, incluir_cancelados: bool = False) -> pd.DataFrame:
    conta = _conta_no_faturamento(df, incluir_cancelados)
    tabela = pd.DataFrame({
        "pedidos": df.groupby("canal").size(),
        "cancelados": df[df["categoria"] == "Cancelado"].groupby("canal").size(),
        "pedidos_faturamento": df[conta].groupby("canal").size(),
        "faturamento_bruto": df[conta].groupby("canal")["total"].sum(),
    }).fillna(0)
    tabela = tabela.reindex(ordem_canais(df, incluir_cancelados))
    tabela[["pedidos", "cancelados", "pedidos_faturamento"]] = tabela[
        ["pedidos", "cancelados", "pedidos_faturamento"]].astype(int)
    tabela["ticket_medio"] = (
        tabela["faturamento_bruto"] / tabela["pedidos_faturamento"].replace(0, pd.NA)
    ).fillna(0).astype(float)
    total_fat = tabela["faturamento_bruto"].sum()
    tabela["participacao"] = tabela["faturamento_bruto"] / total_fat if total_fat else 0.0
    return tabela.round({"faturamento_bruto": 2, "ticket_medio": 2})


def resumo_por_situacao(df: pd.DataFrame) -> pd.DataFrame:
    """Quantidade de pedidos por canal (linhas) e categoria de situação (colunas)."""
    tabela = pd.crosstab(df["canal"], df["categoria"]).reindex(columns=CATEGORIAS, fill_value=0)
    return tabela.reindex(ordem_canais(df), fill_value=0)


def faturamento_por_dia(df: pd.DataFrame, incluir_cancelados: bool = False) -> pd.DataFrame:
    base = df[_conta_no_faturamento(df, incluir_cancelados)]
    tabela = base.pivot_table(index="data", columns="canal", values="total", aggfunc="sum", fill_value=0)
    return tabela.reindex(columns=ordem_canais(df, incluir_cancelados), fill_value=0)
