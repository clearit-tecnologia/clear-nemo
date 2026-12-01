"""C4: operacionais da equipe ClearAI fora de 8h–20h em dia útil saem às 8h do próximo dia útil (São Paulo);
segurança e alertas do fiscal saem na hora. PRESUMIDO(c4-horario-clearai)."""

from __future__ import annotations

from datetime import date, datetime, time

import pytest

from painel.alertas.regras import momento_entrega
from painel.nucleo.tempo import local_para_utc


def _sp(dia: date, hora: int, minuto: int = 0) -> datetime:
    return local_para_utc(dia, time(hora, minuto))


@pytest.mark.parametrize(
    ("agora", "esperado"),
    [
        (_sp(date(2026, 12, 1), 10), _sp(date(2026, 12, 1), 10)),  # terça, horário comercial
        (_sp(date(2026, 12, 1), 7, 59), _sp(date(2026, 12, 1), 8)),  # antes das 8h: mesmo dia
        (_sp(date(2026, 12, 1), 20), _sp(date(2026, 12, 2), 8)),  # 20h já é fora
        (_sp(date(2026, 12, 1), 23), _sp(date(2026, 12, 2), 8)),
        (_sp(date(2026, 12, 5), 10), _sp(date(2026, 12, 7), 8)),  # sábado → segunda
        (_sp(date(2026, 12, 24), 21), _sp(date(2026, 12, 28), 8)),  # véspera de Natal à noite → segunda (25 feriado)
    ],
)
def test_operacional_clearai(agora, esperado):
    assert momento_entrega("equipe_clearai", "operacional", agora) == esperado


@pytest.mark.parametrize("agora", [_sp(date(2026, 12, 1), 23), _sp(date(2026, 12, 5), 3)])
def test_seguranca_e_fiscal_saem_na_hora(agora):
    assert momento_entrega("equipe_clearai", "seguranca", agora) == agora
    assert momento_entrega("fiscal", "operacional", agora) == agora
    assert momento_entrega("fiscal", "conteudo", agora) == agora
