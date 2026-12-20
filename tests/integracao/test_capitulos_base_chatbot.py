"""Texto compilado (LC 214) na base do chatbot: todo capítulo sem extração equivalente é extraído só para indexação.

Planalto falso (fixtures lc214_v1/v2): linha de base → os 4 capítulos buscáveis, sem item, classificação nem alerta
por capítulo; versão 2 com 1 capítulo alterado → só ele trocado (os demais seguem vigentes sem reextração);
reentrega do evento e `reprocessar-capitulos` não duplicam trabalho nem trechos.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from painel import trabalhador
from painel.classificacao import tarefas
from painel.coleta import executor
from painel.dashboard import texto as dtexto
from painel.nucleo import banco as nbanco
from tests.integracao.classificacao_aux import contexto, processar_tudo
from tests.integracao.coleta_aux import ambiente, consulta, fixture, fonte
from tests.integracao.perfil_aux import RAIZ

FONTE = "planalto-lc214"
ROTULOS = {
    "LIVRO I > TÍTULO I > CAPÍTULO I",
    "LIVRO I > TÍTULO I > CAPÍTULO II",
    "LIVRO I > TÍTULO II > CAPÍTULO I",
    "LIVRO II > TÍTULO I > CAPÍTULO I",
}
ZFM = "LIVRO II > TÍTULO I > CAPÍTULO I"


@pytest.fixture
def lc214(banco, servidor, tmp_path, monkeypatch):
    import painel.chatbot.consumidor  # noqa: F401  (registra o consumidor do chatbot)

    monkeypatch.chdir(RAIZ)  # config/chatbot.yaml e config/classificacao.yaml
    s = servidor()
    s.definir("/lcp214.htm", fixture("planalto/lc214_v1.html"))
    fonte(banco, FONTE, "planalto_capitulos", s.url("/lcp214.htm"), trilha="zona_franca",
          parametros={"minimo_caracteres": 100})  # fmt: skip
    amb = ambiente(banco, tmp_path)
    ctx = contexto(banco, amb, chatbot_embedder=None)
    return s, amb, ctx


def _buscaveis(banco) -> dict[str, dict]:
    """Por rótulo de capítulo: extração citada, versão citada e item do trecho (visão da 0031)."""
    linhas = consulta(
        banco,
        """SELECT DISTINCT cv.rotulo, b.extracao_id, b.versao_numero, b.item_id::text AS item_id
             FROM chatbot.trecho_buscavel b JOIN classificacao.extracao e ON e.id = b.extracao_id
             JOIN coleta.capitulo_versao cv ON cv.id = e.capitulo_versao_id""",
    )
    por_rotulo: dict[str, dict] = {}
    for r in linhas:
        assert r["rotulo"] not in por_rotulo, f"capítulo citado por mais de uma extração: {r['rotulo']}"
        por_rotulo[r["rotulo"]] = r
    return por_rotulo


def _contar(banco, sql: str) -> int:
    return consulta(banco, sql)[0]["n"]


def test_linha_de_base_indexa_todos_os_capitulos_sem_item_nem_classificacao(banco, lc214):
    _, amb, ctx = lc214
    assert executor.executar(amb, FONTE).resultado == "sucesso"
    processar_tudo(ctx)

    b = _buscaveis(banco)
    assert set(b) == ROTULOS
    assert {r["versao_numero"] for r in b.values()} == {1}
    doc_item = consulta(banco, "SELECT id::text FROM coleta.item WHERE natureza = 'documento'")[0]["id"]
    assert {r["item_id"] for r in b.values()} == {doc_item}  # trechos citam o item do texto compilado
    # D001-14: linha de base não gera item, classificação por capítulo nem evento de alteração
    assert _contar(banco, "SELECT count(*) AS n FROM coleta.item") == 1
    assert _contar(banco, "SELECT count(*) AS n FROM nucleo.evento WHERE tipo = 'coleta.capitulo_alterado'") == 0
    assert (
        _contar(
            banco,
            """SELECT count(*) AS n FROM classificacao.classificacao c
                 JOIN classificacao.extracao e ON e.id = c.extracao_id WHERE e.capitulo_versao_id IS NOT NULL""",
        )
        == 0
    )
    assert _contar(banco, "SELECT count(*) AS n FROM nucleo.trabalho WHERE tipo = 'classificacao.extrair'") == 4
    # o texto do item do documento continua sendo só os metadados (capítulo não é o texto dele)
    with nbanco.conectar(banco.url_app) as con:
        _, extracao_id = tarefas.carregar_item(con, amb.armazenamento, doc_item)
    assert extracao_id is None


def test_reentrega_do_evento_e_reprocessamento_nao_duplicam(banco, lc214):
    _, amb, ctx = lc214
    executor.executar(amb, FONTE)
    processar_tudo(ctx)
    antes = {
        "trabalhos": _contar(banco, "SELECT count(*) AS n FROM nucleo.trabalho"),
        "extracoes": _contar(banco, "SELECT count(*) AS n FROM classificacao.extracao"),
        "trechos": _contar(banco, "SELECT count(*) AS n FROM chatbot.trecho"),
    }
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        ev = con.execute("SELECT * FROM nucleo.evento WHERE tipo = 'coleta.documento_nova_versao'").fetchone()
        with con.transaction():
            msg = trabalhador.CONSUMIDORES["classificacao"].tratar(con, ev, ctx)
        assert msg.endswith("0 capítulo(s) para a base do chatbot")
        resumo = tarefas.reprocessar_capitulos(
            con, ator="teste", justificativa="reprocessar base da LC 214", agora=amb.relogio.agora()
        )
    assert [(r["capitulos_pendentes"], r["trabalhos_novos"]) for r in resumo] == [(0, 0)]
    processar_tudo(ctx)
    assert antes == {
        "trabalhos": _contar(banco, "SELECT count(*) AS n FROM nucleo.trabalho"),
        "extracoes": _contar(banco, "SELECT count(*) AS n FROM classificacao.extracao"),
        "trechos": _contar(banco, "SELECT count(*) AS n FROM chatbot.trecho"),
    }
    assert _contar(banco, "SELECT count(*) AS n FROM nucleo.auditoria WHERE operacao = 'reprocessar_capitulos'") == 1


def test_reprocessar_base_coletada_antes_da_regra(banco, lc214):
    """Base como a do painel_homolog2: capítulos coletados, nenhuma extração. O comando enfileira os 4."""
    _, amb, ctx = lc214
    executor.executar(amb, FONTE)
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        resumo = tarefas.reprocessar_capitulos(
            con, ator="teste", justificativa="base da LC 214 no chatbot", agora=amb.relogio.agora(),
            fonte=FONTE,
        )  # fmt: skip
        assert [(r["capitulos_pendentes"], r["trabalhos_novos"]) for r in resumo] == [(4, 4)]
        with pytest.raises(ValueError):
            tarefas.reprocessar_capitulos(con, ator="teste", justificativa=" ", agora=datetime.now(UTC))
    processar_tudo(ctx)  # o evento da coleta chega depois: mesmas chaves, nenhum trabalho a mais
    assert set(_buscaveis(banco)) == ROTULOS
    assert _contar(banco, "SELECT count(*) AS n FROM nucleo.trabalho WHERE tipo = 'classificacao.extrair'") == 4


def test_versao_2_com_um_capitulo_alterado_so_troca_esse(banco, lc214):
    s, amb, ctx = lc214
    executor.executar(amb, FONTE)
    processar_tudo(ctx)
    base = _buscaveis(banco)

    s.definir("/lcp214.htm", fixture("planalto/lc214_v2.html"))
    assert executor.executar(amb, FONTE).itens_novos == 1
    processar_tudo(ctx)

    ultima = consulta(banco, "SELECT max(numero) AS n FROM coleta.documento_versao")[0]["n"]
    assert ultima >= 2
    b = _buscaveis(banco)
    assert set(b) == ROTULOS
    assert {r["versao_numero"] for r in b.values()} == {ultima}  # todos citados pela última versão
    alteracao = consulta(banco, "SELECT id::text FROM coleta.item WHERE natureza = 'alteracao_capitulo'")[0]["id"]
    assert b[ZFM]["item_id"] == alteracao and b[ZFM]["extracao_id"] != base[ZFM]["extracao_id"]
    for rotulo in ROTULOS - {ZFM}:
        assert b[rotulo]["extracao_id"] == base[rotulo]["extracao_id"]  # vigentes sem reextração
    assert _contar(banco, "SELECT count(*) AS n FROM classificacao.extracao") == 5
    # o capítulo alterado segue o fluxo da alteração (classificado no item da alteração), sem duplicar extração
    assert (
        _contar(
            banco,
            f"""SELECT count(*) AS n FROM classificacao.classificacao c
                  JOIN classificacao.extracao e ON e.id = c.extracao_id
                 WHERE e.capitulo_versao_id IS NOT NULL AND c.item_id::text <> '{alteracao}'""",
        )
        == 0
    )
    # visualizador: o item do texto compilado abre a LEI INTEIRA da última versão, montada pelos capítulos na ordem
    # do documento (inalterados pela extração da linha de base, o alterado pela da alteração)
    doc_item = consulta(banco, "SELECT id::text FROM coleta.item WHERE natureza = 'documento'")[0]["id"]
    ordem = consulta(
        banco,
        """SELECT cv.rotulo, cv.titulo FROM coleta.capitulo_versao cv
             JOIN coleta.documento_versao dv ON dv.id = cv.documento_versao_id
            WHERE dv.numero = %s ORDER BY cv.ordem""",
        ultima,
    )
    with nbanco.conectar(banco.url_app) as con:
        t = dtexto.texto_do_item(con, amb.armazenamento, doc_item)
        assert dtexto.tem_texto(con, doc_item)
    assert t is not None and t.origem_texto == "capitulos" and t.versao.numero == ultima
    assert [p.rotulo for p in t.paginas] == [f"{c['rotulo']} — {c['titulo']}" for c in ordem]
    assert [p.n for p in t.paginas] == list(range(1, len(ordem) + 1))
    assert all(p.texto.strip() for p in t.paginas)


def test_capitulo_removido_e_classificado_com_a_extracao_da_linha_de_base(banco, lc214):
    """O capítulo removido já foi extraído na linha de base (item do documento): a extração não se repete, e o item
    da alteração é classificado com ela, em vez de ficar sem classificação."""
    s, amb, ctx = lc214
    executor.executar(amb, FONTE)
    processar_tudo(ctx)
    base = _buscaveis(banco)
    compras = "LIVRO I > TÍTULO II > CAPÍTULO I"
    v1 = fixture("planalto/lc214_v1.html").decode()
    inicio, fim = v1.index("<p>TÍTULO II</p>"), v1.index("<p>LIVRO II</p>")
    s.definir("/lcp214.htm", (v1[:inicio] + v1[fim:]).encode())
    assert executor.executar(amb, FONTE).itens_novos == 1
    processar_tudo(ctx)

    assert set(_buscaveis(banco)) == ROTULOS - {compras}
    assert _contar(banco, "SELECT count(*) AS n FROM classificacao.extracao") == 4
    remocao = consulta(banco, "SELECT id::text FROM coleta.item WHERE natureza = 'alteracao_capitulo'")[0]["id"]
    cls = consulta(banco, "SELECT extracao_id FROM classificacao.classificacao WHERE item_id = %s", remocao)
    assert [c["extracao_id"] for c in cls] == [base[compras]["extracao_id"]]
    with nbanco.conectar(banco.url_app) as con:
        item, extracao_id = tarefas.carregar_item(con, amb.armazenamento, remocao)
    assert extracao_id == base[compras]["extracao_id"] and "Art. 370" in item.texto
