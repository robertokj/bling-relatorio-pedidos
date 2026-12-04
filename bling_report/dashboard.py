"""Dashboard web: um único arquivo .html que abre direto no navegador.

Os pedidos já consolidados vão embutidos como JSON dentro da página, então o
arquivo funciona sem servidor e sem internet (só a fonte vem do Google Fonts,
com fonte do sistema como alternativa). Nenhum dado pessoal de cliente entra
no arquivo: nem nome, nem CPF/CNPJ.
"""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path

import pandas as pd

from bling_report.transform import CATEGORIAS, ordem_canais

TEMPLATE = Path(__file__).parent / "templates" / "dashboard.html"
MARCADOR = "__DADOS_JSON__"
MAX_CORES = 8  # paleta categórica validada; acima disso os menores viram "Outros canais"
OUTROS_CANAIS = "Outros canais"


def montar_payload(df: pd.DataFrame, inicio: date, fim: date,
                   incluir_cancelados: bool = False, demo: bool = False) -> dict:
    canais = ordem_canais(df, incluir_cancelados)
    if len(canais) > MAX_CORES:
        canais = canais[: MAX_CORES - 1] + [OUTROS_CANAIS]
    indice = {nome: i for i, nome in enumerate(canais)}
    outros = indice.get(OUTROS_CANAIS)

    pedidos = [
        [
            int(p.numero) if pd.notna(p.numero) else 0,
            str(p.numero_loja or ""),
            p.data.isoformat() if pd.notna(p.data) else inicio.isoformat(),
            indice.get(p.canal, outros if outros is not None else 0),
            str(p.situacao),
            CATEGORIAS.index(p.categoria),
            round(float(p.total), 2),
        ]
        for p in df.itertuples(index=False)
    ]
    return {
        "inicio": inicio.isoformat(),
        "fim": fim.isoformat(),
        "gerado": f"{datetime.now():%d/%m/%Y às %H:%M}",
        "demo": demo,
        "incluirCancelados": incluir_cancelados,
        "canais": canais,
        "pedidos": pedidos,
    }


def gerar_dashboard(df: pd.DataFrame, caminho: Path, inicio: date, fim: date,
                    incluir_cancelados: bool = False, demo: bool = False) -> Path:
    payload = montar_payload(df, inicio, fim, incluir_cancelados, demo)
    # "</" escapado impede que um texto vindo da API feche a tag <script> (injeção de HTML).
    dados = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    html = TEMPLATE.read_text(encoding="utf-8")
    if html.count(MARCADOR) != 1:
        raise RuntimeError("Template do dashboard sem o marcador de dados.")
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(html.replace(MARCADOR, dados), encoding="utf-8")
    return caminho
