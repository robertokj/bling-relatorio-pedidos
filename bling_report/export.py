"""Exportação para Excel (.xlsx) com duas abas: Resumo e Pedidos detalhados.

A aba Resumo usa fórmulas (CONT.SES / SOMASES) sobre a aba de pedidos. Assim os
números batem sempre com os dados detalhados e se recalculam se alguém filtrar,
corrigir ou alternar a regra de cancelados direto no Excel.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from bling_report.transform import CATEGORIAS, ordem_canais

ABA_RESUMO = "Resumo"
ABA_PEDIDOS = "Pedidos detalhados"
REF = f"'{ABA_PEDIDOS}'"

FONTE = "Arial"
AZUL = "1F3A5F"
CINZA = "6B7280"
FUNDO_CAB = PatternFill("solid", fgColor=AZUL)
FUNDO_TOTAL = PatternFill("solid", fgColor="E8EEF5")
FUNDO_KPI = PatternFill("solid", fgColor="F3F6FA")
FUNDO_ENTRADA = PatternFill("solid", fgColor="FFF2CC")
LINHA = Side(style="thin", color="D0D7E2")
BORDA = Border(top=LINHA, bottom=LINHA, left=LINHA, right=LINHA)

FMT_MOEDA = '"R$" #,##0.00'
FMT_INT = "#,##0"
FMT_PCT = "0.0%"
FMT_DATA = "DD/MM/YYYY"

# Colunas da aba de pedidos (letra, cabeçalho, largura, formato)
COLS_PEDIDOS = [
    ("A", "ID Bling", 14, "0"),
    ("B", "Número", 10, "0"),
    ("C", "Nº do pedido na loja", 22, "@"),
    ("D", "Data", 12, FMT_DATA),
    ("E", "Canal", 30, None),
    ("F", "Situação no Bling", 24, None),
    ("G", "Categoria da situação", 20, None),
    ("H", "Cliente", 28, None),
    ("I", "Total produtos (R$)", 18, FMT_MOEDA),
    ("J", "Total do pedido (R$)", 18, FMT_MOEDA),
    ("K", "Entra no faturamento?", 20, None),
]

CELULA_PARAMETRO = "B9"  # "Incluir cancelados no faturamento?" na aba Resumo


def _f(bold=False, size=10, color="000000", italic=False):
    return Font(name=FONTE, bold=bold, size=size, color=color, italic=italic)


def _cabecalho(ws, linha: int, titulos: list[str], col_inicio: int = 1) -> None:
    for i, titulo in enumerate(titulos):
        c = ws.cell(row=linha, column=col_inicio + i, value=titulo)
        c.font = _f(bold=True, color="FFFFFF")
        c.fill = FUNDO_CAB
        c.border = BORDA
        c.alignment = Alignment(horizontal="center" if i else "left", vertical="center", wrap_text=True)
    ws.row_dimensions[linha].height = 30


def _celula(ws, linha, col, valor, fmt=None, bold=False, fill=None):
    c = ws.cell(row=linha, column=col, value=valor)
    c.font = _f(bold=bold)
    c.border = BORDA
    if fmt:
        c.number_format = fmt
    if fill:
        c.fill = fill
    return c


def _passo_eixo(maximo: float) -> float:
    """Intervalo 'redondo' para o eixo do gráfico, com cerca de 4 marcas."""
    if maximo <= 0:
        return 1
    bruto = maximo / 4
    potencia = 10 ** (len(str(int(bruto))) - 1)
    for fator in (1, 2, 2.5, 5, 10):
        if bruto <= fator * potencia:
            return fator * potencia
    return 10 * potencia


def _secao(ws, linha: int, titulo: str) -> None:
    ws.cell(row=linha, column=1, value=titulo).font = _f(bold=True, size=12, color=AZUL)


# ---------------------------------------------------------------------------
def _aba_pedidos(wb: Workbook, df: pd.DataFrame) -> int:
    ws = wb.create_sheet(ABA_PEDIDOS)
    _cabecalho(ws, 1, [c[1] for c in COLS_PEDIDOS])
    for letra, _, largura, _ in COLS_PEDIDOS:
        ws.column_dimensions[letra].width = largura

    for i, p in enumerate(df.itertuples(index=False), start=2):
        valores = [p.id, p.numero, str(p.numero_loja), p.data, p.canal, p.situacao,
                   p.categoria, p.cliente, p.total_produtos, p.total]
        for col, valor in enumerate(valores, start=1):
            c = ws.cell(row=i, column=col, value=valor)
            c.font = _f()
            fmt = COLS_PEDIDOS[col - 1][3]
            if fmt:
                c.number_format = fmt
        c = ws.cell(
            row=i, column=11,
            value=f'=IF(OR({ABA_RESUMO}!${CELULA_PARAMETRO[0]}${CELULA_PARAMETRO[1:]}="Sim",G{i}<>"Cancelado"),"Sim","Não")',
        )
        c.font = _f()
        c.alignment = Alignment(horizontal="center")

    ultima = max(len(df) + 1, 2)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:K{ultima}"
    ws.print_title_rows = "1:1"
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    return ultima


def _intervalo(col: str, ultima: int) -> str:
    return f"{REF}!${col}$2:${col}${ultima}"


def _aba_resumo(ws, df: pd.DataFrame, inicio: date, fim: date, ultima: int,
                incluir_cancelados: bool, demo: bool) -> None:
    canal, cat, total, fat, data_ = (
        _intervalo(c, ultima) for c in ("E", "G", "J", "K", "D"))
    canais = ordem_canais(df, incluir_cancelados)
    larguras = {"A": 40, "B": 19, "C": 19, "D": 19, "E": 21, "F": 17, "G": 16, "H": 16}
    for letra, largura in larguras.items():
        ws.column_dimensions[letra].width = largura
    for letra in "IJKLMNOP":
        ws.column_dimensions[letra].width = 12

    # Cabeçalho -------------------------------------------------------------
    ws["A1"] = "Relatório multicanal de pedidos"
    ws["A1"].font = _f(bold=True, size=16, color=AZUL)
    ws["A2"] = (f"Período: {inicio:%d/%m/%Y} a {fim:%d/%m/%Y}   |   Fonte: API v3 do Bling   |   "
                f"Gerado em {datetime.now():%d/%m/%Y %H:%M}")
    ws["A2"].font = _f(color=CINZA)
    if demo:
        ws["A3"] = "DADOS FICTÍCIOS gerados em modo demonstração. Nenhum dado real de empresa ou cliente."
        ws["A3"].font = _f(bold=True, color="B45309")

    # Indicadores -----------------------------------------------------------
    t0 = 13  # primeira linha de dados da tabela por canal
    tn = t0 + len(canais) - 1
    tt = tn + 1  # linha de total
    kpis = [
        ("Pedidos no período", f"=B{tt}", FMT_INT),
        ("Faturamento bruto", f"=E{tt}", FMT_MOEDA),
        ("Ticket médio", f"=F{tt}", FMT_MOEDA),
        ("Pedidos cancelados", f"=C{tt}", FMT_INT),
        ("Taxa de cancelamento", f"=IFERROR(C{tt}/B{tt},0)", FMT_PCT),
    ]
    for i, (rotulo, formula, fmt) in enumerate(kpis, start=1):
        r = ws.cell(row=5, column=i, value=rotulo)
        r.font = _f(color=CINZA, size=9)
        r.fill = FUNDO_KPI
        v = ws.cell(row=6, column=i, value=formula)
        v.font = _f(bold=True, size=13, color=AZUL)
        v.fill = FUNDO_KPI
        v.number_format = fmt
        v.alignment = r.alignment = Alignment(horizontal="left", indent=1)
    ws.row_dimensions[6].height = 24

    # Parâmetro editável ----------------------------------------------------
    ws["A9"] = "Incluir pedidos cancelados no faturamento?"
    ws["A9"].font = _f(bold=True)
    p = ws[CELULA_PARAMETRO]
    p.value = "Sim" if incluir_cancelados else "Não"
    p.font = _f(bold=True, color="0000FF")
    p.fill = FUNDO_ENTRADA
    p.border = BORDA
    p.alignment = Alignment(horizontal="center")
    dv = DataValidation(type="list", formula1='"Sim,Não"', allow_blank=False)
    ws.add_data_validation(dv)
    dv.add(CELULA_PARAMETRO)
    ws["C9"] = "Célula editável (Sim/Não). Todo o relatório se recalcula."
    ws["C9"].font = _f(italic=True, color=CINZA, size=9)

    # 1. Por canal -----------------------------------------------------------
    _secao(ws, 11, "1. Desempenho por canal")
    _cabecalho(ws, 12, ["Canal", "Pedidos", "Cancelados", "Pedidos faturados",
                        "Faturamento bruto (R$)", "Ticket médio (R$)", "% do faturamento"])
    for i, nome in enumerate(canais):
        r = t0 + i
        _celula(ws, r, 1, nome)
        _celula(ws, r, 2, f"=COUNTIFS({canal},$A{r})", FMT_INT)
        _celula(ws, r, 3, f'=COUNTIFS({canal},$A{r},{cat},"Cancelado")', FMT_INT)
        _celula(ws, r, 4, f'=COUNTIFS({canal},$A{r},{fat},"Sim")', FMT_INT)
        _celula(ws, r, 5, f'=SUMIFS({total},{canal},$A{r},{fat},"Sim")', FMT_MOEDA)
        _celula(ws, r, 6, f"=IFERROR(E{r}/D{r},0)", FMT_MOEDA)
        _celula(ws, r, 7, f"=IFERROR(E{r}/$E${tt},0)", FMT_PCT)
    _celula(ws, tt, 1, "Total", bold=True, fill=FUNDO_TOTAL)
    for col, fmt in zip("BCDE", (FMT_INT, FMT_INT, FMT_INT, FMT_MOEDA)):
        _celula(ws, tt, " BCDE".index(col) + 1, f"=SUM({col}{t0}:{col}{tn})", fmt, True, FUNDO_TOTAL)
    _celula(ws, tt, 6, f"=IFERROR(E{tt}/D{tt},0)", FMT_MOEDA, True, FUNDO_TOTAL)
    _celula(ws, tt, 7, f"=SUM(G{t0}:G{tn})", FMT_PCT, True, FUNDO_TOTAL)

    if canais:
        base = df if incluir_cancelados else df[df["categoria"] != "Cancelado"]
        resumo_max = float(base.groupby("canal")["total"].sum().max() or 0)
        grafico = BarChart()
        grafico.type = "bar"
        grafico.title = "Faturamento bruto por canal (R$)"
        grafico.style = 10
        grafico.add_data(Reference(ws, min_col=5, min_row=t0, max_row=tn), titles_from_data=False)
        grafico.set_categories(Reference(ws, min_col=1, min_row=t0, max_row=tn))
        grafico.legend = None
        grafico.roundedCorners = False
        grafico.x_axis.delete = False
        grafico.y_axis.delete = False
        grafico.x_axis.scaling.orientation = "maxMin"  # maior canal no topo
        grafico.y_axis.numFmt = '#,##0'
        grafico.y_axis.majorUnit = _passo_eixo(resumo_max)
        grafico.y_axis.majorGridlines = None
        grafico.series[0].graphicalProperties.solidFill = AZUL
        grafico.title.overlay = False
        grafico.height, grafico.width = 7.5, 15
        ws.add_chart(grafico, "I11")

    # 2. Por situação --------------------------------------------------------
    s_cab = tt + 3
    _secao(ws, s_cab - 1, "2. Pedidos por situação")
    _cabecalho(ws, s_cab, ["Canal", *CATEGORIAS, "Total"])
    s0 = s_cab + 1
    for i, nome in enumerate(canais):
        r = s0 + i
        _celula(ws, r, 1, nome)
        for j, _ in enumerate(CATEGORIAS):
            letra = get_column_letter(2 + j)
            _celula(ws, r, 2 + j, f"=COUNTIFS({canal},$A{r},{cat},{letra}${s_cab})", FMT_INT)
        _celula(ws, r, 6, f"=SUM(B{r}:E{r})", FMT_INT)
    sn = s0 + len(canais) - 1
    st = sn + 1
    _celula(ws, st, 1, "Total", bold=True, fill=FUNDO_TOTAL)
    _celula(ws, st + 1, 1, "% do total de pedidos", bold=True, fill=FUNDO_TOTAL)
    for col in range(2, 7):
        letra = get_column_letter(col)
        _celula(ws, st, col, f"=SUM({letra}{s0}:{letra}{sn})", FMT_INT, True, FUNDO_TOTAL)
        _celula(ws, st + 1, col, f"=IFERROR({letra}{st}/$F${st},0)", FMT_PCT, True, FUNDO_TOTAL)
    outras = sorted(df.loc[df["categoria"] == "Outras", "situacao"].unique())
    nota = ("Outras = " + ", ".join(outras)) if outras else "Outras = nenhuma situação fora das três principais."
    ws.cell(row=st + 2, column=1, value=nota + ". Situações personalizadas seguem a situação da qual herdam.").font = \
        _f(italic=True, color=CINZA, size=9)

    # 3. Por dia e canal -----------------------------------------------------
    d_cab = st + 5
    _secao(ws, d_cab - 1, "3. Faturamento bruto por dia e canal (R$)")
    _cabecalho(ws, d_cab, ["Data", *canais, "Total"])
    dias = [inicio + timedelta(days=n) for n in range((fim - inicio).days + 1)]
    d0 = d_cab + 1
    col_total = 2 + len(canais)
    for i, dia in enumerate(dias):
        r = d0 + i
        _celula(ws, r, 1, dia, FMT_DATA).alignment = Alignment(horizontal="left")
        for j in range(len(canais)):
            letra = get_column_letter(2 + j)
            _celula(ws, r, 2 + j,
                    f'=SUMIFS({total},{data_},$A{r},{canal},{letra}${d_cab},{fat},"Sim")', FMT_MOEDA)
        ultima_col = get_column_letter(col_total - 1)
        _celula(ws, r, col_total, f"=SUM(B{r}:{ultima_col}{r})" if canais else 0, FMT_MOEDA, True)
    dn = d0 + len(dias) - 1
    _celula(ws, dn + 1, 1, "Total", bold=True, fill=FUNDO_TOTAL)
    for col in range(2, col_total + 1):
        letra = get_column_letter(col)
        _celula(ws, dn + 1, col, f"=SUM({letra}{d0}:{letra}{dn})", FMT_MOEDA, True, FUNDO_TOTAL)

    # Notas -----------------------------------------------------------------
    n0 = dn + 3
    _secao(ws, n0, "Como os números são calculados")
    notas = [
        "Faturamento bruto: soma do valor total dos pedidos (produtos + frete + outras despesas - descontos). "
        "Não desconta taxas e comissões dos marketplaces.",
        "Pedidos cancelados ficam fora do faturamento e do ticket médio, salvo se a célula B9 estiver em \"Sim\".",
        "Ticket médio: faturamento bruto dividido pelos pedidos faturados do canal.",
        "Período filtrado pela data do pedido. Valores conferem com a aba \"Pedidos detalhados\".",
    ]
    for i, texto in enumerate(notas, start=1):
        ws.cell(row=n0 + i, column=1, value=f"• {texto}").font = _f(color=CINZA, size=9)

    ws.sheet_view.showGridLines = False
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True


def exportar_xlsx(df: pd.DataFrame, caminho: Path, inicio: date, fim: date,
                  incluir_cancelados: bool = False, demo: bool = False) -> Path:
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    resumo = wb.active
    resumo.title = ABA_RESUMO
    ultima = _aba_pedidos(wb, df)
    _aba_resumo(resumo, df, inicio, fim, ultima, incluir_cancelados, demo)
    wb.calculation.fullCalcOnLoad = True  # Excel recalcula tudo ao abrir
    wb.save(caminho)
    return caminho
