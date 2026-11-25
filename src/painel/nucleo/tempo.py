"""Relógio injetável e conversões de fuso.

Armazenamento sempre em UTC (`timestamptz`). Interface, "hoje" e janelas de agendamento em
America/Sao_Paulo (constituição 1.2, Princípio 9).
"""

from __future__ import annotations

import threading
from datetime import UTC, date, datetime, time, timedelta
from typing import Protocol
from zoneinfo import ZoneInfo

FUSO_LOCAL = ZoneInfo("America/Sao_Paulo")


class Relogio(Protocol):
    def agora(self) -> datetime: ...


class RelogioSistema:
    def agora(self) -> datetime:
        return datetime.now(UTC)


class RelogioFalso:
    """Relógio controlado pelos testes. Sempre devolve datetime com fuso UTC."""

    def __init__(self, inicio: datetime) -> None:
        if inicio.tzinfo is None:
            raise ValueError("RelogioFalso exige datetime com fuso")
        self._agora = inicio.astimezone(UTC)
        self._trava = threading.Lock()

    def agora(self) -> datetime:
        with self._trava:
            return self._agora

    def avancar(self, delta: timedelta) -> None:
        with self._trava:
            self._agora += delta

    def definir(self, momento: datetime) -> None:
        with self._trava:
            self._agora = momento.astimezone(UTC)


def para_local(momento: datetime) -> datetime:
    if momento.tzinfo is None:
        raise ValueError("datetime sem fuso; o painel só trabalha com datetime com fuso")
    return momento.astimezone(FUSO_LOCAL)


def hoje_local(relogio: Relogio) -> date:
    return para_local(relogio.agora()).date()


def hoje_local_de(momento: datetime) -> date:
    return para_local(momento).date()


def local_para_utc(dia: date, hora: time) -> datetime:
    return datetime.combine(dia, hora, tzinfo=FUSO_LOCAL).astimezone(UTC)


def formatar(momento: datetime | None) -> str:
    """`dd/mm/aaaa hh:mm` no horário de São Paulo."""
    if momento is None:
        return "—"
    return para_local(momento).strftime("%d/%m/%Y %H:%M")


def formatar_data(dia: date | None) -> str:
    if dia is None:
        return "—"
    return dia.strftime("%d/%m/%Y")
