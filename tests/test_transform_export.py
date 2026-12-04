from datetime import date

from openpyxl import load_workbook

from bling_report.client import BlingClient
from bling_report.demo import DemoTokenManager, FakeBlingSession
from bling_report.export import ABA_PEDIDOS, ABA_RESUMO, exportar_xlsx
from bling_report.extract import ResultadoExtracao, extrair_tudo
from bling_report.transform import (CANAL_SEM_LOJA, categorizar_situacao, montar_dataframe,
                                    resumo_por_canal, resumo_por_situacao)


def pedido(id_, total, canal, situacao, data="2026-11-24"):
    return {"id": id_, "numero": id_, "data": data, "total": total, "totalProdutos": total,
            "loja": {"id": canal}, "situacao": {"id": situacao}, "contato": {"nome": "Cliente Teste"}}


def resultado_basico():
    pedidos = [
        pedido(1, 100.0, 10, 9),
        pedido(2, 300.0, 10, 9),
        pedido(3, 500.0, 10, 12),   # cancelado: fora do faturamento
        pedido(4, 50.0, 20, 6),
        pedido(5, 80.0, 0, 777),    # sem canal, situação personalizada herdando "Atendido"
    ]
    situacoes = {9: {"nome": "Atendido", "id_herdado": 0}, 12: {"nome": "Cancelado", "id_herdado": 0},
                 6: {"nome": "Em aberto", "id_herdado": 0}, 777: {"nome": "Coletado", "id_herdado": 9}}
    return ResultadoExtracao(pedidos, {10: "Mercado Livre", 20: "Shopee"}, situacoes)


def test_resumo_por_canal_exclui_cancelados_do_faturamento():
    df = montar_dataframe(resultado_basico())
    r = resumo_por_canal(df)
    ml = r.loc["Mercado Livre"]
    assert ml["pedidos"] == 3
    assert ml["cancelados"] == 1
    assert ml["faturamento_bruto"] == 400.0
    assert ml["ticket_medio"] == 200.0
    assert r["participacao"].sum() == 1.0
    assert r.index[0] == "Mercado Livre"  # ordenado por faturamento


def test_opcao_incluir_cancelados():
    df = montar_dataframe(resultado_basico())
    assert resumo_por_canal(df, incluir_cancelados=True).loc["Mercado Livre", "faturamento_bruto"] == 900.0


def test_categoria_usa_situacao_herdada_e_nome():
    assert categorizar_situacao(777, {"nome": "Coletado", "id_herdado": 9}) == "Atendido"
    assert categorizar_situacao(888, {"nome": "Cancelado pelo comprador", "id_herdado": 0}) == "Cancelado"
    assert categorizar_situacao(15, {"nome": "Em andamento"}) == "Outras"


def test_pedido_sem_loja_vira_venda_direta():
    df = montar_dataframe(resultado_basico())
    assert CANAL_SEM_LOJA in set(df["canal"])
    por_sit = resumo_por_situacao(df)
    assert por_sit.loc[CANAL_SEM_LOJA, "Atendido"] == 1
    assert por_sit.values.sum() == 5


def test_exporta_duas_abas_com_nomes_exatos(tmp_path):
    df = montar_dataframe(resultado_basico())
    arquivo = exportar_xlsx(df, tmp_path / "r.xlsx", date(2026, 11, 24), date(2026, 11, 24))
    wb = load_workbook(arquivo)
    assert wb.sheetnames == [ABA_RESUMO, ABA_PEDIDOS]
    assert wb[ABA_PEDIDOS].max_row == 6  # cabeçalho + 5 pedidos
    assert "CPF" not in str([c.value for c in wb[ABA_PEDIDOS][1]])  # dados pessoais não exportados


def test_pipeline_demo_completo(tmp_path):
    inicio, fim = date(2026, 11, 24), date(2026, 11, 30)
    sessao = FakeBlingSession(inicio, fim)
    client = BlingClient(DemoTokenManager(), sessao, sleep=lambda s: None)
    resultado = extrair_tudo(client, inicio, fim)
    assert len(resultado.pedidos) == len(sessao.pedidos)
    assert client.stats.tentativas_429 == 1
    df = montar_dataframe(resultado)
    assert df["data"].min() >= inicio and df["data"].max() <= fim
    exportar_xlsx(df, tmp_path / "demo.xlsx", inicio, fim, demo=True)


def test_dashboard_html_embute_dados_sem_dados_pessoais(tmp_path):
    import json
    import re

    from bling_report.dashboard import gerar_dashboard

    res = resultado_basico()
    res.pedidos[0]["numeroLoja"] = "</script><script>alert(1)</script>"
    df = montar_dataframe(res)
    arquivo = gerar_dashboard(df, tmp_path / "d.html", date(2026, 11, 24), date(2026, 11, 24))
    html = arquivo.read_text(encoding="utf-8")
    bruto = re.search(r'<script id="dados" type="application/json">(.*?)</script>', html, re.S).group(1)
    dados = json.loads(bruto)
    assert len(dados["pedidos"]) == 5
    assert dados["canais"][0] == "Mercado Livre"
    assert "Cliente Teste" not in html  # nome do cliente não vai para o dashboard
    assert "</script><script>alert" not in html  # texto da API não fecha a tag
    assert "__DADOS_JSON__" not in html
