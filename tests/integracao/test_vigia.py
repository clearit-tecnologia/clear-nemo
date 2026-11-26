import subprocess
import sys
from datetime import UTC, datetime, timedelta

from painel.coleta import vigia
from painel.nucleo import banco as nbanco
from painel.nucleo.tempo import RelogioFalso
from tests.integracao.auxiliares import criar_captura, criar_fonte

AGORA = datetime(2026, 11, 25, 12, tzinfo=UTC)


def test_fonte_sem_sucesso_ha_25h_com_coletor_parado(banco):
    with nbanco.transacao(banco.url_app) as con:
        fv = criar_fonte(con)  # D001-16: limite fixo de 24 h
        criar_captura(con, fv, capturada_em=AGORA - timedelta(hours=24, minutes=1))
    relogio = RelogioFalso(AGORA)
    assert vigia.passada(banco.url_app, relogio) == ["cgibs-resolucoes"]
    assert vigia.passada(banco.url_app, relogio) == []  # não duplica no mesmo episódio
    with nbanco.conectar(banco.url_app) as con:
        ev = {e["tipo"]: e for e in con.execute("SELECT * FROM nucleo.evento")}
    assert ev["coleta.sem_sucesso_24h"]["payload"]["fonte_codigo"] == "cgibs-resolucoes"
    assert ev["coleta.sem_sucesso_24h"]["payload"]["ultimo_sucesso_em"].startswith("2026-11-24T11:59")
    assert ev["coleta.sem_sucesso_24h"]["categoria"] == "operacional"
    with nbanco.conectar(banco.url_app) as con:
        parados = {
            e["payload"]["processo"]: e["payload"]
            for e in con.execute("SELECT payload FROM nucleo.evento WHERE tipo = 'coleta.processo_parado'")
        }
    assert parados["coletor"] == {"processo": "coletor", "ultimo_batimento_em": None}


def test_dentro_do_limite_nao_alerta_e_novo_episodio_alerta(banco):
    with nbanco.transacao(banco.url_app) as con:
        fv = criar_fonte(con, diaria_apos="06:30", intervalo=None)  # limite fixo de 24 h
        criar_captura(con, fv, capturada_em=AGORA - timedelta(hours=23, minutes=30))
    relogio = RelogioFalso(AGORA)
    assert vigia.passada(banco.url_app, relogio) == []
    relogio.avancar(timedelta(hours=1))
    assert vigia.passada(banco.url_app, relogio) == ["cgibs-resolucoes"]
    with nbanco.transacao(banco.url_app) as con:
        criar_captura(con, fv, capturada_em=AGORA + timedelta(hours=1))
    relogio.avancar(timedelta(hours=26))
    assert vigia.passada(banco.url_app, relogio) == ["cgibs-resolucoes"]


def test_vigia_nao_importa_coletores():
    codigo = "import sys, painel.coleta.vigia; print('painel.coleta.coletores' in sys.modules)"
    saida = subprocess.run([sys.executable, "-c", codigo], capture_output=True, text=True, check=True).stdout
    assert saida.strip() == "False"
