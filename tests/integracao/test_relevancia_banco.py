"""Filtro de relevância no banco: migração 0015, persistência, consultas das telas, decisões humanas, consumidor e
semente da demo (15 itens fictícios pela lógica real, adaptador `fixo`)."""

from __future__ import annotations

import psycopg
import pytest

from painel import demo
from painel.coleta import catalogo
from painel.nucleo import banco as nbanco
from painel.nucleo import fila, tempo
from painel.nucleo.arquivos import Armazenamento
from painel.nucleo.tempo import RelogioSistema
from painel.relevancia import consultas, persistencia, reavaliacao, servico
from tests.integracao.perfil_aux import RAIZ

pytestmark = pytest.mark.integracao

TABELAS = ("avaliacao", "motivo", "trecho_ia", "descarte_ia", "sinalizacao", "decisao_sinalizacao", "sugestao_ia")
VISOES = ("vigente", "sinalizacao_pendente", "descartados", "sugestao_vigente", "feed")


@pytest.fixture
def semeado(banco, tmp_path, monkeypatch):
    """Banco com catálogo, Perfil v0 e a semente 004 aplicada no dia de hoje (São Paulo)."""
    monkeypatch.chdir(RAIZ)
    monkeypatch.setenv("PAINEL_AMBIENTE", "demo")
    arm = Armazenamento(tmp_path / "arquivos")
    hoje = tempo.hoje_local(RelogioSistema())
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        with con.transaction():
            catalogo.sincronizar(con, RAIZ / "config" / "fontes.yaml", ator="teste", justificativa="carga de teste")
        resultado = demo.semear(con, ["004"], hoje, armazenamento=arm)
    return banco, arm, hoje, resultado


def _con(banco) -> psycopg.Connection:
    return nbanco.conectar(banco.url_app, autocommit=True)


def _id(sufixo: str) -> str:
    from painel.demo import etapa_004

    y = next(y for y in etapa_004.carregar_dados().itens if y.id.startswith(sufixo))
    return str(demo.id_demo("004", y.id))


# ---- migração --------------------------------------------------------------------------------


def test_tabelas_imutaveis_e_visoes_so_leitura(banco):
    with _con(banco) as con:
        sql = "SELECT table_name FROM information_schema.tables WHERE table_schema = 'relevancia'"
        nomes = {r["table_name"] for r in con.execute(sql).fetchall()}
        assert set(TABELAS) | set(VISOES) <= nomes
        for visao in VISOES:
            for priv in ("INSERT", "UPDATE", "DELETE"):
                assert not con.execute(
                    "SELECT has_table_privilege(%s, %s) AS ok", (f"relevancia.{visao}", priv)
                ).fetchone()["ok"], (visao, priv)
            assert con.execute("SELECT has_table_privilege(%s, 'SELECT') AS ok", (f"relevancia.{visao}",)).fetchone()[
                "ok"
            ]
        with pytest.raises(psycopg.errors.InsufficientPrivilege), con.transaction():
            con.execute("UPDATE relevancia.avaliacao SET ator = 'x'")


def test_semente_recusada_fora_de_dev_e_demo(banco, monkeypatch, tmp_path):
    monkeypatch.setenv("PAINEL_AMBIENTE", "producao")
    with _con(banco) as con, pytest.raises(demo.SementeDemoRecusada):
        demo.semear(con, ["004"], tempo.hoje_local(RelogioSistema()), armazenamento=Armazenamento(tmp_path))


# ---- semente da demo -------------------------------------------------------------------------


def test_semente_cria_os_15_itens_conferidos_e_e_idempotente(semeado, monkeypatch):
    banco, arm, hoje, r = semeado
    assert r["004"]["itens_criados"] == 15 and r["004"]["sugestoes_criadas"] == 5
    with _con(banco) as con:
        n = con.execute("SELECT count(*) AS n FROM relevancia.avaliacao").fetchone()["n"]
        assert con.execute("SELECT count(*) AS n FROM relevancia.vigente").fetchone()["n"] == 15
        # camada 2 sempre com ia_chamada do adaptador fixo; camada 1 nunca chama o LLM (CA004-02, CA004-03)
        assert (
            con.execute(
                """SELECT count(*) AS n FROM relevancia.avaliacao a JOIN nucleo.ia_chamada c ON c.id = a.ia_chamada_id
                WHERE a.camada = '2' AND c.adaptador = 'fixo' AND c.resultado = 'valida'"""
            ).fetchone()["n"]
            >= 9
        )
        assert (
            con.execute(
                "SELECT count(*) AS n FROM relevancia.vigente WHERE camada = '1' AND ia_chamada_id IS NOT NULL"
            ).fetchone()["n"]
            == 0
        )
        # a demo não finge coleta: capturas `refiltragem` com metadado demo
        assert (
            con.execute(
                """SELECT count(*) AS n FROM coleta.captura
                    WHERE disparo <> 'refiltragem' OR NOT metadados @> '{"demo": true}'"""
            ).fetchone()["n"]
            == 0
        )
        r2 = demo.semear(con, ["004"], hoje, armazenamento=arm)
        assert r2["004"]["itens_criados"] == 0 and r2["004"]["sugestoes_criadas"] == 0
        assert con.execute("SELECT count(*) AS n FROM relevancia.avaliacao").fetchone()["n"] == n


