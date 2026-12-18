"""Fila do chatbot em memória (spec 007 §5.3; D007-09): CA007-11, 12 e 13, cancelamento na geração, encerramento sem
threads órfãs. Sem banco: o processamento é simulado e controlado por eventos (nada de `sleep`)."""

from __future__ import annotations

import queue
import threading
import uuid

import pytest

from painel.chatbot import Fila, atendimento, persistencia, resposta
from painel.chatbot.atendimento import Atendimento, Bilhete, Encerrando, _Recusa

LIMITE_S = 5.0


def _bilhete(ator: str) -> Bilhete:
    prep = resposta.Preparada(texto=f"pergunta de {ator}", mascaras={}, mascarada=False, chegada=0.0)
    autor = persistencia.Autor("web", ator, ator.title(), "leitura")
    return Bilhete(pergunta_id=uuid.uuid4(), ator_id=ator, prep=prep, autor=autor)


class Simulador:
    """Executor falso: cada bilhete fica "gerando" até o teste liberar, ou até ser cancelado."""

    def __init__(self) -> None:
        self.liberar: dict[uuid.UUID, threading.Event] = {}
        self.comecou: queue.Queue[Bilhete] = queue.Queue()
        self.na_fila: list[tuple[Bilhete, str]] = []

    def executar(self, b: Bilhete) -> None:
        evento = self.liberar.setdefault(b.pergunta_id, threading.Event())
        self.comecou.put(b)
        b.controle.vincular(_FluxoFalso(evento))
        evento.wait(LIMITE_S)
        if b.controle.cancelado or not b.controle.finalizar("respondida"):
            b.terminar("cancelada", {"por": b.controle.cancelada_por, "fase": b.controle.fase})
        else:
            b.terminar("fim", {"resultado": "respondida"})

    def cancelada_na_fila(self, b: Bilhete, por: str) -> None:
        self.na_fila.append((b, por))

    def soltar(self, b: Bilhete) -> None:
        self.liberar.setdefault(b.pergunta_id, threading.Event()).set()

    def proximo(self) -> Bilhete:
        return self.comecou.get(timeout=LIMITE_S)


class _FluxoFalso:
    def __init__(self, evento: threading.Event) -> None:
        self.evento = evento

    def cancelar(self) -> None:
        self.evento.set()  # "fecha a conexão": a geração acorda na hora


def _eventos(b: Bilhete) -> list[tuple[str, dict]]:
    saida = []
    while True:
        try:
            saida.append(b.eventos.get_nowait())
        except queue.Empty:
            return saida


@pytest.fixture
def fila():
    sim = Simulador()
    a = Atendimento(Fila(), sim.executar, sim.cancelada_na_fila)
    yield a, sim
    a.encerrar(LIMITE_S)
    assert not [t for t in a._threads if t.is_alive()], "thread geradora órfã"


def test_ca11_uma_gerando_cinco_aguardando_e_a_setima_recusada(fila):
    a, sim = fila
    bs = [_bilhete(f"u{i}") for i in range(6)]
    assert [a.admitir(b) for b in bs] == [0, 1, 2, 3, 4, 5]
    assert sim.proximo() is bs[0]
    with pytest.raises(_Recusa) as r:
        a.admitir(_bilhete("u6"))
    assert r.value.codigo == "fila_cheia"
    assert a.estado("u3") == {"gerando": True, "aguardando": 5, "limite": 5,
                              "minha": {"pergunta_id": bs[3].pergunta_id, "posicao": 3}}  # fmt: skip


def test_ca12_segunda_pergunta_da_mesma_usuaria_recusada_e_a_primeira_continua(fila):
    a, _sim = fila
    gerando, primeira = _bilhete("outra"), _bilhete("ana")
    a.admitir(gerando)
    a.admitir(primeira)
    with pytest.raises(_Recusa) as r:
        a.admitir(_bilhete("ana"))
    assert (r.value.codigo, r.value.ativo) == ("pergunta_em_andamento", primeira.pergunta_id)
    assert a.estado("ana")["minha"] == {"pergunta_id": primeira.pergunta_id, "posicao": 1}
    # em geração também conta como "em andamento" (PRESUMIDO fis-d007-09-ativa)
    with pytest.raises(_Recusa):
        a.admitir(_bilhete("outra"))


def test_ca13_cancelar_na_fila_sai_na_hora_e_a_seguinte_sobe(fila):
    a, sim = fila
    g, p1, p2, p3 = (_bilhete(x) for x in ("g", "p1", "p2", "p3"))
    for b in (g, p1, p2, p3):
        a.admitir(b)
    _eventos(p3)
    c = a.cancelar(p2.pergunta_id, "p2", "usuaria")
    assert c.situacao == "cancelada"
    assert sim.na_fila == [(p2, "usuaria")]
    assert p2.final == ("cancelada", {"por": "usuaria", "fase": "fila"}) and p2.concluido.is_set()
    assert _eventos(p3) == [("fila", {"posicao": 2})]
    assert a.estado("p1")["aguardando"] == 2
    assert a.cancelar(p2.pergunta_id, "p2", "usuaria").situacao == "desconhecida"
    assert a.cancelar(p3.pergunta_id, "outra-pessoa", "usuaria").situacao == "desconhecida"  # não é dela


