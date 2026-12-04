from datetime import date

import pytest

from bling_report.cli import _data, _ultima_semana, main


def test_ultima_semana_vai_de_segunda_a_domingo():
    assert _ultima_semana(date(2026, 12, 4)) == (date(2026, 11, 23), date(2026, 11, 29))


def test_aceita_data_brasileira_e_iso():
    assert _data("30/11/2026") == _data("2026-11-30") == date(2026, 11, 30)


def test_rejeita_periodo_invertido():
    with pytest.raises(SystemExit):
        main(["relatorio", "--inicio", "2026-11-30", "--fim", "2026-11-01", "--demo"])
