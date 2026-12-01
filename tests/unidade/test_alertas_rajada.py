"""Rajada (C2): linha de base → zona franca → reavaliação diária → janela de 15 min com 10 individuais."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from painel.alertas import rajada

T = datetime(2026, 12, 1, 13, 7, 30, tzinfo=UTC)


def _cl(**kw):
    base = {
        "linha_de_base": False,
        "trilha": "nacional",
        "gatilho": "classificacao",
        "data_referencia": None,
        "ocorrido_em": T,
        "individuais_na_janela": 0,
    }
    base.update(kw)
    return rajada.classificar(**base)


def test_janela_fixa_de_15_min():
    assert rajada.inicio_janela(T) == datetime(2026, 12, 1, 13, 0, tzinfo=UTC)
    assert rajada.inicio_janela(datetime(2026, 12, 1, 13, 15, tzinfo=UTC)) == datetime(2026, 12, 1, 13, 15, tzinfo=UTC)


def test_linha_de_base_sem_alerta_mesmo_na_zona_franca():
    assert _cl(linha_de_base=True, trilha="zona_franca").modo == "sem_alerta"


def test_zona_franca_sempre_individual():
    c = _cl(trilha="zona_franca", individuais_na_janela=50, gatilho="reavaliacao_diaria")
    assert c.modo == "individual"


def test_reavaliacao_diaria_agrupa_por_dia_e_data():
    a = _cl(gatilho="reavaliacao_diaria", data_referencia=date(2026, 12, 31))
    b = _cl(gatilho="reavaliacao_diaria", data_referencia=date(2026, 12, 31), ocorrido_em=T + timedelta(hours=2))
    c = _cl(gatilho="reavaliacao_diaria", data_referencia=date(2027, 1, 1))
    assert a.modo == "reavaliacao" and a.chave_grupo == b.chave_grupo == "reavaliacao:2026-12-01:2026-12-31"
    assert c.chave_grupo != a.chave_grupo


def test_dez_individuais_e_o_resto_agrupado():
    assert _cl(individuais_na_janela=9).modo == "individual"
    c = _cl(individuais_na_janela=10)
    assert c.modo == "rajada" and c.chave_grupo == "rajada:2026-12-01T13:00:00+00:00"
    assert not rajada.janela_fechada(c, T)
    assert rajada.janela_fechada(c, datetime(2026, 12, 1, 13, 15, tzinfo=UTC))
    assert rajada.janela_fechada(_cl(), T)  # individual não espera
