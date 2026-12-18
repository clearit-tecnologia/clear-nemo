"""Indexação incremental do chatbot pelo consumidor de eventos (CA007-08; spec 007 §5.1).

Sobre a semente 006 sem a 007: os diagnósticos foram decididos (eventos `revisao.decidida` publicados), mas nada foi
indexado ainda."""

from __future__ import annotations

from datetime import date

import pytest

from painel import chatbot, demo
from painel.chatbot import busca, consumidor, embeddings, fatiador
from painel.coleta import catalogo
from painel.nucleo import banco as nbanco
from painel.nucleo import eventos, fila
from painel.nucleo.arquivos import Armazenamento
from painel.nucleo.tempo import RelogioFalso
from tests.apoio.web import INICIO
from tests.integracao.perfil_aux import RAIZ

pytestmark = pytest.mark.integracao


@pytest.fixture
def semeado(banco, tmp_path, monkeypatch):
    monkeypatch.chdir(RAIZ)
    monkeypatch.setenv("PAINEL_AMBIENTE", "demo")
    arm = Armazenamento(tmp_path / "arquivos")
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        with con.transaction():
            catalogo.sincronizar(con, RAIZ / "config" / "fontes.yaml", ator="teste", justificativa="carga de teste")
        demo.semear(con, ["006"], date(2026, 12, 1), armazenamento=arm)
    ctx = fila.ContextoTrabalho(banco.url_app, RelogioFalso(INICIO), {"armazenamento": arm})
    return banco, ctx


def _trabalhos(con, tipo: str) -> list[dict]:
    return con.execute(
        "SELECT chave, payload, prioridade, fila FROM nucleo.trabalho WHERE tipo = %s ORDER BY id", (tipo,)
    ).fetchall()


def test_consumidor_registrado_no_trabalhador():
    from painel import trabalhador

    assert "painel.chatbot.consumidor" in trabalhador.MODULOS_FEATURES
    assert trabalhador.CONSUMIDORES["chatbot"].tipos == ["classificacao.texto_extraido", "revisao.decidida"]
    assert {"chatbot.indexar_extracao", "chatbot.indexar_diagnostico"} <= set(fila.REGISTRO)


def test_ca08_decisao_aprovada_vira_um_trabalho_e_reentrega_nao_duplica(semeado):
    banco, ctx = semeado
    ok, falhas = eventos.consumir(
        banco.url_app, consumidor.CONSUMIDOR, consumidor.TIPOS_CONSUMIDOS,
        lambda con, ev: consumidor.tratar_evento(con, ev, ctx),
    )  # fmt: skip
    assert falhas == 0 and ok >= 4
    with nbanco.conectar(banco.url_app) as con:
        decisoes = con.execute("SELECT decisao, versao_decidida_id FROM revisao.decisao").fetchall()
        aprovadas = {str(d["versao_decidida_id"]) for d in decisoes if d["decisao"] in ("aprovado", "ajustado")}
        assert any(d["decisao"] == "descartado" for d in decisoes)
        trabalhos = _trabalhos(con, "chatbot.indexar_diagnostico")
        assert {t["payload"]["versao_id"] for t in trabalhos} == aprovadas and len(trabalhos) == len(aprovadas)
        assert all(t["fila"] == "geral" and t["prioridade"] == consumidor.PRIORIDADE for t in trabalhos)
        versao_fatiador = chatbot.carregar().fatiador.versao
        assert all(t["chave"] == f"chatbot:diag:{t['payload']['versao_id']}:f{versao_fatiador}" for t in trabalhos)
        resultados = {r["resultado"] for r in con.execute(
            "SELECT resultado FROM nucleo.evento_consumo WHERE consumidor = 'chatbot'")}  # fmt: skip
        assert resultados == {"indexar diagnóstico", "ignorado"}  # descartado → ignorado

        # reentrega do mesmo evento: nenhum trabalho novo
        ev = con.execute(
            "SELECT * FROM nucleo.evento WHERE tipo = 'revisao.decidida' AND payload->>'decisao' = 'aprovado' LIMIT 1"
        ).fetchone()
        with con.transaction():
            assert consumidor.tratar_evento(con, dict(ev), ctx) == "indexar diagnóstico"
        assert len(_trabalhos(con, "chatbot.indexar_diagnostico")) == len(aprovadas)


def test_texto_extraido_complementar_ignorado_e_oficial_enfileirado(semeado):
    banco, ctx = semeado
    with nbanco.conectar(banco.url_app) as con, con.transaction():
        base = {"tipo": "classificacao.texto_extraido", "id": None}
        comp = {"item_id": "x", "extracao_id": 1, "documento_versao_id": None, "papel": "complementar",
                "paginas": 1, "metodo": "texto"}  # fmt: skip
        assert consumidor.tratar_evento(con, base | {"payload": comp}, ctx) == "ignorado/complementar"
        assert _trabalhos(con, "chatbot.indexar_extracao") == []
        e = con.execute(
            """SELECT e.id, e.item_id FROM classificacao.extracao e JOIN coleta.item i ON i.id = e.item_id
                WHERE i.papel = 'oficial' AND e.resultado = 'sucesso' ORDER BY e.id LIMIT 1"""
        ).fetchone()
        oficial = comp | {"item_id": str(e["item_id"]), "extracao_id": e["id"], "papel": "oficial"}
        assert consumidor.tratar_evento(con, base | {"payload": oficial}, ctx) == "indexar extração"
        assert consumidor.tratar_evento(con, base | {"payload": oficial}, ctx) == "indexar extração"
        assert len(_trabalhos(con, "chatbot.indexar_extracao")) == 1


def test_ca08_diagnostico_aprovado_fica_recuperavel_sem_reindexar_a_base(semeado):
    banco, ctx = semeado
    cfg = chatbot.carregar()
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        v = con.execute(
            """SELECT versao_decidida_id, diagnostico_id FROM revisao.decisao WHERE decisao = 'aprovado'
                ORDER BY decidido_em LIMIT 1"""
        ).fetchone()
        assert con.execute("SELECT count(*) AS n FROM chatbot.trecho").fetchone()["n"] == 0
        payload = {"versao_id": str(v["versao_decidida_id"])}
        t = fila.Trabalho(1, "geral", "chatbot.indexar_diagnostico", "chave", payload, 50, 1, 3, 300, False, None)
        gravar = consumidor.tarefa_indexar_diagnostico(ctx, t)
        with con.transaction():
            gravar(con)
        trechos = con.execute("SELECT DISTINCT diagnostico_versao_id, origem FROM chatbot.trecho").fetchall()
        assert [(r["diagnostico_versao_id"], r["origem"]) for r in trechos] == [
            (v["versao_decidida_id"], "diagnostico")
        ]
        texto = con.execute(
            "SELECT texto FROM chatbot.trecho_buscavel WHERE diagnostico_id = %s ORDER BY ordem LIMIT 1",
            (v["diagnostico_id"],),
        ).fetchone()["texto"]
        _lex, achados = busca.buscar(con, fatiador.primeira_frase(texto), cfg, embeddings.carregar())
        assert any(a.origem == "diagnostico" and a.diagnostico_id == v["diagnostico_id"] for a in achados)
        # idempotente: rodar de novo não cria trecho nem vetor
        antes = con.execute("SELECT count(*) AS n FROM chatbot.vetor").fetchone()["n"]
        with con.transaction():
            consumidor.tarefa_indexar_diagnostico(ctx, t)(con)
        assert con.execute("SELECT count(*) AS n FROM chatbot.vetor").fetchone()["n"] == antes
