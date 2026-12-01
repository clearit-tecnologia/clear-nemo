"""Prazos das ações em dias úteis (D006-03, D006-12). Funções puras; "hoje" é sempre a data de São Paulo.

`situacao_prazo` classifica cada ação aberta para a tela e para a 009 (que é quem avisa):
- `atrasada`: prazo já passou; `escalar`: atrasada há mais de 2 dias úteis (vai à outra administradora);
- `vence_hoje`; `lembrete_d3`: vence em até 3 dias corridos (lembrete D-3, RF36); `no_prazo`: o resto.
Ação encerrada (concluída ou cancelada) não tem situação de prazo (None).
Os dias úteis seguem `nucleo.calendario` (fins de semana e feriados nacionais).
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, timedelta
from typing import Any, Literal

from painel.nucleo.calendario import dia_util

Situacao = Literal["no_prazo", "lembrete_d3", "vence_hoje", "atrasada", "escalar"]
ABERTOS = frozenset({"a_fazer", "em_andamento"})


def dias_uteis_entre(inicio: date, fim: date) -> int:
    """Dias úteis `d` com `inicio < d <= fim` (0 se `fim <= inicio`)."""
    n, d = 0, inicio
    while d < fim:
        d += timedelta(days=1)
        if dia_util(d):
            n += 1
    return n


def somar_dias_uteis(inicio: date, n: int) -> date:
    """`n` dias úteis depois (n > 0) ou antes (n < 0) de `inicio`."""
    passo = timedelta(days=1 if n >= 0 else -1)
    d, faltam = inicio, abs(n)
    while faltam:
        d += passo
        if dia_util(d):
            faltam -= 1
    return d


def _campo(acao: Any, nome: str) -> Any:
    return acao[nome] if isinstance(acao, Mapping) else getattr(acao, nome)


def situacao_prazo(
    acao: Any, hoje: date, *, lembrete_dias: int = 3, escalar_apos_dias_uteis: int = 2
) -> Situacao | None:
    """`acao`: dict ou objeto com `prazo` (date) e `status`."""
    if _campo(acao, "status") not in ABERTOS:
        return None
    prazo: date = _campo(acao, "prazo")
    if prazo < hoje:
        return "escalar" if dias_uteis_entre(prazo, hoje) > escalar_apos_dias_uteis else "atrasada"
    if prazo == hoje:
        return "vence_hoje"
    if (prazo - hoje).days <= lembrete_dias:
        return "lembrete_d3"
    return "no_prazo"


def prazo_juridico(
    hoje: date, vigencia: date | None, *, dias_uteis: int = 10, antes_da_vigencia_dias_uteis: int = 2
) -> date:
    """D006-12: `hoje` + 10 dias úteis ou 2 dias úteis antes da vigência, o que vier antes (nunca antes de hoje)."""
    padrao = somar_dias_uteis(hoje, dias_uteis)
    if vigencia is None:
        return padrao
    antes = somar_dias_uteis(vigencia, -antes_da_vigencia_dias_uteis)
    return max(hoje, min(padrao, antes))
