from datetime import UTC, date, datetime, timedelta

from painel.nucleo import calendario


def test_feriados_moveis_2027():
    assert calendario.pascoa(2027) == date(2027, 3, 28)
    f = calendario.feriados_nacionais(2027)
    assert {date(2027, 2, 8), date(2027, 2, 9), date(2027, 3, 26), date(2027, 5, 27)} <= f  # Carnaval, 6ª Santa, Corpus
    assert date(2027, 11, 20) in f


def test_dia_util():
    assert calendario.dia_util(date(2026, 11, 25))
    assert not calendario.dia_util(date(2026, 11, 28))  # sábado
    assert not calendario.dia_util(date(2026, 12, 25))
    assert not calendario.dia_util(date(2026, 11, 24), {date(2026, 11, 24)})


def test_tempo_util_pula_fim_de_semana():
    sexta_18h = datetime(2026, 11, 27, 21, tzinfo=UTC)  # 18:00 em SP
    segunda_9h = datetime(2026, 11, 30, 12, tzinfo=UTC)  # 09:00 em SP
    assert calendario.tempo_util(sexta_18h, segunda_9h) == timedelta(hours=6 + 9)
