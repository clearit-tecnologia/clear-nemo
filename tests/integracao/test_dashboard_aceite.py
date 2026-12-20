"""Testes de aceite dos blocos que a demo já implementou, pela API (spec 008, T13): CA008-07, 12, 17, 18, 19 e 23.

Semente 003 → 004 → 005 → 006 → 008 e cenários montados direto no banco (falha de coleta, fonte suspensa, falha de
extração, item em avaliação, linha de base). O React tem os testes equivalentes em `web/src/testes`.
"""

from __future__ import annotations

import json
import uuid

import pytest

from painel import demo
from painel.coleta import catalogo
from painel.demo import etapa_008
from painel.nucleo import banco as nbanco
from painel.nucleo import tempo
from painel.nucleo.arquivos import Armazenamento
from painel.nucleo.tempo import RelogioFalso
from tests.apoio.texto_sistema import texto_do_sistema_json
from tests.apoio.web import INICIO, URL_BASE, ClienteWeb, app_de_teste
from tests.integracao.perfil_aux import RAIZ

pytestmark = pytest.mark.integracao

HOJE = tempo.hoje_local(RelogioFalso(INICIO))
ALTA = str(etapa_008.item_id(etapa_008.ID_ALTA))


@pytest.fixture
def semeado(banco, tmp_path, monkeypatch):
    monkeypatch.chdir(RAIZ)
    monkeypatch.setenv("PAINEL_AMBIENTE", "demo")
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        with con.transaction():
            catalogo.sincronizar(con, RAIZ / "config" / "fontes.yaml", ator="teste", justificativa="carga de teste")
        demo.semear(con, ["006", "008"], HOJE, armazenamento=Armazenamento(tmp_path / "arquivos"))
    return banco


def _cliente(banco, usuario: str = "ana") -> ClienteWeb:
    c = ClienteWeb(app_de_teste(banco.url_app))
    assert c.entrar(usuario).status_code == 200
    return c


def _post(c: ClienteWeb, url: str, corpo: dict):
    return c.post(url, json=corpo, headers={"Origin": URL_BASE, "X-CSRF-Token": c.csrf_token})


def _admin(banco):
    con = nbanco.conectar(banco.url_admin, autocommit=True)
    con.execute("SET session_replication_role = replica")  # cenário: as tabelas das features são imutáveis
    return con


def _captura_com_falha(con, fonte: str) -> int:
    versao = con.execute("SELECT max(id) AS id FROM coleta.fonte_versao WHERE fonte_codigo = %s", (fonte,)).fetchone()
    return con.execute(
        """INSERT INTO coleta.captura (fonte_versao_id, fonte_codigo, url, disparo, iniciada_em, capturada_em,
                                       resultado, tipo_falha, duracao_ms)
           VALUES (%s, %s, 'https://teste.invalid/', 'manual', now(), now(), 'falha', 'acesso_negado', 10)
           RETURNING id""",
        (versao["id"], fonte),
    ).fetchone()["id"]


def _fontes(con) -> list[str]:
    return [r["codigo"] for r in con.execute("SELECT codigo FROM coleta.fonte_saude WHERE ativa ORDER BY codigo")]


def _itens_avaliados(con, relevancia: str) -> list[str]:
    return [
        str(r["item_id"])
        for r in con.execute(
            """SELECT f.item_id FROM relevancia.feed f WHERE f.relevancia = %s AND f.papel = 'oficial'
                AND NOT f.linha_de_base ORDER BY f.item_id""",
            (relevancia,),
        )
    ]


# ---- CA008-07: "Atualizado em" e aviso de falha em todas as telas ---------------------------------------------


def _rotas_com_atualizacao(c: ClienteWeb) -> list[str]:
    tema = c.get("/api/dashboard").json()["temas"]["cartoes"][0]["codigo"]
    return [
        "/api/estado",
        "/api/dashboard",
        "/api/prioridades",
        "/api/vigencias",
        "/api/zona-franca",
        f"/api/temas/{tema}",
        "/api/pendencias/vigencia_nao_identificada",
    ]