def test_feed_ordem_por_regra_e_sugestao_nao_altera(semeado):  # D004-13
    banco, _, _, _ = semeado
    with _con(banco) as con:
        antes = consultas.feed(con, "todos")
        ordem = [(i.item_id, i.relevancia) for i in antes.principais]
        niveis = [{"alta": 0, "media": 1}[rel] for _, rel in ordem]
        assert niveis == sorted(niveis)
        assert all(i.relevancia == "baixa" for i in antes.baixa)
        # nova Sugestão da IA "prioritária" para o último item não muda nada
        ultimo = antes.principais[-1]
        v = persistencia.vigente(con, ultimo.item_id)
        con.execute(
            """INSERT INTO relevancia.sugestao_ia (item_id, avaliacao_id, resultado, atencao, justificativa, trechos,
                 adaptador) VALUES (%s, %s, 'ok', 'prioritaria', 'teste de ordem', ARRAY['x'], 'fixo')""",
            (ultimo.item_id, v["id"]),
        )
        depois = consultas.feed(con, "todos")
        assert [(i.item_id, i.relevancia) for i in depois.principais] == ordem
        assert depois.principais[-1].sugestao_ia.atencao == "prioritaria"
        noticia = next(i for i in depois.principais if i.papel == "complementar")
        assert "sinal_buscar_ato" in noticia.marcas and noticia.url_fonte.startswith("https://demo.invalid/")
        assert consultas.feed(con, "zona_franca").contagens["alta"] == 3


def test_descartados_e_detalhe(semeado):  # CA004-09, CA004-16
    banco, _, _, _ = semeado
    with _con(banco) as con:
        d = consultas.descartados(con)
        assert [x.item_id for x in d.sinalizados] == [_id("12")]
        s = d.sinalizados[0].sinalizacao
        assert (s["regra"], s["relevancia_indicada"], s["dias_ate_data"]) == ("RN22", "alta", s["dias_ate_data"])
        assert s["motivo_descarte"] == "exclusao:emissao_simples_mei" and s["trecho_data"]
        assert {x.motivo for x in d.descartados} == {"exclusao:combustiveis", "sem_termos_da_reforma", "camada2"}
        assert all(x.relevancia == "nao_se_aplica" for x in d.descartados)
        det = consultas.detalhe_item(con, _id("06"))
        assert det.item.tipo_data == "producao" and det.motivos[0]["codigo"] == "alteracao_vigencia_90d"
        assert any(t.startswith("O campo cClassTrib") for t in det.trechos_ia)
        assert det.sugestao_ia.demo and det.avaliacao["versoes"]["adaptador"] == "fixo"
        assert {x["tipo"] for x in det.classificacao["datas"]} == {"homologacao", "producao"}
        # nenhuma sinalização vira evento (CA004-16)
        assert (
            con.execute(
                """SELECT count(*) AS n FROM nucleo.evento
                    WHERE tipo LIKE 'relevancia.%' AND tipo <> 'relevancia.avaliada'"""
            ).fetchone()["n"]
            == 0
        )


# ---- decisões humanas e reavaliação ----------------------------------------------------------


def test_confirmar_descarte_nao_volta_na_reavaliacao(semeado):  # CA004-18
    banco, _, hoje, _ = semeado
    ator = servico.AtorCli("bianca")
    item = _id("12")
    with _con(banco) as con:
        v = persistencia.vigente(con, item)
        with pytest.raises(servico.DecisaoInvalida):
            servico.confirmar_descarte(con, ator, item, v["id"], "  ")
        servico.confirmar_descarte(con, ator, item, v["id"], "Emissão pelo Simples não interessa à ClearIT.")
        assert consultas.descartados(con).sinalizados == []
        reavaliacao.reavaliar_prazos(con, hoje)
        assert consultas.descartados(con).sinalizados == []
        aud = con.execute(
            "SELECT operacao, item_id::text FROM nucleo.auditoria WHERE entidade = 'relevancia.avaliacao'"
        ).fetchall()
        assert [(a["operacao"], a["item_id"]) for a in aud] == [("confirmar_descarte", item)]


