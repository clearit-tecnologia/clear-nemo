"""Calendário de dias úteis (D001-16): fins de semana, feriados nacionais e pontos facultativos federais.

Usado no "silêncio da fonte" e no DOU (edição ausente em dia útil). Os pontos facultativos (Carnaval,
Corpus Christi) contam como dia não útil: deixa o silêncio mais tolerante, nunca gera alarme falso.
Feriados extras (estaduais, municipais, pontos facultativos decretados) vêm por parâmetro.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from functools import lru_cache

from painel.nucleo.tempo import FUSO_LOCAL, para_local

_FIXOS = [(1, 1), (4, 21), (5, 1), (9, 7), (10, 12), (11, 2), (11, 15), (11, 20), (12, 25)]


def pascoa(ano: int) -> date:
    """Domingo de Páscoa (algoritmo de Meeus/Jones/Butcher)."""
    a, b, c = ano % 19, ano // 100, ano % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    m = (32 + 2 * e + 2 * i - h - k) % 7
    n = (a + 11 * h + 22 * m) // 451
    mes = (h + m - 7 * n + 114) // 31
    dia = (h + m - 7 * n + 114) % 31 + 1
    return date(ano, mes, dia)


@lru_cache(maxsize=64)
def feriados_nacionais(ano: int) -> frozenset[date]:
    p = pascoa(ano)
    moveis = {p - timedelta(days=48), p - timedelta(days=47), p - timedelta(days=2), p + timedelta(days=60)}
    return frozenset({date(ano, m, d) for m, d in _FIXOS} | moveis)


def dia_util(d: date, extras: frozenset[date] | set[date] = frozenset()) -> bool:
    return d.weekday() < 5 and d not in feriados_nacionais(d.year) and d not in extras


def tempo_util(inicio: datetime, fim: datetime, extras: frozenset[date] | set[date] = frozenset()) -> timedelta:
    """Tempo decorrido entre dois instantes contando só os dias úteis (no fuso de São Paulo)."""
    if fim <= inicio:
        return timedelta(0)
    a, b = para_local(inicio), para_local(fim)
    total = timedelta(0)
    dia = a.date()
    while dia <= b.date():
        ini_dia = datetime.combine(dia, time(0), tzinfo=FUSO_LOCAL)
        fim_dia = ini_dia + timedelta(days=1)
        if dia_util(dia, extras):
            total += min(fim_dia, b) - max(ini_dia, a)
        dia += timedelta(days=1)
    return total
