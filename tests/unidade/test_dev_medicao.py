"""Medição do dashboard (spec 008, T10; CA008-16): percentil, fração até 3 s, veredito e laço de medição."""

from __future__ import annotations

import pytest

from painel.dev import medicao


def test_percentil_pelo_posto_mais_proximo():
    amostras = [float(x) for x in range(1, 101)]  # 1..100
    assert medicao.percentil(amostras, 0.95) == 95.0
    assert medicao.percentil(amostras, 0.50) == 50.0
    assert medicao.percentil([0.3], 0.95) == 0.3
    assert medicao.percentil([5.0, 1.0, 3.0], 0.95) == 5.0  # ordena antes; o p95 é uma medição real
    with pytest.raises(ValueError):
        medicao.percentil([], 0.95)


def test_fracao_ate_o_limite_conta_o_proprio_limite():
    assert medicao.fracao_ate([1.0, 3.0, 3.01, 2.0], 3.0) == 0.75


def _resultado(servidor_atende: bool, carregamento: bool | None) -> medicao.Resultado:
    r = medicao.Resultado(url="http://x", vezes=5, medido_em="2026-12-16T00:00:00+00:00")
    r.servidor_atende, r.carregamento_atende = servidor_atende, carregamento
    return r


def test_veredito_do_ca008_16():
    assert _resultado(True, True).ca008_16 == "atende"
    assert _resultado(False, True).ca008_16 == "não atende"
    assert _resultado(True, False).ca008_16 == "não atende"
    # sem navegador nunca vira "atende": o CA é sobre o carregamento inicial
    assert _resultado(True, None).ca008_16 == "não medido (sem navegador)"
    assert _resultado(True, None).como_dict()["ca008_16"] == "não medido (sem navegador)"


class _Resposta:
    def __init__(self, status: int) -> None:
        self.status_code = status

    def read(self) -> bytes:
        return b""


class _Cliente:
    def __init__(self, status: int = 200) -> None:
        self.status = status
        self.pedidos: list[str] = []

    def get(self, rota: str) -> _Resposta:
        self.pedidos.append(rota)
        return _Resposta(self.status)


def test_medir_servidor_aquece_e_alterna_as_rotas():
    tiques = iter(float(x) for x in range(100))
    cliente = _Cliente()
    series = medicao.medir_servidor(cliente, 3, rotas=("/a", "/b"), relogio=lambda: next(tiques))
    assert cliente.pedidos == ["/a", "/b"] + ["/a", "/b"] * 3  # 1 aquecimento por rota, fora da conta
    assert [s.rota for s in series] == ["/a", "/b"]
    assert all(s.amostras_s == [1.0, 1.0, 1.0] for s in series)
    resumo = series[0].resumo()
    assert (resumo["n"], resumo["p95_s"], resumo["max_s"]) == (3, 1.0, 1.0)


def test_rota_com_erro_invalida_a_medicao():
    with pytest.raises(medicao.MedicaoRecusada, match="HTTP 500"):
        medicao.medir_servidor(_Cliente(500), 3, rotas=("/api/dashboard",))


def test_vezes_fora_do_intervalo():
    with pytest.raises(medicao.MedicaoRecusada, match="entre 5 e 1000"):
        medicao.medir("http://127.0.0.1:1", "ana", "x", vezes=2)


def test_texto_sem_navegador_explica_o_motivo():
    r = _resultado(True, None)
    r.servidor = [{"rota": "/api/dashboard", "p50_s": 0.1, "p95_s": 0.2, "max_s": 0.3}]
    r.navegador_motivo = "Playwright não instalado (chega com a 010-T12)"
    saida = medicao.texto(r)
    assert "p95 0.200 s" in saida and "Playwright não instalado" in saida
    assert saida.endswith("CA008-16: não medido (sem navegador)")
