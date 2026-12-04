"""Log por execução: um arquivo em logs/ com pedidos lidos, tentativas e erros."""

from __future__ import annotations

import logging
import re
from datetime import datetime
from pathlib import Path

FORMATO = "%(asctime)s | %(levelname)-7s | %(name)s | %(message)s"


class _OcultarTokens(logging.Filter):
    """Garante que nenhum token apareça no log, mesmo por acidente."""

    PADRAO = re.compile(r"(Bearer\s+|access_token=|refresh_token=|code=)[^\s&\"']+", re.I)

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = self.PADRAO.sub(r"\1***", str(record.msg))
        return True


def configurar_log(pasta: str | Path = "logs") -> Path:
    pasta = Path(pasta)
    pasta.mkdir(parents=True, exist_ok=True)
    arquivo = pasta / f"execucao_{datetime.now():%Y%m%d_%H%M%S}.log"

    raiz = logging.getLogger()
    raiz.setLevel(logging.INFO)
    for h in list(raiz.handlers):
        raiz.removeHandler(h)

    filtro = _OcultarTokens()
    em_arquivo = logging.FileHandler(arquivo, encoding="utf-8")
    em_arquivo.setFormatter(logging.Formatter(FORMATO))
    em_arquivo.addFilter(filtro)
    no_terminal = logging.StreamHandler()
    no_terminal.setFormatter(logging.Formatter("%(levelname)s: %(message)s"))
    no_terminal.setLevel(logging.WARNING)
    no_terminal.addFilter(filtro)

    raiz.addHandler(em_arquivo)
    raiz.addHandler(no_terminal)
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    return arquivo
