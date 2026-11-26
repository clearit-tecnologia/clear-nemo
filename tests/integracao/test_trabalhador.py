import threading
import time
from datetime import UTC, datetime, timedelta

from painel import trabalhador
from painel.coleta import vigia
from painel.nucleo import banco as nbanco
from painel.nucleo import fila
from painel.nucleo.tempo import RelogioFalso, RelogioSistema

T0 = datetime(2026, 11, 25, 12, tzinfo=UTC)


def test_fila_geral_nao_espera_a_fila_ia(banco, monkeypatch):
    feitos: list[tuple[str, float]] = []
    liberar = threading.Event()

    def lento(ctx, t):
        liberar.wait(10)
        feitos.append(("ia", time.monotonic()))

    def rapido(ctx, t):
        feitos.append(("geral", time.monotonic()))

    monkeypatch.setitem(fila.REGISTRO, "teste.lento", fila.Tarefa("teste.lento", "ia", lento))
    monkeypatch.setitem(fila.REGISTRO, "teste.rapido", fila.Tarefa("teste.rapido", "geral", rapido))
    agora = RelogioSistema().agora()
    with nbanco.transacao(banco.url_app) as con:
        fila.enfileirar(con, fila="ia", tipo="teste.lento", chave="l", payload={}, prioridade=40, agora=agora)
        fila.enfileirar(con, fila="geral", tipo="teste.rapido", chave="r", payload={}, prioridade=50, agora=agora)
    ctx = fila.ContextoTrabalho(url_banco=banco.url_app, relogio=RelogioSistema())
    parar = threading.Event()
    th = threading.Thread(target=trabalhador.executar, args=(ctx, parar), kwargs={"ocioso_s": 0.1, "consumo_s": 0.2})
    th.start()
    try:
        for _ in range(100):
            if any(f[0] == "geral" for f in feitos):
                break
            time.sleep(0.05)
        assert [f[0] for f in feitos] == ["geral"]  # concluído enquanto o de IA ainda roda
        liberar.set()
        for _ in range(100):
            if len(feitos) == 2:
                break
            time.sleep(0.05)
    finally:
        liberar.set()
        parar.set()
        th.join(15)
    assert [f[0] for f in feitos] == ["geral", "ia"]
    with nbanco.conectar(banco.url_app) as con:
        processos = {r["processo"] for r in con.execute("SELECT processo FROM nucleo.batimento")}
    assert {"trabalhador:consumidor", "trabalhador:geral", "trabalhador:ia"} <= processos


def test_vigia_alerta_fila_atrasada_e_trabalhador_parado(banco):
    with nbanco.transacao(banco.url_app) as con:
        fila.enfileirar(con, fila="ia", tipo="teste.x", chave="velho", payload={}, prioridade=40, agora=T0)
        fila.enfileirar(
            con, fila="ia", tipo="teste.x", chave="base", payload={}, prioridade=40, agora=T0, linha_de_base=True
        )
    relogio = RelogioFalso(T0 + timedelta(minutes=44))
    vigia.passada(banco.url_app, relogio)
    relogio.avancar(timedelta(minutes=2))
    vigia.passada(banco.url_app, relogio)
    vigia.passada(banco.url_app, relogio)
    with nbanco.conectar(banco.url_app) as con:
        ev = con.execute("SELECT tipo, payload FROM nucleo.evento ORDER BY id").fetchall()
    atrasos = [e["payload"] for e in ev if e["tipo"] == "fila.atrasada"]
    assert len(atrasos) == 1 and atrasos[0]["fila"] == "ia" and atrasos[0]["pendentes"] == 1
    parados = {e["payload"]["processo"] for e in ev if e["tipo"] == "coleta.processo_parado"}
    assert {"trabalhador:ia", "trabalhador:geral", "trabalhador:consumidor"} <= parados