def test_fim_da_geracao_despacha_a_proxima_e_renumera(fila):
    a, sim = fila
    g, p1, p2 = _bilhete("g"), _bilhete("p1"), _bilhete("p2")
    for b in (g, p1, p2):
        a.admitir(b)
    assert sim.proximo() is g
    _eventos(p1)
    _eventos(p2)
    sim.soltar(g)
    assert sim.proximo() is p1
    assert g.concluido.wait(LIMITE_S) and g.final[0] == "fim"
    assert ("fila", {"posicao": 0}) in _eventos(p1)
    assert p2.eventos.get(timeout=LIMITE_S) == ("fila", {"posicao": 1})
    sim.soltar(p1)
    assert sim.proximo() is p2
    assert a.estado("g")["minha"] is None  # terminou: pode perguntar de novo


def test_cancelar_na_geracao_e_depois_de_pronta(fila):
    a, sim = fila
    g = _bilhete("g")
    a.admitir(g)
    assert sim.proximo() is g
    assert a.cancelar(g.pergunta_id, "g", "usuaria").situacao == "cancelada"
    assert g.concluido.wait(LIMITE_S)
    assert g.final == ("cancelada", {"por": "usuaria", "fase": "geracao"})

    # Resposta já pronta (finalizada): não cancela mais; devolve o resultado.
    h = _bilhete("h")
    h.controle.finalizar("respondida")
    a._gerando[h.pergunta_id] = h
    c = a.cancelar(h.pergunta_id, "h", "usuaria")
    assert (c.situacao, c.resultado) == ("terminada", "respondida")
    del a._gerando[h.pergunta_id]


def test_encerrar_cancela_fila_e_geracao_e_espera_as_threads():
    sim = Simulador()
    a = Atendimento(Fila(), sim.executar, sim.cancelada_na_fila)
    g, p = _bilhete("g"), _bilhete("p")
    a.admitir(g)
    a.admitir(p)
    assert sim.proximo() is g
    a.encerrar(LIMITE_S)
    assert g.final == ("cancelada", {"por": "encerramento", "fase": "geracao"})
    assert p.final == ("cancelada", {"por": "encerramento", "fase": "fila"}) and sim.na_fila == [(p, "encerramento")]
    assert not any(t.is_alive() for t in a._threads)
    with pytest.raises(Encerrando):
        a.admitir(_bilhete("x"))


def test_simultaneas_configuravel_gera_duas_ao_mesmo_tempo():
    sim = Simulador()
    a = Atendimento(Fila(simultaneas=2), sim.executar, sim.cancelada_na_fila)
    b1, b2, b3 = _bilhete("a"), _bilhete("b"), _bilhete("c")
    assert [a.admitir(b) for b in (b1, b2, b3)] == [0, 0, 1]
    assert {sim.proximo().ator_id, sim.proximo().ator_id} == {"a", "b"}
    a.encerrar(LIMITE_S)
    assert not any(t.is_alive() for t in a._threads)


def test_padrao_da_spec_e_uma_por_vez():
    assert Fila().simultaneas == 1 and Fila().max_aguardando == 5 and Fila().por_usuaria == 1


# ---- revisão (lote 2) ---------------------------------------------------------------------------------------------


class _EmbedderComRecurso:
    nome = "teste"

    def __init__(self) -> None:
        self.fechado = False

    def fechar(self) -> None:
        self.fechado = True


def _servico(embedder) -> atendimento.ServicoChat:
    from painel import chatbot
    from painel.chatbot.servidor_ia import ConfigChatLLM
    from painel.nucleo.ia.configuracao import carregar_tarefas

    return atendimento.ServicoChat(
        ambiente="dev",
        url_banco="postgresql://painel:SENHA-SECRETA@banco/painel",
        relogio=None,
        cfg=chatbot.carregar(),
        tarefas=carregar_tarefas(),
        embedder=embedder,
        adaptador=None,
        cfg_llm=ConfigChatLLM(),
    )


def test_encerrar_fecha_o_embedder_e_repr_nao_mostra_a_url_do_banco():
    e = _EmbedderComRecurso()
    s = _servico(e)
    assert "SENHA-SECRETA" not in repr(s) and "url_banco" not in repr(s)
    s.encerrar(LIMITE_S)
    assert e.fechado


def test_mensagem_de_fila_cheia_usa_o_limite_configurado():
    from painel import chatbot

    cfg = chatbot.carregar()
    assert "(5 perguntas aguardando)" in cfg.mensagem_fila_cheia
    outro = cfg.model_copy(update={"fila": Fila(max_aguardando=3)})
    assert "(3 perguntas aguardando)" in outro.mensagem_fila_cheia and "{limite}" not in outro.mensagem_fila_cheia
