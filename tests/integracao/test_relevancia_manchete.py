"""Manchete e impacto da IA no feed (PRESUMIDO(fis-d004-manchete-ia), D004-20) e motivo `lei_da_reforma` (D004-18):
migração 0034, gravação pela camada 2 (schema v2) e pelo trabalho do lote (itens da camada 1), leitura no feed e
na API. Semente 004 da demo, adaptador `fixo` (nunca o gateway real)."""

from __future__ import annotations

import json

import psycopg
import pytest

from painel import demo
from painel.coleta import catalogo
from painel.nucleo import banco as nbanco
from painel.nucleo import fila, tempo
from painel.nucleo.arquivos import Armazenamento
from painel.nucleo.ia.adaptadores.fixo import AdaptadorFixo
from painel.nucleo.ia.configuracao import carregar_tarefas
from painel.nucleo.ia.privacidade import GuardaPrivacidade
from painel.nucleo.ia.servico import ServicoIA
from painel.nucleo.tempo import RelogioSistema
from painel.relevancia import avaliacao, camada2, consultas, consumidor, persistencia
from painel.relevancia import config as rconfig
from painel.relevancia import manchete as rmanchete
from painel.relevancia.tipos import Motivo
from painel.web.api import esquemas
from tests.apoio.web import ClienteWeb, app_de_teste
from tests.integracao.perfil_aux import RAIZ

pytestmark = pytest.mark.integracao


@pytest.fixture
def semeado(banco, tmp_path, monkeypatch):
    monkeypatch.chdir(RAIZ)
    monkeypatch.setenv("PAINEL_AMBIENTE", "demo")
    arm = Armazenamento(tmp_path / "arquivos")
    hoje = tempo.hoje_local(RelogioSistema())
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        with con.transaction():
            catalogo.sincronizar(con, RAIZ / "config" / "fontes.yaml", ator="teste", justificativa="carga de teste")
        demo.semear(con, ["004"], hoje, armazenamento=arm)
    return banco, arm


def _con(banco) -> psycopg.Connection:
    return nbanco.conectar(banco.url_app, autocommit=True)


def _ctx(banco, arm, respostas: list[str]) -> fila.ContextoTrabalho:
    relogio = RelogioSistema()
    ia = ServicoIA(
        AdaptadorFixo(ambiente="dev", respostas=respostas),
        lambda: nbanco.conectar(banco.url_app),
        arm,
        relogio,
        carregar_tarefas(RAIZ / "config" / "ia.yaml"),
        GuardaPrivacidade(),
    )
    return fila.ContextoTrabalho(
        url_banco=banco.url_app,
        relogio=relogio,
        servicos={
            "ia": ia,
            "armazenamento": arm,
            "relevancia_config": rconfig.carregar(RAIZ / "config" / "relevancia.yaml"),
            "resumo_referencia": lambda con: "Resumo agregado das tabelas de referência: teste.",
        },
    )


def _vigente_por_camada(con, camada: str, relevancias=("alta", "media")) -> dict:
    v = con.execute(
        """SELECT v.* FROM relevancia.vigente v JOIN coleta.item i ON i.id = v.item_id
            WHERE v.camada = %s AND v.relevancia_final = ANY(%s) AND i.papel = 'oficial'
            ORDER BY v.item_id LIMIT 1""",
        (camada, list(relevancias)),
    ).fetchone()
    assert v is not None, f"semente 004 sem item oficial de camada {camada}"
    return v


def _enviado(con, arm, item_id: str) -> dict[str, str]:
    e = avaliacao.carregar_entrada(con, arm, item_id)
    return camada2.texto_norma(e.para_camada2(), rconfig.carregar(RAIZ / "config" / "relevancia.yaml"))


def _manchetes(con, item_id: str) -> list[dict]:
    return con.execute(
        "SELECT * FROM relevancia.manchete_ia WHERE item_id = %s ORDER BY id", (str(item_id),)
    ).fetchall()


# ---- migração 0034 --------------------------------------------------------------------------------------------------