def test_reclassificar_cria_versao_humana_auditada_e_publica(semeado):  # CA004-10, CA004-19
    banco, _, hoje, _ = semeado
    ator = servico.AtorCli("katiane")
    item = _id("11")
    with _con(banco) as con:
        v = persistencia.vigente(con, item)
        with pytest.raises(persistencia.ConflitoDeVersao):
            servico.reclassificar(con, ator, item, v["numero"] - 1 if v["numero"] > 1 else 99, "media",
                                  "Há contratos com distribuidora.", hoje=hoje)  # fmt: skip
        servico.reclassificar(con, ator, item, v["numero"], "media", "Há contratos com distribuidora.", hoje=hoje)
        nova = persistencia.vigente(con, item)
        assert (nova["origem"], nova["camada"], nova["relevancia_final"]) == ("humano", "humano", "media")
        ev = con.execute(
            "SELECT payload FROM nucleo.evento WHERE tipo = 'relevancia.avaliada' ORDER BY id DESC LIMIT 1"
        ).fetchone()["payload"]
        assert (ev["relevancia_anterior"], ev["relevancia_final"], ev["gatilho"]) == (
            "nao_se_aplica", "media", "reclassificacao")  # fmt: skip
        # a reavaliação parte da base humana e não grava por cima sem mudança
        reavaliacao.reavaliar_prazos(con, hoje)
        assert persistencia.vigente(con, item)["origem"] == "humano"


def test_consumidor_nao_reavalia_o_que_a_semente_ja_avaliou(semeado):
    banco, arm, _, _ = semeado
    import painel.relevancia.consumidor  # noqa: F401  (registra consumidor e tarefas)
    from painel import trabalhador

    ctx = fila.ContextoTrabalho(url_banco=banco.url_app, relogio=RelogioSistema(), servicos={"armazenamento": arm})
    with _con(banco) as con:
        n = con.execute("SELECT count(*) AS n FROM relevancia.avaliacao").fetchone()["n"]
    trabalhador.consumir_uma_vez(ctx)
    feitos = 0
    while fila.executar_um(ctx, "geral") is not None:
        feitos += 1
    assert feitos == 15
    with _con(banco) as con:
        assert con.execute("SELECT count(*) AS n FROM relevancia.avaliacao").fetchone()["n"] == n
        assert (
            con.execute(
                "SELECT count(*) AS n FROM nucleo.trabalho WHERE tipo LIKE 'relevancia.%' AND estado <> 'concluido'"
            ).fetchone()["n"]
            == 0
        )


def test_semente_no_dia_da_demo_eleva_pela_reavaliacao(banco, tmp_path, monkeypatch):  # CA004-08, D004-13
    from datetime import date

    monkeypatch.chdir(RAIZ)
    monkeypatch.setenv("PAINEL_AMBIENTE", "demo")
    with _con(banco) as con:
        with con.transaction():
            catalogo.sincronizar(con, RAIZ / "config" / "fontes.yaml", ator="teste", justificativa="carga de teste")
        demo.semear(con, ["004"], date(2026, 12, 1), armazenamento=Armazenamento(tmp_path))
        v = persistencia.vigente(con, _id("05"))
        assert (v["numero"], v["relevancia_final"], v["gatilho"], v["dias_ate_data"]) == (
            2, "alta", "reavaliacao_diaria", 30)  # fmt: skip
        ev = con.execute(
            """SELECT chave_agrupamento, payload FROM nucleo.evento WHERE tipo = 'relevancia.avaliada'
                AND payload->>'item_id' = %s ORDER BY id DESC LIMIT 1""",
            (_id("05"),),
        ).fetchone()
        assert ev["payload"]["relevancia_anterior"] == "media"
        assert ev["chave_agrupamento"] == "relevancia:reavaliacao:2026-12-01:2026-12-31"


def test_razoes_e_trechos_dos_15_itens(semeado):  # "você precisa ver isso porque…", por código
    from painel.demo import etapa_004

    banco, _, _, _ = semeado
    ids = [str(demo.id_demo("004", y.id)) for y in etapa_004.carregar_dados().itens]
    assert len(ids) == 15
    with _con(banco) as con:
        f = consultas.feed(con, "todos")
        for i in f.principais + f.baixa:
            assert 1 <= len(i.razoes) <= 3 and len(i.trechos) <= 2
            assert i.capturado_em is not None and i.fonte_orgao
        por_id = consultas.itens_por_id(con, ids)
        assert set(por_id) == set(ids)
        for item_id in ids:
            det = consultas.detalhe_item(con, item_id)
            item = det.item
            assert item == por_id[item_id]
            assert 1 <= len(item.razoes) <= 3, item.titulo
            assert all("R$" not in s for s in item.razoes)
            # oficial avaliado como relevante: há citação da fonte (motivo, IA ou data). Descartes como "sem termos
            # da reforma" não têm o que citar.
            if item.papel == "oficial" and det.motivos and item.relevancia != "nao_se_aplica":
                assert item.trechos, item.titulo
            assert item.diagnostico_id is None and item.diagnostico_estado is None  # a 004 não gera diagnóstico
        zf = consultas.detalhe_item(con, _id("06"))
        assert zf.item.trechos and zf.item.razoes[0].startswith(("Alteração estrutural", "Prazo vencido"))
        descartados_ia = [
            i for i in por_id.values() if i.relevancia == "nao_se_aplica" and i.motivo_codigo == "camada2"
        ]
        assert descartados_ia and all(i.razoes[0].startswith("Fora do interesse") for i in descartados_ia)
