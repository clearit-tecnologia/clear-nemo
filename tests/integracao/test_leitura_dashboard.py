"""Migração 0023 (spec 008, T11; CA008-16): as visões reescritas devolvem o mesmo que as definições antigas.

A 0023 troca a forma de `relevancia.vigente`, `relevancia.feed`, `classificacao.vigente` e
`classificacao.item_situacao` (anti-junção, subconsultas escalares, fila só com trabalhos ativos) para o dashboard
caber no CA008-16 com 12 meses. O contrato é o resultado: aqui cada visão é comparada, linha a linha, com a
definição antiga escrita por extenso, sobre o volume do semeador e casos de borda (segunda versão, item em
avaliação, trabalho sem `item_id`, falha do LLM, extração pendente).
"""

from __future__ import annotations

import pytest

from painel import demo
from painel.coleta import catalogo
from painel.dev import volume
from painel.nucleo import banco as nbanco
from painel.nucleo import tempo
from painel.nucleo.arquivos import Armazenamento
from painel.nucleo.tempo import RelogioFalso
from tests.apoio.web import INICIO
from tests.integracao.perfil_aux import RAIZ

pytestmark = pytest.mark.integracao

HOJE = tempo.hoje_local(RelogioFalso(INICIO))

# Definições anteriores à 0023 (0008 e 0015), por extenso.
ANTIGAS = {
    "relevancia.vigente": "SELECT DISTINCT ON (item_id) * FROM relevancia.avaliacao ORDER BY item_id, numero DESC",
    "classificacao.vigente": (
        "SELECT DISTINCT ON (item_id) * FROM classificacao.classificacao ORDER BY item_id, numero DESC"
    ),
    "classificacao.item_situacao": """
        WITH trab AS (
          SELECT (payload->>'item_id')::uuid AS item_id,
                 bool_or(estado IN ('pendente', 'em_execucao')) AS aguardando,
                 bool_or(estado = 'falhou' AND tipo = 'classificacao.classificar_llm') AS llm_falhou,
                 max(ultima_causa) FILTER (WHERE estado = 'falhou') AS ultima_falha
          FROM nucleo.trabalho WHERE tipo LIKE 'classificacao.%' AND payload ? 'item_id'
          GROUP BY 1),
        extr AS (SELECT DISTINCT ON (item_id) item_id, resultado, tipo_falha FROM classificacao.extracao
                  ORDER BY item_id, id DESC),
        vig AS (SELECT DISTINCT ON (item_id) * FROM classificacao.classificacao ORDER BY item_id, numero DESC)
        SELECT i.id AS item_id, i.linha_de_base,
          CASE
            WHEN coalesce(t.aguardando, false) THEN 'aguardando'
            WHEN e.resultado = 'falha' THEN 'extracao_falhou'
            WHEN v.id IS NULL AND coalesce(t.llm_falhou, false) THEN 'classificacao_pendente'
            WHEN v.vigencia_estado = 'nao_identificada' THEN 'vigencia_nao_identificada'
            WHEN v.id IS NOT NULL THEN 'classificada'
            ELSE 'aguardando'
          END AS situacao,
          coalesce(t.ultima_falha, e.tipo_falha) AS ultima_falha
        FROM coleta.item i
        LEFT JOIN vig v ON v.item_id = i.id
        LEFT JOIN trab t ON t.item_id = i.id
        LEFT JOIN extr e ON e.item_id = i.id""",
}

# As colunas do feed que a 0023 mudou de forma, calculadas como na 0015 (LATERAL e EXISTS correlacionado).
FEED_ANTIGO = """
    SELECT v.id AS avaliacao_id, o.fonte_codigo, o.url AS url_fonte, fv.nome AS fonte_nome,
           m.detalhe AS motivo_detalhe, m.termo AS motivo_termo,
           EXISTS (SELECT 1 FROM nucleo.trabalho t
                    WHERE t.tipo LIKE 'relevancia.%' AND t.estado IN ('pendente', 'em_execucao')
                      AND t.payload->>'item_id' = v.item_id::text) AS em_avaliacao
      FROM (SELECT DISTINCT ON (item_id) * FROM relevancia.avaliacao ORDER BY item_id, numero DESC) v
      JOIN coleta.item i ON i.id = v.item_id
      LEFT JOIN LATERAL (SELECT fonte_codigo, url FROM coleta.ocorrencia WHERE item_id = i.id ORDER BY id LIMIT 1) o
        ON true
      LEFT JOIN coleta.fonte_vigente fv ON fv.fonte_codigo = o.fonte_codigo
      LEFT JOIN LATERAL (SELECT detalhe, termo FROM relevancia.motivo
                          WHERE avaliacao_id = v.id AND codigo = v.motivo_principal ORDER BY ordem LIMIT 1) m ON true"""
FEED_NOVO = """
    SELECT avaliacao_id, fonte_codigo, url_fonte, fonte_nome, motivo_detalhe, motivo_termo, em_avaliacao
      FROM relevancia.feed"""