def test_tabela_imutavel_e_lei_da_reforma_aceita(semeado):
    banco, _ = semeado
    with _con(banco) as con:
        v = _vigente_por_camada(con, "1")
        mid = rmanchete.gravar(
            con, item_id=str(v["item_id"]), avaliacao_id=str(v["id"]), classificacao_id=str(v["classificacao_id"]),
            origem="lote", m=rmanchete.Manchete("Manchete de teste", None, (("impacto", "numero_ausente"),)),
            adaptador="fixo",
        )  # fmt: skip
        with pytest.raises(psycopg.Error):
            con.execute("UPDATE relevancia.manchete_ia SET manchete = 'outra' WHERE id = %s", (mid,))
        with pytest.raises(psycopg.errors.CheckViolation):  # manchete acima de 110 caracteres
            con.execute(
                """INSERT INTO relevancia.manchete_ia (item_id, avaliacao_id, classificacao_id, origem, manchete,
                     adaptador) VALUES (%s, %s, %s, 'lote', %s, 'fixo')""",
                (v["item_id"], v["id"], v["classificacao_id"], "x" * 111),
            )
        # motivo novo aceito pela restrição da 0034
        nova = persistencia.NovaAvaliacao(
            item_id=str(v["item_id"]), titulo="t", papel="oficial", natureza="documento", linha_de_base=True,
            origem="regra", gatilho="reprocessamento", camada="1", relevancia_camada="alta", relevancia_final="alta",
            motivos=[Motivo("lei_da_reforma", "lei_da_reforma_fonte@relevancia-2", detalhe="fonte:planalto-lc214")],
            classificacao_id=str(v["classificacao_id"]), regras_versao="r", data_avaliacao=v["data_avaliacao"],
        )  # fmt: skip
        with con.transaction():
            assert persistencia.gravar(con, nova).gravou
        item = consultas.itens_por_id(con, [str(v["item_id"])])[str(v["item_id"])]
    assert item.motivo_codigo == "lei_da_reforma" and item.razoes[0] == "Lei da reforma (linha de base)"
    assert "Trilha Zona Franca" not in item.razoes


# ---- camada 2: manchete gravada junto da avaliação ------------------------------------------------------------------


def test_camada2_grava_manchete_e_api_expoe_com_origem_ia(semeado):
    banco, arm = semeado
    with _con(banco) as con:
        v = _vigente_por_camada(con, "2")
        item_id, classificacao_id = str(v["item_id"]), str(v["classificacao_id"])
        enviado = _enviado(con, arm, item_id)
    resposta = {
        "trechos": [enviado["titulo"]],
        "justificativa": "Muda regra que a ClearIT aplica nas notas de revenda.",
        "relevancia": "alta",
        "manchete": "Nova regra para as notas de revenda da ClearIT",
        "impacto": "Vale a partir de 31/12/2099; revise o cadastro.",  # número fora do título e do trecho
        "temas": [],
        "alteracoes": [],
    }
    ctx = _ctx(banco, arm, [json.dumps(resposta, ensure_ascii=False)])
    with _con(banco) as con, con.transaction():
        fila.enfileirar(
            con, fila="ia", tipo="relevancia.camada2", chave=f"teste-manchete:{item_id}",
            payload={"item_id": item_id, "classificacao_id": classificacao_id, "gatilho": "reprocessamento"},
            prioridade=30, agora=ctx.relogio.agora(),
        )  # fmt: skip
    t = fila.executar_um(ctx, "ia")
    assert t is not None and t.tipo == "relevancia.camada2"
    with _con(banco) as con:
        nova = persistencia.vigente(con, item_id)
        assert nova["numero"] == v["numero"] + 1 and (nova["prompt_versao"], nova["schema_versao"]) == (2, 2)
        [m] = _manchetes(con, item_id)
        assert (m["origem"], m["avaliacao_id"], m["prompt_versao"], m["schema_versao"]) == ("camada2", nova["id"], 2, 2)
        assert m["manchete"] == resposta["manchete"]
        assert (m["impacto"], m["impacto_descarte"]) == (None, "numero_ausente")
        item = consultas.itens_por_id(con, [item_id])[item_id]
    assert (item.manchete, item.impacto, item.manchete_origem) == (resposta["manchete"], None, "IA")
    api = esquemas.ItemFeed.model_validate(item).model_dump(mode="json")
    assert (api["manchete"], api["impacto"], api["manchete_origem"]) == (resposta["manchete"], None, "IA")

    c = ClienteWeb(app_de_teste(banco.url_app))
    assert c.entrar("ana").status_code == 200
    feed = c.get("/api/feed?aba=governo").json()
    no_feed = {i["item_id"]: i for i in feed["principais"] + feed["baixa"]}
    assert no_feed[item_id]["manchete"] == resposta["manchete"]
    assert no_feed[item_id]["manchete_origem"] == "IA"
    sem = [i for i in no_feed.values() if i["item_id"] != item_id]
    assert sem and all(i["manchete"] is None and i["manchete_origem"] is None for i in sem)


# ---- lote: itens decididos pela camada 1 ----------------------------------------------------------------------------