def test_ca008_07_atualizado_em_e_aviso_de_falha_em_todas(semeado):
    c = _cliente(semeado)
    rotas = _rotas_com_atualizacao(c)
    with nbanco.conectar(semeado.url_app, autocommit=True) as con:
        antes = con.execute("SELECT * FROM coleta.ultima_atualizacao").fetchone()
    for url in rotas:
        a = c.get(url).json()["atualizacao"]
        assert a["ha_fonte_com_falha"] is False, url
        assert (a["atualizado_em"] is None) is (antes["atualizado_em"] is None), url

    with _admin(semeado) as con:
        fonte = _fontes(con)[0]
        _captura_com_falha(con, fonte)
    for url in rotas:
        a = c.get(url).json()["atualizacao"]
        assert a["ha_fonte_com_falha"] is True and a["fontes_com_falha"] >= 1, url
    saude = {f["codigo"]: f for f in c.get("/api/dashboard").json()["saude"]["fontes"]}
    assert saude[fonte]["estado"] == "com_falha" and saude[fonte]["tipo_falha_atual"] == "acesso_negado"


# ---- CA008-12: perfil leitura ------------------------------------------------------------------------------------


def test_ca008_12_leitura_sem_pendencias_e_sem_decisao(semeado):
    leo = _cliente(semeado, "leo")
    d = leo.get("/api/dashboard").json()
    assert d["pendencias"] is None
    assert "reclassificar" not in leo.get("/api/sessao").json()["permissoes"]
    assert leo.get("/api/pendencias/vigencia_nao_identificada").status_code == 403
    # POST direto às rotas das features: 403 (010), mesmo com CSRF válido
    diag = d["prioridades"]["linhas"][0]
    corpo = {"relevancia": "baixa", "justificativa": "x" * 20, "numero_base": 1}
    assert _post(leo, f"/api/itens/{ALTA}/reclassificar", corpo).status_code == 403
    if diag["tipo"] == "diagnostico":
        assert _post(leo, f"/api/revisao/{diag['ref_id']}/aprovar", {}).status_code == 403


# ---- CA008-17: pendências de processamento -----------------------------------------------------------------------


def test_ca008_17_cada_contagem_leva_a_lista(semeado):
    with nbanco.conectar(semeado.url_app, autocommit=True) as con:
        oficiais = _itens_avaliados(con, "media") + _itens_avaliados(con, "baixa")
        fila = {r["item_id"] for r in con.execute("SELECT item_id FROM classificacao.fila_revisao")}
    livres = [i for i in oficiais if uuid.UUID(i) not in fila]
    with _admin(semeado) as con:
        # a semente 008 já tem um item com vigência não identificada na fila
        extraiu = livres[0]
        con.execute(
            """INSERT INTO classificacao.extracao (item_id, origem_texto, metodo, extrator_versao, resultado,
                 tipo_falha) VALUES (%s, 'documento', 'pdf_ocr', 'teste-1', 'falha', 'texto_nao_extraivel')""",
            (extraiu,),
        )
        fonte = _fontes(con)[0]
        cap = _captura_com_falha(con, fonte)
        con.execute(
            """INSERT INTO coleta.suspensao (fonte_codigo, tipo_falha, motivo, captura_id, criada_em)
               VALUES (%s, 'acesso_negado', 'bloqueio', %s, now())""",
            (fonte, cap),
        )
    ana = _cliente(semeado)
    p = ana.get("/api/dashboard").json()["pendencias"]
    assert p["extracao_falhou"] >= 1 and p["fontes_suspensas"] == 1 and p["fila"]["vigencia_nao_identificada"] >= 1
    contagens = {**p["fila"], **{k: v for k, v in p.items() if isinstance(v, int)}}
    for tipo, n in contagens.items():
        href = p["links"].get(tipo)
        assert href, f"contagem sem destino: {tipo}"
        if href.startswith("#"):
            assert href == "#bloco-saude"
            continue
        assert href == f"/pendencias/{tipo}"
        lista = ana.get(f"/api{href}")
        assert lista.status_code == 200, (tipo, lista.text)
        assert len(lista.json()["itens"]) == n, tipo
    falhou = ana.get("/api/pendencias/extracao_falhou").json()["itens"]
    alvo = next(i for i in falhou if i["item_id"] == extraiu)
    assert alvo["href"] == f"/itens/{extraiu}" and alvo["detalhe"] == "texto_nao_extraivel"
    suspensa = next(f for f in ana.get("/api/dashboard").json()["saude"]["fontes"] if f["codigo"] == fonte)
    assert suspensa["estado"] == "suspensa"
    assert ana.get("/api/pendencias/nao-existe").status_code == 404


