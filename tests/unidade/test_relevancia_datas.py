"""Data de referência das regras de prazo (plano 004 §7.5; D004-04, 09, 10 e 14)."""

from __future__ import annotations

from datetime import date

import pytest

from painel.classificacao.regras import DataRegra
from painel.relevancia.datas import DataReferencia, data_referencia

HOJE = date(2026, 12, 1)


def _d(tipo: str, dia: date, trecho: str = "trecho") -> dict:
    return {"tipo_data": tipo, "data": dia, "trecho": trecho, "pagina": 1}


@pytest.mark.parametrize(
    ("datas", "tipo_item", "esperado"),
    [
        pytest.param([], "resolucao", None, id="sem_datas"),
        pytest.param([_d("vigencia", date(2027, 1, 1))], "resolucao", (date(2027, 1, 1), "vigencia"), id="vigencia"),
        pytest.param(
            [_d("vigencia", date(2027, 6, 1)), _d("vigencia", date(2027, 1, 1)), _d("vigencia", date(2026, 11, 1))],
            "resolucao",
            (date(2027, 1, 1), "vigencia"),
            id="futura_mais_proxima",
        ),
        pytest.param(
            [_d("vigencia", date(2026, 12, 1))],
            "resolucao",
            (date(2026, 12, 1), "vigencia"),
            id="hoje_conta_como_futura",
        ),
        pytest.param(
            [_d("vigencia", date(2026, 10, 1)), _d("vigencia", date(2026, 11, 30))],
            "resolucao",
            (date(2026, 11, 30), "vigencia"),
            id="so_passadas_devolve_a_mais_recente",
        ),
        pytest.param(
            [_d("homologacao", date(2026, 12, 10)), _d("prazo", date(2026, 12, 5))],
            "resolucao",
            None,
            id="homologacao_e_prazo_nao_contam",
        ),
        pytest.param(
            [
                _d("vigencia", date(2027, 1, 1)),
                _d("producao", date(2027, 2, 14)),
                _d("homologacao", date(2026, 12, 31)),
            ],
            "nota_tecnica",
            (date(2027, 2, 14), "producao"),
            id="nt_usa_producao",
        ),
        pytest.param(
            [_d("vigencia", date(2027, 1, 1)), _d("homologacao", date(2026, 12, 31))],
            "nota_tecnica",
            (date(2027, 1, 1), "vigencia"),
            id="nt_sem_producao_usa_vigencia",
        ),
        pytest.param([_d("producao", date(2027, 2, 14))], "resolucao", None, id="producao_so_vale_para_nt"),
    ],
)
def test_data_referencia(datas, tipo_item, esperado):
    r = data_referencia(datas, tipo_item, HOJE)
    if esperado is None:
        assert r is None
    else:
        assert (r.data, r.tipo_data) == esperado
        assert r.trecho == "trecho" and r.pagina == 1


def test_aceita_data_regra_da_002():
    r = data_referencia([DataRegra("vigencia", date(2027, 1, 1), "Entra em vigor em 1º de janeiro de 2027.", "x")],
                        "lei", HOJE)  # fmt: skip
    assert r == DataReferencia(date(2027, 1, 1), "vigencia", "Entra em vigor em 1º de janeiro de 2027.", None)
    assert r.dias_desde(HOJE) == 31