def test_camada1_enfileira_manchete_sem_marcar_em_avaliacao(semeado):
    banco, arm = semeado
    with _con(banco) as con:
        v = _vigente_por_camada(con, "1")
        item_id, classificacao_id = str(v["item_id"]), str(v["classificacao_id"])
    ctx = _ctx(banco, arm, [])
    with _con(banco) as con, con.transaction():
        fila.enfileirar(
            con, fila="geral", tipo="relevancia.avaliar", chave=f"teste-avaliar:{item_id}",
            payload={"item_id": item_id, "classificacao_id": classificacao_id, "gatilho": "reprocessamento"},
            prioridade=50, agora=ctx.relogio.agora(),
        )  # fmt: skip
    assert fila.executar_um(ctx, "geral").tipo == "relevancia.avaliar"
    with _con(banco) as con:
        trabalhos = con.execute(
            "SELECT * FROM nucleo.trabalho WHERE tipo = %s AND payload->>'item_id' = %s",
            (rmanchete.TIPO_TRABALHO, item_id),
        ).fetchall()
        assert len(trabalhos) == 1 and trabalhos[0]["chave"] == f"manchete:{item_id}:{classificacao_id}"
        assert trabalhos[0]["prioridade"] >= 70
        item = consultas.itens_por_id(con, [item_id])[item_id]
        assert "em_avaliacao" not in item.marcas  # o trabalho da manchete não muda a relevância
        # o comando de reprocessamento não duplica o que já está na fila
        pendentes_antes = con.execute(
            "SELECT count(*) AS n FROM nucleo.trabalho WHERE tipo = %s", (rmanchete.TIPO_TRABALHO,)
        ).fetchone()["n"]
        with con.transaction():
            criados = consumidor.enfileirar_manchetes_pendentes(con, agora=ctx.relogio.agora(), chave_extra=":cli")
        deste = con.execute(
            "SELECT count(*) AS n FROM nucleo.trabalho WHERE tipo = %s AND payload->>'item_id' = %s",
            (rmanchete.TIPO_TRABALHO, item_id),
        ).fetchone()["n"]
        total = con.execute(
            "SELECT count(*) AS n FROM nucleo.trabalho WHERE tipo = %s", (rmanchete.TIPO_TRABALHO,)
        ).fetchone()["n"]
    assert deste == 1 and criados >= 1  # outros itens alta/média da semente entram; este não
    assert total == pendentes_antes + criados


def test_lote_grava_manchete_e_nao_muda_a_relevancia(semeado):
    banco, arm = semeado
    with _con(banco) as con:
        v = _vigente_por_camada(con, "1")
        item_id, classificacao_id = str(v["item_id"]), str(v["classificacao_id"])
        enviado = _enviado(con, arm, item_id)
    resposta = {"trechos": [enviado["titulo"]], "manchete": "Suframa fixa critérios para bens de informática",
                "impacto": "Afeta as compras para revenda produzidas na Zona Franca."}  # fmt: skip
    ctx = _ctx(banco, arm, [json.dumps(resposta, ensure_ascii=False)])
    with _con(banco) as con, con.transaction():
        consumidor.enfileirar_manchete(
            con, item_id=item_id, classificacao_id=classificacao_id, agora=ctx.relogio.agora()
        )
    t = fila.executar_um(ctx, "ia")
    assert t is not None and t.tipo == rmanchete.TIPO_TRABALHO
    with _con(banco) as con:
        depois = persistencia.vigente(con, item_id)
        assert (depois["id"], depois["relevancia_final"]) == (v["id"], v["relevancia_final"])  # nada mudou
        [m] = _manchetes(con, item_id)
        assert (m["origem"], m["manchete"], m["impacto"]) == ("lote", resposta["manchete"], resposta["impacto"])
        assert (m["prompt_versao"], m["schema_versao"], m["adaptador"]) == (2, 2, "fixo")
        assert m["ia_chamada_id"] is not None
        # já tem manchete: não enfileira de novo, nem pelo comando
        with con.transaction():
            assert consumidor.enfileirar_manchete(
                con, item_id=item_id, classificacao_id=classificacao_id, agora=ctx.relogio.agora(), chave_extra=":2"
            ) is None  # fmt: skip
        item = consultas.itens_por_id(con, [item_id])[item_id]
    assert (item.manchete, item.impacto, item.manchete_origem) == (resposta["manchete"], resposta["impacto"], "IA")


