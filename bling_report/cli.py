"""Linha de comando.

    python -m bling_report auth                              # autoriza o app (uma vez)
    python -m bling_report relatorio --inicio 2026-11-24 --fim 2026-11-30
    python -m bling_report relatorio --ultima-semana         # segunda a domingo anteriores
    python -m bling_report relatorio --ultima-semana --demo  # dados fictícios, sem credenciais
    python -m bling_report relatorio --ultima-semana --abrir # abre o dashboard no navegador
"""

from __future__ import annotations

import argparse
import logging
import time
import webbrowser
from datetime import date, datetime, timedelta
from pathlib import Path

from bling_report.auth import AuthError, EnvTokenStore, TokenManager, autorizar_interativo
from bling_report.client import BlingAPIError, BlingClient
from bling_report.config import ConfigError, carregar_settings
from bling_report.dashboard import gerar_dashboard
from bling_report.export import exportar_xlsx
from bling_report.extract import extrair_tudo
from bling_report.logging_setup import configurar_log
from bling_report.transform import montar_dataframe, resumo_por_canal

log = logging.getLogger("bling_report")


def _data(texto: str) -> date:
    for formato in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(texto, formato).date()
        except ValueError:
            continue
    raise argparse.ArgumentTypeError(f"Data inválida: {texto!r}. Use AAAA-MM-DD ou DD/MM/AAAA.")


def _ultima_semana(hoje: date | None = None) -> tuple[date, date]:
    hoje = hoje or date.today()
    segunda_atual = hoje - timedelta(days=hoje.weekday())
    return segunda_atual - timedelta(days=7), segunda_atual - timedelta(days=1)


def _brl(valor: float) -> str:
    return f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="bling_report", description="Relatório multicanal de pedidos do Bling.")
    p.add_argument("--env", default=".env", help="Caminho do arquivo .env (padrão: .env)")
    sub = p.add_subparsers(dest="comando", required=True)

    a = sub.add_parser("auth", help="Autoriza o app no Bling e grava os tokens no .env")
    a.add_argument("--manual", action="store_true", help="Colar a URL de retorno em vez de usar servidor local")

    r = sub.add_parser("relatorio", help="Gera o relatório .xlsx de um período")
    r.add_argument("--inicio", type=_data, help="Data inicial (AAAA-MM-DD ou DD/MM/AAAA)")
    r.add_argument("--fim", type=_data, help="Data final (inclusiva)")
    r.add_argument("--ultima-semana", action="store_true", help="Usa a semana anterior (segunda a domingo)")
    r.add_argument("--saida", type=Path, help="Arquivo de saída (padrão: output/relatorio_pedidos_<inicio>_<fim>.xlsx)")
    r.add_argument("--demo", action="store_true", help="Usa uma API fictícia com dados de teste")
    r.add_argument("--sem-dashboard", action="store_true", help="Gera só o .xlsx, sem o dashboard .html")
    r.add_argument("--abrir", action="store_true", help="Abre o dashboard no navegador ao terminar")
    return p


def _periodo(args, parser) -> tuple[date, date]:
    if args.ultima_semana:
        return _ultima_semana()
    if not (args.inicio and args.fim):
        parser.error("informe --inicio e --fim, ou use --ultima-semana")
    if args.inicio > args.fim:
        parser.error("a data inicial é maior que a data final")
    return args.inicio, args.fim


def _montar_cliente(args, settings, inicio, fim) -> BlingClient:
    if args.demo:
        from bling_report.demo import DemoTokenManager, FakeBlingSession
        return BlingClient(DemoTokenManager(), FakeBlingSession(inicio, fim),
                           intervalo_minimo=settings.intervalo_minimo, max_tentativas=settings.max_tentativas)
    settings.exigir_credenciais()
    tokens = TokenManager(settings, EnvTokenStore(settings.env_path))
    return BlingClient(tokens, intervalo_minimo=settings.intervalo_minimo,
                       max_tentativas=settings.max_tentativas)


def _gerar_relatorio(args, parser) -> int:
    inicio, fim = _periodo(args, parser)
    arquivo_log = configurar_log()
    settings = carregar_settings(args.env)
    saida = args.saida or Path("output") / f"relatorio_pedidos_{inicio:%Y%m%d}_{fim:%Y%m%d}.xlsx"
    t0 = time.monotonic()
    log.info("Início | período %s a %s | modo %s", inicio, fim, "DEMO" if args.demo else "API")
    print(f"Buscando pedidos de {inicio:%d/%m/%Y} a {fim:%d/%m/%Y}{' (modo demo)' if args.demo else ''}...")

    client = None
    try:
        client = _montar_cliente(args, settings, inicio, fim)
        resultado = extrair_tudo(client, inicio, fim)
        df = montar_dataframe(resultado)
        exportar_xlsx(df, saida, inicio, fim, settings.incluir_cancelados, demo=args.demo)
        painel = None
        if not args.sem_dashboard:
            painel = gerar_dashboard(df, saida.with_suffix(".html"), inicio, fim,
                                     settings.incluir_cancelados, demo=args.demo)
    except (ConfigError, AuthError, BlingAPIError) as exc:
        log.error("Execução interrompida: %s", exc)
        log.error("Nenhum relatório foi gerado, para não entregar números incompletos.")
        print(f"\nERRO: {exc}\nDetalhes em {arquivo_log}")
        return 1
    finally:
        if client is not None:
            s = client.stats
            log.info("Requisições: %d | retries 429: %d | retries erro/5xx: %d | renovações de token: %d",
                     s.requisicoes, s.tentativas_429, s.tentativas_erro, s.renovacoes_token)

    resumo = resumo_por_canal(df, settings.incluir_cancelados)
    log.info("Pedidos lidos: %d | duplicados removidos: %d", len(df), resultado.duplicados_removidos)
    for canal, linha in resumo.iterrows():
        log.info("  %-30s pedidos=%d faturamento=%s", canal, int(linha["pedidos"]), _brl(linha["faturamento_bruto"]))
    for aviso in resultado.avisos:
        log.warning("Aviso: %s", aviso)
    log.info("Erros: %d | Arquivo: %s | Duração: %.1f s",
             len(client.stats.erros) + len(resultado.avisos), saida, time.monotonic() - t0)

    print(f"\n{len(df)} pedidos lidos em {client.stats.requisicoes} requisições.")
    print(f"{'Canal':<30}{'Pedidos':>9}{'Faturamento (R$)':>18}{'Ticket médio (R$)':>19}")
    for canal, linha in resumo.iterrows():
        print(f"{canal:<30}{int(linha['pedidos']):>9}{_brl(linha['faturamento_bruto']):>18}{_brl(linha['ticket_medio']):>19}")
    print(f"\nRelatório: {saida}")
    if painel:
        print(f"Dashboard: {painel}")
        log.info("Dashboard: %s", painel)
        if args.abrir:
            webbrowser.open(painel.resolve().as_uri())
    print(f"Log: {arquivo_log}")
    if resultado.avisos:
        print(f"Atenção: {len(resultado.avisos)} aviso(s) no log.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.comando == "auth":
        configurar_log()
        settings = carregar_settings(args.env)
        try:
            autorizar_interativo(TokenManager(settings, EnvTokenStore(settings.env_path)), manual=args.manual)
        except (ConfigError, AuthError) as exc:
            print(f"ERRO: {exc}")
            return 1
        return 0
    return _gerar_relatorio(args, parser)
