"""Feeds da spec 008 (T03): Governo × Mercado (CA008-02), efeito do aprovado (CA008-14), proposição do Congresso
(CA008-15) e filtros por fonte, relevância e efeito (CA008-22), sobre as sementes 004 → 005 → 006 → 008."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest

from painel import demo
from painel.coleta import catalogo
from painel.nucleo import banco as nbanco
from painel.nucleo import tempo
from painel.nucleo.arquivos import Armazenamento
from painel.nucleo.tempo import RelogioFalso
from painel.relevancia import consultas
from tests.apoio.web import INICIO, ClienteWeb, app_de_teste
from tests.integracao.auxiliares import criar_captura, criar_fonte
from tests.integracao.perfil_aux import RAIZ

pytestmark = pytest.mark.integracao

HOJE = tempo.hoje_local(RelogioFalso(INICIO))
AVISO = "Fonte complementar — não fundamenta diagnóstico"


@pytest.fixture
def semeado(banco, tmp_path, monkeypatch):
    monkeypatch.chdir(RAIZ)
    monkeypatch.setenv("PAINEL_AMBIENTE", "demo")
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        with con.transaction():
            catalogo.sincronizar(con, RAIZ / "config" / "fontes.yaml", ator="teste", justificativa="carga de teste")
        demo.semear(con, ["006", "008"], HOJE, armazenamento=Armazenamento(tmp_path / "arquivos"))
    return banco


@pytest.fixture
def semeado_sem_006(banco, tmp_path, monkeypatch):
    """Sem a etapa 006: nenhum diagnóstico decidido, e o teste aprova o `a_avaliar` (a 006 o descarta)."""
    monkeypatch.chdir(RAIZ)
    monkeypatch.setenv("PAINEL_AMBIENTE", "demo")
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        with con.transaction():
            catalogo.sincronizar(con, RAIZ / "config" / "fontes.yaml", ator="teste", justificativa="carga de teste")
        demo.semear(con, ["008"], HOJE, armazenamento=Armazenamento(tmp_path / "arquivos"))
    return banco


def _cliente(banco, usuario="ana") -> ClienteWeb:
    c = ClienteWeb(app_de_teste(banco.url_app))
    assert c.entrar(usuario).status_code == 303
    return c


def _itens(dados: dict) -> list[dict]:
    return dados["principais"] + dados["baixa"]


def _ids_do_feed(con, where: str, params: tuple = ()) -> set[str]:
    return {
        str(r["item_id"]) for r in con.execute(f"SELECT item_id FROM relevancia.feed WHERE {where}", params).fetchall()
    }


def test_ca008_02_cada_item_so_no_feed_do_seu_papel(semeado):
    c = _cliente(semeado)
    governo, mercado = c.get("/api/feed?aba=governo").json(), c.get("/api/feed?aba=mercado").json()
    ids_g, ids_m = {i["item_id"] for i in _itens(governo)}, {i["item_id"] for i in _itens(mercado)}
    assert ids_g and ids_m and not ids_g & ids_m
    assert all(i["papel"] == "oficial" and i["ato_oficial"] is None for i in _itens(governo))
    assert all(i["papel"] == "complementar" and i["ato_oficial"] in ("encontrado", "buscando") for i in _itens(mercado))
    assert all(i["efeito"] is None for i in _itens(mercado))  # efeito só no Governo
    html = c.get("/feed?aba=mercado").text
    assert html.count(AVISO) >= len(mercado["principais"])  # aviso em cada cartão (e no topo)


def test_ato_oficial_encontrado_pelo_vinculo(semeado):
    with nbanco.conectar(semeado.url_app, autocommit=True) as con:
        noticia = con.execute(
            "SELECT id, captura_id FROM coleta.item WHERE papel = 'complementar' ORDER BY id LIMIT 1"
        ).fetchone()
        oficial = con.execute("SELECT id FROM coleta.item WHERE papel = 'oficial' ORDER BY id LIMIT 1").fetchone()
        con.execute(
            "INSERT INTO coleta.vinculo (item_origem_id, item_destino_id, motivo, captura_id) "
            "VALUES (%s, %s, 'mesma_chave', %s)",
            (noticia["id"], oficial["id"], noticia["captura_id"]),
        )
        item = consultas.itens_por_id(con, [str(noticia["id"])])[str(noticia["id"])]
    assert item.ato_oficial == "encontrado" and item.ato_oficial_item_id == str(oficial["id"])


def _aprovar_o_a_avaliar(con) -> str:
    """A semente da 005 tem um diagnóstico `a_avaliar` com pendências; aprova-o (se a 006 ainda não o decidiu)."""
    linha = con.execute(
        """SELECT v.diagnostico_id, v.id AS versao_id, v.item_id FROM diagnostico.vigente v
             JOIN diagnostico.situacao s ON s.pedido_id = v.pedido_id
            WHERE v.efeito = 'a_avaliar' AND s.estado_revisao IS DISTINCT FROM 'descartado'
            ORDER BY v.criado_em LIMIT 1"""
    ).fetchone()
    con.execute(
        """INSERT INTO revisao.decisao (diagnostico_id, versao_decidida_id, item_id, decisao, justificativa, ator)
           VALUES (%s, %s, %s, 'aprovado', 'Aprovado no teste da T03 da 008', 'teste')
           ON CONFLICT (diagnostico_id) DO NOTHING""",
        (linha["diagnostico_id"], linha["versao_id"], linha["item_id"]),
    )
    return str(linha["item_id"])


def test_ca008_14_efeito_do_aprovado_e_filtro_por_efeito(semeado_sem_006):
    semeado = semeado_sem_006
    with nbanco.conectar(semeado.url_app, autocommit=True) as con:
        a_avaliar = _aprovar_o_a_avaliar(con)
        aprovados = {
            str(r["item_id"]): r["efeito"]
            for r in con.execute(
                """SELECT v.item_id, v.efeito FROM diagnostico.vigente v
                     JOIN diagnostico.situacao s ON s.pedido_id = v.pedido_id
                    WHERE s.estado_revisao IN ('aprovado', 'ajustado')"""
            ).fetchall()
        }
        pendentes = _ids_do_feed(
            con,
            """item_id IN (SELECT v.item_id FROM diagnostico.vigente v
                             JOIN diagnostico.situacao s ON s.pedido_id = v.pedido_id
                            WHERE s.estado_revisao = 'aguardando_revisao')""",
        )
    c = _cliente(semeado)
    governo = {i["item_id"]: i for i in _itens(c.get("/api/feed?aba=governo").json())}
    assert governo[a_avaliar]["efeito"] == "a_avaliar" and governo[a_avaliar]["pendencias_efeito"]
    for item_id, efeito in aprovados.items():
        if item_id in governo:
            assert governo[item_id]["efeito"] == efeito
    assert all(governo[i]["efeito"] is None for i in pendentes if i in governo)  # não aprovado: sem efeito
    for efeito in set(aprovados.values()):
        filtrado = _itens(c.get(f"/api/feed?aba=governo&efeito={efeito}").json())
        assert filtrado and {i["item_id"] for i in filtrado} <= {k for k, v in aprovados.items() if v == efeito}
    html = c.get("/feed?aba=governo&efeito=a_avaliar").text
    assert "Efeito (diagnóstico aprovado):" in html and "A avaliar" in html
    assert c.get("/api/feed?aba=mercado&efeito=negativo").status_code == 422


def test_ca008_22_filtro_por_fonte_e_relevancia_nos_dois_feeds(semeado):
    c = _cliente(semeado)
    fontes = {}
    with nbanco.conectar(semeado.url_app, autocommit=True) as con:
        for aba, papel in (("governo", "oficial"), ("mercado", "complementar")):
            fontes[aba] = [f["codigo"] for f in c.get(f"/api/feed?aba={aba}").json()["fontes"]]
            assert fontes[aba], aba
            for fonte in fontes[aba]:
                for nivel in ("alta", "media"):
                    r = c.get(f"/api/feed?aba={aba}&fonte={fonte}&relevancia={nivel}")
                    assert r.status_code == 200, r.text
                    obtidos = {i["item_id"] for i in _itens(r.json())}
                    esperados = _ids_do_feed(
                        con, "papel = %s AND fonte_codigo = %s AND relevancia = %s", (papel, fonte, nivel)
                    )
                    assert obtidos == esperados, (aba, fonte, nivel)
                    assert all(i["relevancia"] == nivel for i in _itens(r.json()))
    assert c.get("/api/feed?aba=governo&fonte=nao-existe").status_code == 422
    assert c.get("/api/feed?aba=governo&relevancia=urgente").status_code == 422
    tela = c.get(f"/feed?aba=governo&fonte={fontes['governo'][0]}&relevancia=alta")
    assert tela.status_code == 200 and 'name="fonte"' in tela.text and 'name="efeito"' in tela.text
    assert 'name="efeito"' not in c.get("/feed?aba=mercado").text


def test_ca008_15_proposicao_com_selo_situacao_e_evento(semeado):
    """A semente não tem proposição; cria uma da Câmara com tramitação e confere o que o feed monta para ela."""
    agora = datetime(2026, 11, 20, 18, tzinfo=UTC)
    with nbanco.conectar(semeado.url_app, autocommit=True) as con:
        fv = criar_fonte(
            con,
            "camara-teste-008",
            papel="complementar",
            tipo="api_legislativo",
            url="https://camara.invalid/api",
            parametros={"casa": "camara"},
        )
        cap = criar_captura(con, fv, capturada_em=agora)
        with con.transaction():
            item = con.execute(
                """INSERT INTO coleta.item (papel, natureza, trilha, titulo, captura_id)
                   VALUES ('complementar', 'proposicao', 'geral', 'PLP 108/2024', %s) RETURNING id""",
                (cap,),
            ).fetchone()["id"]
            oc = con.execute(
                """INSERT INTO coleta.ocorrencia (item_id, fonte_versao_id, fonte_codigo, captura_id, url,
                     titulo_na_fonte, publicado_em, capturado_em, metadados)
                   VALUES (%s, %s, 'camara-teste-008', %s, 'https://camara.invalid/2001', 'PLP 108/2024', %s, %s,
                           '{}') RETURNING id""",
                (item, fv, cap, agora, agora),
            ).fetchone()["id"]
            for n, (quando, situacao, descricao, relevante) in enumerate(
                [
                    ("2026-11-01T10:00Z", "Apresentado", "Apresentação", False),
                    ("2026-11-20T18:00Z", "Aprovada", "Aprovado em Plenário o substitutivo", True),
                ],
                start=1,
            ):
                con.execute(
                    """INSERT INTO coleta.evento_tramitacao (item_id, ocorrencia_id, id_externo, ocorrido_em, situacao,
                         descricao, relevante, regra_versao, captura_id)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, 'teste', %s)""",
                    (item, oc, str(n), quando, situacao, descricao, relevante, cap),
                )
        extra = consultas._complementos(con, [{"item_id": item, "avaliacao_id": uuid.uuid4()}])[str(item)]
    congresso = extra["congresso"]
    assert congresso.situacao == "Aprovada" and congresso.evento == "Aprovado em Plenário o substitutivo"
    assert congresso.evento_em is not None
    assert "ato_oficial_item_id" not in extra  # sem vínculo: "buscando"