# ---- CA008-18: em avaliação no Feed Governo ------------------------------------------------------------------


def test_ca008_18_em_avaliacao_no_feed_e_fora_da_contagem(semeado):
    ana = _cliente(semeado)
    antes = ana.get("/api/dashboard").json()["feed"]["governo"]
    with nbanco.conectar(semeado.url_app, autocommit=True) as con:
        alta = _itens_avaliados(con, "alta")
    em_avaliacao = alta[-1]
    with _admin(semeado) as con:
        con.execute(
            """INSERT INTO nucleo.trabalho (fila, tipo, chave, payload)
               VALUES ('geral', 'relevancia.avaliar', %s, %s)""",
            (f"teste:{em_avaliacao}", json.dumps({"item_id": em_avaliacao})),
        )
    depois = ana.get("/api/dashboard").json()["feed"]["governo"]
    assert depois["contagens"]["alta"] == antes["contagens"]["alta"] - 1
    assert depois["contagens"]["em_avaliacao"] == antes["contagens"]["em_avaliacao"] + 1
    feed = ana.get("/api/feed?aba=governo").json()
    todos = {i["item_id"]: i for i in feed["principais"]}
    assert "em_avaliacao" in todos[em_avaliacao]["marcas"]  # o selo "em avaliação"
    outros = [todos[i] for i in alta if i != em_avaliacao and i in todos]
    assert outros and all("em_avaliacao" not in i["marcas"] for i in outros)


# ---- CA008-19: linha de base ---------------------------------------------------------------------------------


def test_ca008_19_linha_de_base_recolhida_e_fora_das_prioridades(semeado):
    ana = _cliente(semeado)
    # linha de base não gera diagnóstico nem ação (D002-10): o cenário usa itens que ainda não estão nas Prioridades
    ja = {ln["item_id"] for ln in ana.get("/api/prioridades").json()["prioridades"]["linhas"]}
    with nbanco.conectar(semeado.url_app, autocommit=True) as con:
        base = [i for i in _itens_avaliados(con, "media") + _itens_avaliados(con, "baixa") if i not in ja][:3]
    assert len(base) == 3
    with _admin(semeado) as con:
        con.execute("UPDATE coleta.item SET linha_de_base = true WHERE id = ANY(%s::uuid[])", (base,))
    d = ana.get("/api/dashboard").json()
    assert d["feed"]["governo"]["linha_de_base"] == 3
    assert ALTA in {i["item_id"] for i in ana.get("/api/feed?aba=governo").json()["principais"]}
    assert not set(base) & {ln["item_id"] for ln in d["prioridades"]["linhas"]}
    for cartao in d["temas"]["cartoes"]:
        itens = ana.get(f"/api/temas/{cartao['codigo']}").json()["itens"]
        assert not set(base) & {n["item"]["item_id"] for n in itens}, cartao["codigo"]


# ---- CA008-23: resumo do dia ---------------------------------------------------------------------------------


def test_ca008_23_uma_frase_por_novidade_com_link_e_sem_rs(semeado):
    corpo = _cliente(semeado).get("/api/resumo-do-dia?todas=true").json()
    frases = corpo["frases"]
    assert "R$" not in texto_do_sistema_json(frases)
    novos = [f for f in frases if "item_novo" in f["tipos"] and f["urgencia"] == "alta"]
    acoes = [f for f in frases if "acao" in f["tipos"]]
    assert len(novos) >= 2 and acoes
    assert len({f["item_id"] for f in novos}) == len(novos)  # uma frase por item (o que é do mesmo item é juntado)
    for f in novos + acoes:
        assert f["acao"]["href"].startswith(("/itens/", "/revisao/", "/acoes/")) and f["acao"]["rotulo"], f["texto"]
