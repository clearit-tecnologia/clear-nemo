"""API JSON (`/api/*`) sobre a semente completa da demo: sessão, estado, dashboard, feed, item, Descartados,
decisões da 004 e o Resumo do dia; erros em JSON pt-BR (401, 403 perfil/csrf, 404, 409, 413, 422)."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.routing import APIRoute

from painel import demo
from painel.coleta import catalogo
from painel.nucleo import banco as nbanco
from painel.nucleo import tempo
from painel.nucleo.arquivos import Armazenamento
from painel.nucleo.tempo import RelogioFalso
from painel.web.api import esquemas
from tests.apoio.texto_sistema import texto_do_sistema_json
from tests.apoio.web import URL_BASE, ClienteWeb, app_de_teste, permissoes_da_rota, rotas_com_caminho
from tests.integracao.coleta_aux import consulta
from tests.integracao.perfil_aux import RAIZ

pytestmark = pytest.mark.integracao

# Meio da tarde em São Paulo (16h), no dia real: a semente usa o "hoje" do sistema.
AGORA = datetime.now(UTC).replace(hour=19, minute=0, second=0, microsecond=0)
_ASPAS = re.compile(r"“[^”]*”")


@pytest.fixture(scope="module")
def _hoje() -> object:
    return tempo.hoje_local_de(AGORA)


@pytest.fixture
def semeado(banco, tmp_path, monkeypatch):
    monkeypatch.chdir(RAIZ)
    monkeypatch.setenv("PAINEL_AMBIENTE", "demo")
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        with con.transaction():
            catalogo.sincronizar(con, RAIZ / "config" / "fontes.yaml", ator="teste", justificativa="carga de teste")
        demo.semear(con, None, tempo.hoje_local_de(AGORA), armazenamento=Armazenamento(tmp_path / "arquivos"))
    return banco


def _cliente(banco, usuario: str | None = "ana", relogio: RelogioFalso | None = None) -> ClienteWeb:
    c = ClienteWeb(app_de_teste(banco.url_app, relogio or RelogioFalso(AGORA)))
    if usuario:
        assert c.entrar(usuario).status_code == 200
    return c


def _post(c: ClienteWeb, url: str, corpo: dict, *, csrf: bool = True):
    cabecalhos = {"Origin": URL_BASE}
    if csrf:
        cabecalhos["X-CSRF-Token"] = c.csrf_token
    return c.post(url, json=corpo, headers=cabecalhos)


def _textos(frases: list[dict]) -> str:
    return " ".join(f["texto"] + " " + (f["por_que"] or "") for f in frases)


# ---- cobertura e contrato -----------------------------------------------------------------------------


PUBLICAS_API = {("GET", "/api/sessao/entrada"), ("POST", "/api/sessao")}  # só a entrada (sem sessão ainda)


def test_toda_rota_da_api_exige_permissao(banco):
    app = app_de_teste(banco.url_app)
    api = [(c, r) for c, r in rotas_com_caminho(app.routes) if c.startswith("/api/")]
    assert {c for c, _ in api} >= {"/api/sessao", "/api/resumo-do-dia", "/api/itens/{item_id}/reclassificar"}
    publicas = set()
    for caminho, rota in api:
        assert isinstance(rota, APIRoute), f"rota fora do padrão: {caminho}"
        assert rota.include_in_schema, f"{caminho} fora do contrato"
        if {(m, caminho) for m in rota.methods} <= PUBLICAS_API:
            publicas.add(caminho)
            assert not permissoes_da_rota(rota), caminho
            continue
        assert permissoes_da_rota(rota), f"{sorted(rota.methods)} {caminho} não declara permissão (exige)"
    assert publicas == {"/api/sessao/entrada", "/api/sessao"}


def test_openapi_nao_exposto(banco):
    c = _cliente(banco, None)
    for caminho in ("/openapi.json", "/docs", "/redoc", "/api/openapi.json"):
        assert c.get(caminho).status_code in (303, 401, 404), caminho


# ---- erros --------------------------------------------------------------------------------------------


def test_sem_sessao_401_json_com_destino_na_spa(banco):
    c = _cliente(banco, None)
    r = c.get("/api/feed", headers={"Referer": f"{URL_BASE}/app/feed?aba=mercado"})
    assert r.status_code == 401 and r.headers["content-type"].startswith("application/json")
    corpo = r.json()
    assert corpo["erro"] == "sem_sessao" and corpo["mensagem"]
    assert corpo["entrar"].startswith("/app/entrar?destino=/app/feed")
    assert parse_qs(urlsplit(corpo["entrar"]).query)["destino"] == ["/app/feed?aba=mercado"]
    # Referer de fora ou fora da SPA: volta para a raiz da SPA
    for referer in ("https://mal.example/app/x", f"{URL_BASE}/feed", f"{URL_BASE}//app"):
        corpo = c.get("/api/sessao", headers={"Referer": referer}).json()
        assert corpo["entrar"] == "/app/entrar?destino=/app", referer
    assert c.post("/api/itens/x/reclassificar", json={}, headers={"Origin": URL_BASE}).status_code == 401


def test_sessao_vencida_401_e_apaga_o_cookie(banco):
    relogio = RelogioFalso(AGORA)
    c = _cliente(banco, "ana", relogio)
    relogio.avancar(timedelta(hours=1))
    r = c.get("/api/sessao")
    assert r.status_code == 401 and "msg=sessao_expirada" in r.json()["entrar"]
    assert "painel_sessao=" in r.headers.get("set-cookie", "")


def test_403_perfil_e_csrf_em_json_e_auditados(semeado):
    item = _primeiro_item(_cliente(semeado, "ana"))
    leo = _cliente(semeado, "leo")
    r = _post(
        leo, f"/api/itens/{item}/reclassificar", {"relevancia": "baixa", "justificativa": "x" * 12, "numero_base": 1}
    )
    assert r.status_code == 403 and r.json()["erro"] == "perfil"
    ana = _cliente(semeado, "ana")
    r = _post(
        ana,
        f"/api/itens/{item}/reclassificar",
        {"relevancia": "baixa", "justificativa": "x" * 12, "numero_base": 1},
        csrf=False,
    )
    assert r.status_code == 403 and r.json() == {"erro": "csrf", "mensagem": r.json()["mensagem"]}
    r = ana.post(
        f"/api/itens/{item}/reclassificar",
        json={"relevancia": "baixa", "justificativa": "x" * 12, "numero_base": 1},
        headers={"Origin": "https://mal.example", "X-CSRF-Token": ana.csrf_token},
    )
    assert r.status_code == 403 and r.json()["erro"] == "csrf"
    motivos = [
        a["depois"]["motivo"]
        for a in consulta(semeado, "SELECT depois FROM nucleo.auditoria WHERE operacao = 'acesso_negado' ORDER BY id")
    ]
    assert motivos == ["perfil", "csrf", "csrf"]


def test_404_413_e_422_em_json(semeado):
    c = _cliente(semeado, "ana")
    for caminho in ("/api/nao-existe", "/api/itens/nao-e-uuid", "/api/itens/00000000-0000-0000-0000-000000000000"):
        r = c.get(caminho)
        assert r.status_code == 404 and r.json()["erro"] == "nao_encontrado", caminho
    r = c.post("/api/itens/x/reclassificar", content=b"{}", headers={"Content-Length": str(10**6), "Origin": URL_BASE})
    assert r.status_code == 413 and r.json()["erro"] == "corpo_grande"
    r = c.get("/api/feed?aba=outra&pagina=0")
    assert r.status_code == 422 and set(r.json()["campos"]) == {"aba", "pagina"}
    r = c.get("/api/feed?tema=tema-que-nao-existe")
    assert r.status_code == 422 and r.json()["campos"] == {"tema": "Tema inexistente no Perfil Fiscal vigente."}
    item = _primeiro_item(c)
    r = _post(c, f"/api/itens/{item}/reclassificar", {"relevancia": "urgente", "justificativa": "curta"})
    assert r.status_code == 422 and set(r.json()["campos"]) == {"relevancia", "numero_base"}
    r = _post(
        c, f"/api/itens/{item}/reclassificar", {"relevancia": "baixa", "justificativa": "curta", "numero_base": 1}
    )
    assert r.status_code == 422
    assert r.json()["campos"] == {"justificativa": "A justificativa precisa de pelo menos 10 caracteres."}


# ---- leitura ------------------------------------------------------------------------------------------


def _primeiro_item(c: ClienteWeb) -> str:
    r = c.get("/api/feed?aba=governo")
    assert r.status_code == 200, r.text
    return r.json()["principais"][0]["item_id"]


def test_sessao(semeado):
    for usuario, perfil in (("ana", "administradora"), ("leo", "leitura")):
        c = _cliente(semeado, usuario)
        corpo = c.get("/api/sessao").json()
        assert corpo["perfil"] == perfil and corpo["csrf_token"] == c.csrf_token
        assert corpo["ambiente"] == "demo" and corpo["demo"] is True
        assert ("reclassificar" in corpo["permissoes"]) is (perfil == "administradora")
        assert "ver" in corpo["permissoes"] and corpo["primeiro_nome"]


def test_estado_e_dashboard(semeado):
    ana, leo = _cliente(semeado, "ana"), _cliente(semeado, "leo")
    estado = ana.get("/api/estado").json()
    assert {"atualizacao", "saude"} <= set(estado) and estado["saude"]["total"] == len(estado["saude"]["fontes"])
    d_ana, d_leo = ana.get("/api/dashboard").json(), leo.get("/api/dashboard").json()
    assert d_ana["pendencias"] is not None and d_leo["pendencias"] is None
    assert d_ana["prioridades"]["linhas"] and d_ana["presumidos"] == []  # D008-02/05 validadas (15/12/2026)
    esquemas.Dashboard.model_validate(d_ana)


def test_feed_item_e_descartados(semeado):
    c = _cliente(semeado, "ana")
    governo = c.get("/api/feed?aba=governo").json()
    mercado = c.get("/api/feed?aba=mercado").json()
    assert governo["principais"] and all(i["papel"] == "oficial" for i in governo["principais"])
    assert all(i["papel"] == "complementar" for i in mercado["principais"] + mercado["baixa"])
    primeiro = governo["principais"][0]
    assert primeiro["razoes"] and {"trechos", "fonte_nome", "capturado_em", "url_fonte", "diagnostico_id"} <= set(
        primeiro
    )
    assert governo["paginacao"]["pagina"] == 1 and governo["temas"]
    tema = governo["temas"][0]["codigo"]
    assert c.get(f"/api/feed?aba=governo&tema={tema}").status_code == 200
    detalhe = c.get(f"/api/itens/{primeiro['item_id']}").json()
    assert detalhe["item"]["item_id"] == primeiro["item_id"] and detalhe["avaliacao"]["numero"] >= 1
    assert detalhe["classificacao"]["numero"] >= 1 and detalhe["historico"]
    desc = c.get("/api/relevancia/descartados").json()
    assert {"sinalizados", "descartados", "paginacao"} <= set(desc)


def test_reclassificar_conflito_e_confirmar_descarte(semeado):
    c = _cliente(semeado, "ana")
    item = _primeiro_item(c)
    numero = c.get(f"/api/itens/{item}").json()["avaliacao"]["numero"]
    corpo = {"relevancia": "media", "justificativa": "Reclassificação de teste pela API.", "numero_base": numero}
    r = _post(c, f"/api/itens/{item}/reclassificar", corpo)
    assert r.status_code == 200, r.text
    assert r.json()["item"]["avaliacao"]["numero"] == numero + 1 and r.json()["item"]["item"]["relevancia"] == "media"
    assert "reclassificada" in r.json()["mensagem"]
    r = _post(c, f"/api/itens/{item}/reclassificar", corpo)  # mesma versão de base: alguém já mudou
    assert r.status_code == 409 and r.json()["erro"] == "conflito" and r.json()["mensagem"]
    sinalizados = c.get("/api/relevancia/descartados").json()["sinalizados"]
    assert sinalizados  # a semente 004 tem um descarte sinalizado pela regra de prazo
    if sinalizados:
        s = sinalizados[0]
        corpo = {"avaliacao_id": s["avaliacao_id"], "justificativa": "Descarte confirmado em teste da API."}
        r = _post(c, f"/api/itens/{s['item_id']}/confirmar-descarte", corpo)
        assert r.status_code == 200, r.text
        r = _post(c, f"/api/itens/{s['item_id']}/confirmar-descarte", corpo)
        assert r.status_code in (409, 422)


# ---- resumo do dia ------------------------------------------------------------------------------------


def _resumo(c: ClienteWeb) -> dict:
    r = c.get("/api/resumo-do-dia")
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.parametrize("usuario", ["ana", "leo"])
def test_resumo_do_dia_com_a_semente(semeado, usuario):
    corpo = _resumo(_cliente(semeado, usuario))
    assert corpo["saudacao"] == "Boa tarde" and corpo["nome"] == usuario
    assert corpo["desde_ultima_visita"] is False
    assert corpo["presumidos"] == []  # janela do DSH-12 definida pelo Kaike em 15/12/2026
    frases = corpo["frases"]
    assert 1 <= len(frases) <= 7 and corpo["vazio_texto"] is None
    assert corpo["ha_mais"] is (corpo["total_frases"] > 7)
    ordem = {"alta": 0, "media": 1, "baixa": 2}
    assert [ordem[f["urgencia"]] for f in frases] == sorted(ordem[f["urgencia"]] for f in frases)
    ids = [f["item_id"] for f in frases if f["item_id"]]
    assert len(ids) == len(set(ids))  # frases do mesmo item juntadas
    tipos = {t for f in frases for t in f["tipos"]}
    assert {"item_novo", "vigencia"} & tipos
    textos = _textos(frases)
    assert "R$" not in textos
    assert "aprovad" not in _ASPAS.sub("", textos).casefold()
    for f in frases:
        assert f["acao"]["href"].startswith("/") and f["acao"]["rotulo"]
    revisao = next((f for f in frases if f["tipo"] == "revisao"), None)
    if revisao:  # leitura vê; só a administradora revisa
        assert revisao["acao"]["rotulo"].startswith("Ver") is (usuario == "leo")


def test_resumo_janela_desde_a_sessao_anterior(semeado):
    # a semente grava no horário real: a janela tem de começar depois dela, seja qual for a hora da execução
    inicio = max(AGORA, datetime.now(UTC) + timedelta(minutes=1))
    relogio = RelogioFalso(inicio)
    primeira = _cliente(semeado, "ana", relogio)
    assert _resumo(primeira)["desde_ultima_visita"] is False
    relogio.avancar(timedelta(minutes=5))
    assert primeira.get("/api/sessao").status_code == 200  # toca a sessão: ultimo_uso_em = inicio + 5 min
    relogio.avancar(timedelta(hours=3))
    segunda = _cliente(semeado, "ana", relogio)
    corpo = _resumo(segunda)
    assert corpo["desde_ultima_visita"] is True
    assert datetime.fromisoformat(corpo["desde"]) == inicio + timedelta(minutes=5)
    # nada de novo desde a última visita (a semente é de antes): só o que é prazo, ação, revisão e alerta
    assert not any("item_novo" in f["tipos"] for f in corpo["frases"])
    # a leitura não herda a janela da administradora
    assert _resumo(_cliente(semeado, "leo", relogio))["desde_ultima_visita"] is False


def test_resumo_vazio(banco):
    corpo = _resumo(_cliente(banco, "ana"))
    assert corpo["frases"] == [] and corpo["vazio_texto"] == "Nada novo desde a sua última visita"
    assert corpo["ha_mais"] is False and corpo["total_frases"] == 0


ROTAS_API_008 = (
    "/api/estado",
    "/api/dashboard",
    "/api/prioridades",
    "/api/vigencias",
    "/api/zona-franca",
    "/api/feed?aba=governo",
    "/api/feed?aba=mercado",
    "/api/resumo-do-dia",
)


def test_rs_so_no_texto_literal_da_fonte_na_api(semeado):  # CA008-11, ADR-95
    c = _cliente(semeado, "ana")
    item_id = c.get("/api/feed?aba=governo").json()["principais"][0]["item_id"]
    with nbanco.conectar(semeado.url_admin, autocommit=True) as con:
        con.execute("SET session_replication_role = replica")  # cenário: coleta.item é imutável
        con.execute("UPDATE coleta.item SET titulo = titulo || ' — multa de R$ 500,00' WHERE id = %s::uuid", (item_id,))
    for url in (*ROTAS_API_008, f"/api/itens/{item_id}"):
        r = c.get(url)
        assert r.status_code == 200, (url, r.text)
        assert "R$" not in texto_do_sistema_json(r.json()), url
    assert "multa de R$ 500,00" in c.get(f"/api/itens/{item_id}").json()["item"]["titulo"]
