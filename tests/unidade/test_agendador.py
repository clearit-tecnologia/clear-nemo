from datetime import UTC, datetime, time, timedelta

from painel.coleta.agendador import Agenda, vence_em

T0 = datetime(2026, 11, 25, 12, tzinfo=UTC)  # 09:00 em São Paulo


def test_intervalo():
    a = Agenda("x", timedelta(hours=6), None, T0, False)
    assert vence_em(a, T0) == T0 + timedelta(hours=6)
    assert vence_em(Agenda("x", timedelta(hours=6), None, None, False), T0) <= T0


def test_reintento_apos_falha_em_1h():
    a = Agenda("x", timedelta(hours=6), None, T0, True)
    assert vence_em(a, T0) == T0 + timedelta(hours=1)
    b = Agenda("x", timedelta(minutes=30), None, T0, True)
    assert vence_em(b, T0) == T0 + timedelta(minutes=30)


def test_janela_diaria_em_sao_paulo():
    seis_e_meia = time(6, 30)
    # 09:20 UTC = 06:20 em SP → ainda não
    assert vence_em(Agenda("d", None, seis_e_meia, None, False), datetime(2026, 11, 25, 9, 20, tzinfo=UTC)) is None
    abre = datetime(2026, 11, 25, 9, 30, tzinfo=UTC)
    assert vence_em(Agenda("d", None, seis_e_meia, None, False), abre) == abre
    # tentativa de ontem não conta
    ontem = abre - timedelta(days=1)
    assert vence_em(Agenda("d", None, seis_e_meia, ontem, False), abre + timedelta(minutes=1)) == ontem + timedelta(
        hours=6
    )
    # já tentou hoje com sucesso → próxima tentativa em 6 h (D001-16: toda fonte a cada 6 h)
    assert vence_em(Agenda("d", None, seis_e_meia, abre, False), abre + timedelta(hours=5)) == abre + timedelta(hours=6)
    # falhou hoje → 1 h depois
    assert vence_em(Agenda("d", None, seis_e_meia, abre, True), abre) == abre + timedelta(hours=1)


def test_virada_do_dia_em_sao_paulo_e_nao_em_utc():
    # 02:00 UTC de 26/11 = 23:00 de 25/11 em SP: tentativa às 06:30 de 25/11 ainda é "hoje"
    abre = datetime(2026, 11, 25, 9, 30, tzinfo=UTC)
    tarde = datetime(2026, 11, 26, 2, 0, tzinfo=UTC)
    assert vence_em(Agenda("d", None, time(6, 30), abre, False), tarde) == abre + timedelta(hours=6)


def test_fonte_mensal_e_tentada_a_cada_6h():
    a = Agenda("m", timedelta(days=30), None, T0, False)
    assert vence_em(a, T0) == T0 + timedelta(hours=6)