def _trabalhos_manchete(con, item_id: str) -> list[dict]:
    return con.execute(
        "SELECT * FROM nucleo.trabalho WHERE tipo = %s AND payload->>'item_id' = %s ORDER BY id",
        (rmanchete.TIPO_TRABALHO, item_id),
    ).fetchall()


@pytest.mark.parametrize("vazia", [None, "null"])  # null do JSON ou o texto "null" gravado antes do b3824f3
def test_refazer_vazias_de_prompt_anterior_uma_vez_por_versao(semeado, vazia):
    """Adendo de 21/12/2026: `painel relevancia manchetes --refazer-vazias`. Sem apagar nem alterar linhas."""
    banco, arm = semeado
    cfg_ia = carregar_tarefas(RAIZ / "config" / "ia.yaml").tarefa(rmanchete.TAREFA)
    assert cfg_ia.prompt.versao == 2
    with _con(banco) as con:
        v = _vigente_por_camada(con, "1")
        item_id, classificacao_id = str(v["item_id"]), str(v["classificacao_id"])
        enviado = _enviado(con, arm, item_id)
        with con.transaction():  # tentativa antiga do lote (prompt v1) sem manchete
            con.execute(
                """INSERT INTO relevancia.manchete_ia (item_id, avaliacao_id, classificacao_id, origem, manchete,
                     impacto, prompt_versao, schema_versao, adaptador)
                   VALUES (%s, %s, %s, 'lote', %s, NULL, 1, 1, 'fixo')""",
                (item_id, v["id"], classificacao_id, vazia),
            )
        antiga = _manchetes(con, item_id)
        agora = RelogioSistema().agora()
        with con.transaction():  # sem a opção, a tentativa antiga impede (comportamento de sempre)
            consumidor.enfileirar_manchetes_pendentes(con, agora=agora, cfg_ia=cfg_ia, chave_extra=":a")
        assert _trabalhos_manchete(con, item_id) == []
        assert rmanchete.tem_manchete(con, item_id, classificacao_id)
        assert not rmanchete.tem_manchete(con, item_id, classificacao_id, versao_prompt=2)
        with con.transaction():
            criados = consumidor.enfileirar_manchetes_pendentes(con, agora=agora, cfg_ia=cfg_ia, chave_extra=":b",
                                                                refazer_vazias=True)  # fmt: skip
            # de novo, com os trabalhos ainda pendentes: não duplica
            assert consumidor.enfileirar_manchetes_pendentes(con, agora=agora, cfg_ia=cfg_ia, chave_extra=":c",
                                                             refazer_vazias=True) == 0  # fmt: skip
        [t] = _trabalhos_manchete(con, item_id)
        assert t["payload"] == {"item_id": item_id, "classificacao_id": classificacao_id, "versao_prompt": 2}
        na_fila = con.execute(
            "SELECT count(*) AS n FROM nucleo.trabalho WHERE fila = 'ia' AND estado = 'pendente'"
        ).fetchone()["n"]

    resposta = {"trechos": [enviado["titulo"]], "manchete": "Receita e CGIBS regulam a emissão de notas fiscais",
                "impacto": None}  # fmt: skip
    assert criados >= 1
    ctx = _ctx(banco, arm, [json.dumps(resposta, ensure_ascii=False)] * na_fila)  # outros itens da semente também
    while (feito := fila.executar_um(ctx, "ia")) is not None:
        assert feito.tipo == rmanchete.TIPO_TRABALHO
    with _con(banco) as con:
        linhas = _manchetes(con, item_id)
        assert linhas[: len(antiga)] == antiga  # nada apagado nem alterado
        nova = linhas[-1]
        assert (nova["origem"], nova["manchete"], nova["prompt_versao"]) == ("lote", resposta["manchete"], 2)
        item = consultas.itens_por_id(con, [item_id])[item_id]
        assert item.manchete == resposta["manchete"]  # a leitura pega a mais recente
        with con.transaction():  # já refeito nesta versão: nada novo
            assert consumidor.enfileirar_manchetes_pendentes(
                con, agora=RelogioSistema().agora(), cfg_ia=cfg_ia, chave_extra=":d", refazer_vazias=True
            ) == 0  # fmt: skip
        assert len(_trabalhos_manchete(con, item_id)) == 1


