"""Consolidação por tabela de casos (plano 004 §7.5): limites 0, 30, 31, 90, 91, 365, 366 dias e data passada.

CA004-07, 13, 15, 16 e 20; D004-10, D004-11 e D004-12 (PRESUMIDO fis-d004-12: 31 a 365 dias exige estrutural).
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from painel.relevancia.datas import DataReferencia
from painel.relevancia.elevacao import EntradaConsolidacao, consolidar
from tests.unidade.test_relevancia_apoio import cfg

HOJE = date(2026, 12, 1)


def _entrada(base: str, dias: int | None, estrutural: bool = False, **kw) -> EntradaConsolidacao:
    data = None if dias is None else DataReferencia(HOJE + timedelta(days=dias), "vigencia", "Entra em vigor.", 1)
    return EntradaConsolidacao(base, data, estrutural, HOJE, **kw)


@pytest.mark.parametrize(
    ("base", "dias", "estrutural", "final", "motivos"),
    [
        ("media", None, False, "media", []),
        ("baixa", 0, False, "alta", ["vigencia_proxima"]),
        ("media", 30, False, "alta", ["vigencia_proxima"]),
        ("media", 31, False, "media", []),
        ("baixa", 31, False, "baixa", []),  # D004-12: sem estrutural, 31 a 365 não sobe
        ("baixa", 31, True, "alta", ["alteracao_vigencia_90d"]),
        ("media", 60, True, "alta", ["alteracao_vigencia_90d"]),  # CA004-13
        ("baixa", 90, True, "alta", ["alteracao_vigencia_90d"]),
        ("baixa", 91, True, "media", ["vigencia_365d"]),
        ("baixa", 91, False, "baixa", []),
        ("baixa", 200, True, "media", ["vigencia_365d"]),
        ("baixa", 200, False, "baixa", []),  # CA004-15 sob a D004-12
        ("baixa", 365, True, "media", ["vigencia_365d"]),
        ("baixa", 366, True, "baixa", []),
        ("baixa", -1, True, "baixa", []),  # D004-10: data passada não eleva
        ("media", 20, True, "alta", ["vigencia_proxima", "alteracao_vigencia_90d"]),  # CA004-07
        ("alta", 10, True, "alta", []),  # já é alta: nenhuma elevação a registrar
        ("media", 200, True, "media", []),  # já é média: a regra de 365 não sobe nada
    ],
)
def test_tabela_de_prazos(base, dias, estrutural, final, motivos):
    r = consolidar(_entrada(base, dias, estrutural), cfg())
    assert r.relevancia_final == final
    assert [m.codigo for m in r.motivos] == motivos
    assert r.sinalizacao is None
    assert r.dias == dias
    for m in r.motivos:
        assert m.data == HOJE + timedelta(days=dias) and m.trecho == "Entra em vigor." and m.pagina == 1


def test_sem_exigir_estrutural_365_volta_ao_texto_da_rn10():
    c = cfg().model_copy(update={"exigir_estrutural_365": False})
    assert consolidar(_entrada("baixa", 200), c).relevancia_final == "media"
    assert consolidar(_entrada("baixa", 90), c).relevancia_final == "baixa"  # 31–90 sem estrutural: nada


@pytest.mark.parametrize(
    ("dias", "estrutural", "regra"),
    [(0, False, "RN22"), (20, False, "RN22"), (30, True, "RN22"), (60, True, "RN10_90d"), (31, False, None),
     (200, True, None), (200, False, None), (-1, False, None)],
)  # fmt: skip
def test_nao_se_aplica_nunca_sobe_e_sinaliza(dias, estrutural, regra):  # CA004-16, CA004-20
    r = consolidar(_entrada("nao_se_aplica", dias, estrutural, motivo_descarte="exclusao:combustiveis"), cfg())
    assert r.relevancia_final == "nao_se_aplica"
    assert r.motivos == ()
    if regra is None:
        assert r.sinalizacao is None
    else:
        s = r.sinalizacao
        assert (s.regra, s.relevancia_indicada, s.dias) == (regra, "alta", dias)
        assert s.motivo_descarte == "exclusao:combustiveis" and s.trecho_data == "Entra em vigor."


def test_descarte_confirmado_para_a_mesma_data_nao_sinaliza_de_novo():  # CA004-18
    e = _entrada("nao_se_aplica", 20, data_descarte_confirmado=HOJE + timedelta(days=20))
    assert consolidar(e, cfg()).sinalizacao is None
    outra = _entrada("nao_se_aplica", 20, data_descarte_confirmado=HOJE + timedelta(days=25))
    assert consolidar(outra, cfg()).sinalizacao is not None


def test_monotonicidade_nao_rebaixa():  # D004-11
    r = consolidar(_entrada("media", -5, relevancia_anterior="alta"), cfg())
    assert r.relevancia_final == "alta" and r.motivos == ()


@pytest.mark.parametrize(("dias", "presumido"), [(30, False), (90, False), (91, True), (211, True), (365, True),
                                                 (366, False), (None, False)])  # fmt: skip
def test_selo_presumido_da_d004_12(dias, presumido):
    r = consolidar(_entrada("baixa", dias), cfg())
    assert r.presumidos == (("fis-d004-12",) if presumido else ())
