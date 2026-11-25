import threading
from datetime import UTC, datetime, timedelta

import pytest

from painel.nucleo import banco as nbanco
from painel.nucleo import fila
from painel.nucleo.tempo import RelogioFalso

T0 = datetime(2026, 11, 25, 12, tzinfo=UTC)


def _ctx(banco, relogio=None):
    return fila.ContextoTrabalho(url_banco=banco.url_app, relogio=relogio or RelogioFalso(T0))


def _enf(
    banco,
    chave,
    *,
    fila_="geral",
    prioridade=50,
    max_tentativas=3,
    timeout_s=60,
    linha_de_base=False,
    tipo="teste.tarefa",
):
    with nbanco.transacao(banco.url_app) as con:
        return fila.enfileirar(
            con,
            fila=fila_,
            tipo=tipo,
            chave=chave,
            payload={"n": chave},
            prioridade=prioridade,
            agora=T0,
            max_tentativas=max_tentativas,
            timeout_s=timeout_s,
            linha_de_base=linha_de_base,
        )


def _estado(banco, chave):
    with nbanco.conectar(banco.url_app) as con:
        return con.execute("SELECT * FROM nucleo.trabalho WHERE chave = %s", (chave,)).fetchone()


def _tentativas(banco, tid):
    with nbanco.conectar(banco.url_app) as con:
        return [
            r["resultado"]
            for r in con.execute(
                "SELECT resultado FROM nucleo.trabalho_tentativa WHERE trabalho_id = %s ORDER BY numero", (tid,)
            )
        ]


def test_mesma_chave_nao_duplica_e_linha_de_base_vai_para_o_fim(banco):
    assert _enf(banco, "a") is not None
    assert _enf(banco, "a") is None
    _enf(banco, "b", fila_="ia", prioridade=40, linha_de_base=True)
    assert _estado(banco, "b")["prioridade"] == 90


def test_dois_consumidores_nunca_pegam_o_mesmo_trabalho(banco):
    for i in range(10):
        _enf(banco, f"t{i}")
    pegos: list[int] = []
    trava = threading.Lock()

    def consumir():
        while True:
            with nbanco.conectar(banco.url_app) as con, con.transaction():
                t = fila.tomar(con, "geral", T0)
            if t is None:
                return
            with trava:
                pegos.append(t.id)

    threads = [threading.Thread(target=consumir) for _ in range(4)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    assert len(pegos) == 10 and len(set(pegos)) == 10


def test_sucesso_grava_resultado_na_mesma_transacao(banco):
    gravados = []
    reg = {
        "teste.tarefa": fila.Tarefa("teste.tarefa", "geral", lambda ctx, t: lambda con: gravados.append(t.payload["n"]))
    }
    _enf(banco, "x")
    t = fila.executar_um(_ctx(banco), "geral", registro=reg)
    assert t is not None and gravados == ["x"]
    assert _estado(banco, "x")["estado"] == "concluido"
    assert _tentativas(banco, t.id) == ["sucesso"]


def test_falha_temporaria_espera_crescente_e_falha_definitiva_com_evento(banco):
    chamadas = []

    def executar(ctx, t):
        raise fila.FalhaTemporaria("saida_invalida", "JSON fora do schema")

    def falhou(con, ctx, t, causa):
        chamadas.append(causa)

    reg = {"teste.tarefa": fila.Tarefa("teste.tarefa", "geral", executar, falhou)}
    relogio = RelogioFalso(T0)
    ctx = _ctx(banco, relogio)
    tid = _enf(banco, "x")
    fila.executar_um(ctx, "geral", registro=reg)
    e = _estado(banco, "x")
    assert (e["estado"], e["disponivel_em"]) == ("pendente", T0 + timedelta(minutes=1))
    assert fila.executar_um(ctx, "geral", registro=reg) is None  # ainda esperando
    relogio.avancar(timedelta(minutes=1))
    fila.executar_um(ctx, "geral", registro=reg)
    assert _estado(banco, "x")["disponivel_em"] == T0 + timedelta(minutes=6)
    relogio.avancar(timedelta(minutes=5))
    fila.executar_um(ctx, "geral", registro=reg)
    assert _estado(banco, "x")["estado"] == "falhou"
    assert _tentativas(banco, tid) == ["saida_invalida"] * 3
    assert chamadas == ["saida_invalida"]


def test_timeout_conta_como_tentativa(banco):
    relogio = RelogioFalso(T0)

    def lento(ctx, t):
        import time

        time.sleep(1.2)
        return None

    reg = {"teste.tarefa": fila.Tarefa("teste.tarefa", "geral", lento)}
    tid = _enf(banco, "x", timeout_s=1)
    fila.executar_um(_ctx(banco, relogio), "geral", registro=reg)
    assert _tentativas(banco, tid) == ["timeout"]
    assert _estado(banco, "x")["estado"] == "pendente"


def test_arrendamento_vencido_volta_para_a_fila(banco):
    relogio = RelogioFalso(T0)
    tid = _enf(banco, "x", timeout_s=60)
    with nbanco.transacao(banco.url_app) as con:
        assert fila.tomar(con, "geral", T0).id == tid  # processo "morre" aqui
    relogio.avancar(timedelta(minutes=3))
    reg = {"teste.tarefa": fila.Tarefa("teste.tarefa", "geral", lambda ctx, t: None)}
    fila.executar_um(_ctx(banco, relogio), "geral", registro=reg)
    assert _tentativas(banco, tid) == ["arrendamento_vencido", "sucesso"]
    assert _estado(banco, "x")["estado"] == "concluido"


def test_erro_ao_gravar_desfaz_tudo(banco):
    def gravar(con):
        con.execute(
            "INSERT INTO nucleo.auditoria (ator, tipo_ator, entidade, entidade_id, operacao, origem) "
            "VALUES ('x', 'sistema', 'e', '1', 'o', 't')"
        )
        raise RuntimeError("quebrou no meio")

    reg = {"teste.tarefa": fila.Tarefa("teste.tarefa", "geral", lambda ctx, t: gravar)}
    tid = _enf(banco, "x")
    fila.executar_um(_ctx(banco), "geral", registro=reg)
    with nbanco.conectar(banco.url_app) as con:
        assert con.execute("SELECT count(*) AS n FROM nucleo.auditoria").fetchone()["n"] == 0
    assert _tentativas(banco, tid) == ["erro_interno"]


def test_segunda_instancia_da_fila_ia_falha_alto(banco):
    with nbanco.conectar(banco.url_app, autocommit=True) as outra:
        outra.execute("SELECT pg_advisory_lock(%s, hashtext('fila:ia'))", (fila.TRAVA_FILA,))
        with pytest.raises(fila.OutraInstanciaFila):
            fila.executar_laco(_ctx(banco), "ia", threading.Event())
