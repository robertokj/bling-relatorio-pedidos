import pytest

from bling_report.client import BlingAPIError, BlingClient


class Resp:
    def __init__(self, status, corpo=None, headers=None):
        self.status_code = status
        self._corpo = corpo or {}
        self.headers = headers or {}

    def json(self):
        return self._corpo


class SessaoRoteirizada:
    """Devolve as respostas na ordem definida e registra as chamadas."""

    def __init__(self, respostas):
        self.respostas = list(respostas)
        self.chamadas = []

    def request(self, method, url, params=None, headers=None, timeout=None):
        self.chamadas.append({"method": method, "url": url, "params": params, "headers": headers})
        return self.respostas.pop(0)


class Tokens:
    def __init__(self):
        self.token = "t1"
        self.renovacoes = 0

    def get_access_token(self):
        return self.token

    def refresh(self):
        self.renovacoes += 1
        self.token = f"t{self.renovacoes + 1}"


def cliente(respostas, esperas=None, **kw):
    esperas = esperas if esperas is not None else []
    return BlingClient(Tokens(), SessaoRoteirizada(respostas), sleep=esperas.append,
                       clock=lambda: 0.0, **kw)


def test_paginacao_le_todas_as_paginas():
    paginas = [Resp(200, {"data": [{"id": i} for i in range(n * 100, n * 100 + 100)]}) for n in range(2)]
    paginas.append(Resp(200, {"data": [{"id": 999}]}))
    c = cliente(paginas)
    itens = list(c.paginar("pedidos/vendas", {"dataInicial": "2026-11-01"}))
    assert len(itens) == 201
    assert [ch["params"]["pagina"] for ch in c.session.chamadas] == [1, 2, 3]
    assert all(ch["params"]["limite"] == 100 for ch in c.session.chamadas)


def test_paginacao_para_em_pagina_vazia():
    c = cliente([Resp(200, {"data": [{"id": i} for i in range(100)]}), Resp(200, {"data": []})])
    assert len(list(c.paginar("pedidos/vendas", {}))) == 100


def test_429_respeita_retry_after_e_repete():
    esperas = []
    c = cliente([Resp(429, headers={"Retry-After": "3"}), Resp(200, {"data": []})], esperas)
    assert c.get("pedidos/vendas") == {"data": []}
    assert 3.0 in esperas
    assert c.stats.tentativas_429 == 1


def test_429_sem_retry_after_usa_espera_exponencial():
    esperas = []
    c = cliente([Resp(429), Resp(429), Resp(429), Resp(200, {"ok": 1})], esperas)
    c.get("x")
    assert [e for e in esperas if e >= 1] == [1, 2, 4]


def test_429_persistente_gera_erro_depois_do_limite():
    c = cliente([Resp(429)] * 4, max_tentativas=3)
    with pytest.raises(BlingAPIError) as erro:
        c.get("pedidos/vendas")
    assert erro.value.status == 429


def test_401_renova_token_uma_vez():
    c = cliente([Resp(401), Resp(200, {"ok": True})])
    assert c.get("pedidos/vendas") == {"ok": True}
    assert c.tokens.renovacoes == 1
    assert c.session.chamadas[1]["headers"]["Authorization"] == "Bearer t2"


def test_401_repetido_nao_entra_em_loop():
    c = cliente([Resp(401), Resp(401)])
    with pytest.raises(BlingAPIError):
        c.get("pedidos/vendas")
    assert c.tokens.renovacoes == 1


def test_erro_4xx_nao_repete():
    c = cliente([Resp(403, {"error": {"description": "Escopo não autorizado"}})])
    with pytest.raises(BlingAPIError, match="Escopo não autorizado"):
        c.get("canais-venda")
    assert len(c.session.chamadas) == 1


def test_intervalo_minimo_entre_chamadas():
    esperas, relogio = [], iter([0.0, 0.0, 0.1, 0.4])
    c = BlingClient(Tokens(), SessaoRoteirizada([Resp(200), Resp(200)]),
                    intervalo_minimo=0.4, sleep=esperas.append, clock=lambda: next(relogio))
    c.get("a")
    c.get("b")
    assert esperas == [pytest.approx(0.3)]


def test_cliente_so_usa_get():
    c = cliente([Resp(200)])
    c.get("pedidos/vendas")
    assert {ch["method"] for ch in c.session.chamadas} == {"GET"}