def test_refazer_vazias_nao_repete_vazia_da_versao_vigente(semeado):
    banco, _ = semeado
    cfg_ia = carregar_tarefas(RAIZ / "config" / "ia.yaml").tarefa(rmanchete.TAREFA)
    with _con(banco) as con:
        v = _vigente_por_camada(con, "1")
        item_id, classificacao_id = str(v["item_id"]), str(v["classificacao_id"])
        for versao, origem in ((2, "lote"), (1, "camada2")):  # vazia v2 do lote e vazia de outra origem contam
            rmanchete.gravar(con, item_id=item_id, avaliacao_id=str(v["id"]), classificacao_id=classificacao_id,
                             origem=origem, m=rmanchete.Manchete(None, None), adaptador="fixo",
                             prompt_versao=versao)  # fmt: skip
            assert rmanchete.tem_manchete(con, item_id, classificacao_id, versao_prompt=cfg_ia.prompt.versao)
        with con.transaction():
            consumidor.enfileirar_manchetes_pendentes(
                con, agora=RelogioSistema().agora(), cfg_ia=cfg_ia, refazer_vazias=True
            )
        assert _trabalhos_manchete(con, item_id) == []
    with pytest.raises(ValueError):
        consumidor.enfileirar_manchetes_pendentes(None, agora=None, refazer_vazias=True)  # type: ignore[arg-type]


def test_lote_envia_texto_proprio_da_manchete(semeado):
    """O texto enviado é o de `texto_para_manchete` (até `manchete.max_caracteres`), não os 1000 da camada 2."""
    banco, arm = semeado
    with _con(banco) as con:
        v = _vigente_por_camada(con, "1")
        item_id, classificacao_id = str(v["item_id"]), str(v["classificacao_id"])
        e = avaliacao.carregar_entrada(con, arm, item_id).para_camada2()
    esperado = rmanchete.texto_para_manchete(titulo=e.titulo, ementa=e.resumo, paginas=e.paginas, max_caracteres=6000)
    ctx = _ctx(banco, arm, [json.dumps({"trechos": [e.titulo], "manchete": None, "impacto": None})])
    real, enviados = ctx.servicos["ia"], []

    class _Espiao:
        tarefas = real.tarefas

        def executar(self, tarefa, **kw):
            enviados.append(kw["texto_norma"])
            return real.executar(tarefa, **kw)

    ctx.servicos["ia"] = _Espiao()
    with _con(banco) as con, con.transaction():
        consumidor.enfileirar_manchete(con, item_id=item_id, classificacao_id=classificacao_id,
                                       agora=ctx.relogio.agora())  # fmt: skip
    assert fila.executar_um(ctx, "ia").tipo == rmanchete.TIPO_TRABALHO
    assert enviados == [{"titulo": e.titulo, "texto": esperado or "(sem texto)"}]


def test_lote_com_trecho_inventado_registra_descarte(semeado):
    banco, arm = semeado
    with _con(banco) as con:
        v = _vigente_por_camada(con, "1")
        item_id, classificacao_id = str(v["item_id"]), str(v["classificacao_id"])
    resposta = {"trechos": ["Este trecho não existe no item."], "manchete": "Algo", "impacto": "Algo."}
    ctx = _ctx(banco, arm, [json.dumps(resposta)])
    with _con(banco) as con, con.transaction():
        consumidor.enfileirar_manchete(con, item_id=item_id, classificacao_id=classificacao_id,
                                       agora=ctx.relogio.agora())  # fmt: skip
    fila.executar_um(ctx, "ia")
    with _con(banco) as con:
        [m] = _manchetes(con, item_id)
        item = consultas.itens_por_id(con, [item_id])[item_id]
    assert (m["manchete"], m["impacto"]) == (None, None)
    assert (m["manchete_descarte"], m["impacto_descarte"]) == ("trecho_nao_encontrado", "trecho_nao_encontrado")
    assert (item.manchete, item.impacto, item.manchete_origem) == (None, None, None)


def test_valor_monetario_descartado_rn10():
    from painel.relevancia import manchete as m

    r = m.validar(
        "Receita estima perda de R$ 65,46 bi se reforma for adiada",
        "Perda de 65,46 bilhões para a União.",
        titulo="Adiar a reforma tira R$ 65,46 bilhões da União",
        trechos=["R$ 65,46 bilhões"],
    )
    assert r.manchete is None and r.descarte("manchete") == "valor_monetario"
    assert r.impacto is None and r.descarte("impacto") == "valor_monetario"
    ok = m.validar("Senado aprova CBS de 10,5% para 2027", None, titulo="CBS será de 10,5% em 2027", trechos=[])
    assert ok.manchete is not None and not ok.descartes


def test_texto_null_do_modelo_vira_ausencia():
    from painel.relevancia import manchete as m

    r = m.validar("null", " None ", titulo="Qualquer", trechos=[])
    assert r.manchete is None and r.impacto is None and not r.descartes