BORDAS = """
INSERT INTO nucleo.trabalho (fila, tipo, chave, payload, estado)
SELECT 'geral', 'relevancia.avaliar', 'borda:rel:' || id, jsonb_build_object('item_id', id),
       CASE WHEN n % 2 = 0 THEN 'pendente' ELSE 'em_execucao' END
  FROM (SELECT id, row_number() OVER (ORDER BY id) n FROM coleta.item ORDER BY id LIMIT 10) x;
INSERT INTO nucleo.trabalho (fila, tipo, chave, payload, estado)
VALUES ('geral', 'relevancia.reavaliar', 'borda:sem-item', '{}', 'pendente');
INSERT INTO nucleo.trabalho (fila, tipo, chave, payload, estado, ultima_causa)
SELECT 'ia', 'classificacao.classificar_llm', 'borda:llm:' || id, jsonb_build_object('item_id', id), 'falhou',
       'timeout'
  FROM (SELECT id FROM coleta.item ORDER BY id DESC LIMIT 5) x;
INSERT INTO nucleo.trabalho (fila, tipo, chave, payload, estado)
SELECT 'geral', 'classificacao.extrair', 'borda:ext:' || id, jsonb_build_object('item_id', id), 'pendente'
  FROM (SELECT id FROM coleta.item ORDER BY md5(id::text) LIMIT 5) x;
INSERT INTO classificacao.classificacao (item_id, numero, anterior_id, tipo, tributos, temas, vigencia_estado, origem,
                                         regras_versao, ator, justificativa)
SELECT c.item_id, 2, c.id, 'outro', c.tributos, c.temas, 'nao_identificada', 'humano', 'borda', 'borda',
       'reclassificação de borda'
  FROM classificacao.classificacao c WHERE c.numero = 1 ORDER BY md5(c.item_id::text) LIMIT 8;
INSERT INTO relevancia.avaliacao (item_id, numero, anterior_id, papel, origem, gatilho, camada, relevancia_camada,
                                  relevancia_final, motivo_principal, justificativa, data_avaliacao, classificacao_id,
                                  regras_versao, ator)
SELECT a.item_id, 2, a.id, a.papel, 'humano', 'reclassificacao', 'humano', 'alta', 'alta', 'reclassificacao_humana',
       'reavaliação de borda', a.data_avaliacao, a.classificacao_id, 'borda', 'borda'
  FROM relevancia.avaliacao a WHERE a.numero = 1 ORDER BY md5(a.item_id::text) LIMIT 8;
"""


@pytest.fixture
def volume_com_bordas(banco, tmp_path, monkeypatch):
    monkeypatch.chdir(RAIZ)
    monkeypatch.setenv("PAINEL_AMBIENTE", "demo")
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        with con.transaction():
            catalogo.sincronizar(con, RAIZ / "config" / "fontes.yaml", ator="teste", justificativa="carga de teste")
        demo.semear(con, ["003"], HOJE, armazenamento=Armazenamento(tmp_path / "arquivos"))
        volume.semear(con, HOJE, volume.ParametrosVolume(meses=1, oficiais_por_dia=6, complementares_por_dia=3))
    with nbanco.conectar(banco.url_admin, autocommit=True) as con:  # a semente de borda usa o administrador
        con.execute(BORDAS)
    return banco


def _diferenca(con, a: str, b: str) -> int:
    return con.execute(f"SELECT count(*) AS n FROM (({a}) EXCEPT ALL ({b})) x").fetchone()["n"]


@pytest.mark.parametrize("visao", sorted(ANTIGAS))
def test_visao_igual_a_definicao_antiga(volume_com_bordas, visao):
    with nbanco.conectar(volume_com_bordas.url_app, autocommit=True) as con:
        nova, antiga = f"SELECT * FROM {visao}", ANTIGAS[visao]
        assert con.execute(f"SELECT count(*) AS n FROM {visao}").fetchone()["n"] > 0
        assert _diferenca(con, nova, antiga) == 0
        assert _diferenca(con, antiga, nova) == 0


def test_colunas_do_feed_iguais_as_da_0015(volume_com_bordas):
    with nbanco.conectar(volume_com_bordas.url_app, autocommit=True) as con:
        assert _diferenca(con, FEED_NOVO, FEED_ANTIGO) == 0
        assert _diferenca(con, FEED_ANTIGO, FEED_NOVO) == 0
        k = con.execute(
            """SELECT count(*) FILTER (WHERE em_avaliacao) AS sim, count(*) FILTER (WHERE em_avaliacao IS NULL) AS nulos
                 FROM relevancia.feed"""
        ).fetchone()
        # 10 itens com avaliação ativa; o trabalho sem item_id não vira NULL (o EXISTS antigo dava false)
        assert (k["sim"], k["nulos"]) == (10, 0)


def test_segunda_versao_e_a_vigente(volume_com_bordas):
    with nbanco.conectar(volume_com_bordas.url_app, autocommit=True) as con:
        r = con.execute(
            """SELECT (SELECT count(*) FROM relevancia.vigente WHERE numero = 2) AS rel,
                      (SELECT count(*) FROM classificacao.vigente WHERE numero = 2) AS cla,
                      (SELECT count(*) FROM relevancia.vigente)
                        - (SELECT count(DISTINCT item_id) FROM relevancia.avaliacao) AS sobra"""
        ).fetchone()
        assert (r["rel"], r["cla"], r["sobra"]) == (8, 8, 0)


def test_app_continua_sem_escrita_nas_vigentes(volume_com_bordas):
    with nbanco.conectar(volume_com_bordas.url_app, autocommit=True) as con:
        for visao in ("relevancia.vigente", "classificacao.vigente"):
            pode = con.execute("SELECT has_table_privilege(current_user, %s, 'INSERT') AS p", (visao,)).fetchone()
            assert pode["p"] is False, visao
