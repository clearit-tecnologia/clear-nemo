"""Interface nova (SPA React): `GET /app[/...]` devolve o `index.html` do build; assets com hash em cache longo."""

from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

from fastapi.routing import APIRoute
from starlette.applications import Starlette
from starlette.staticfiles import StaticFiles
from starlette.testclient import TestClient

from painel.acesso.perfis import Permissao
from painel.web.app import DIR_ESTATICO
from painel.web.cabecalhos import CACHE_IMUTAVEL, CSP, CabecalhosSeguranca
from tests.apoio.web import ClienteWeb, app_de_teste, cliente, permissoes_da_rota, rotas_com_caminho

INDEX_FALSO = (
    '<!doctype html><html lang="pt-BR"><head><script type="module" src="/estatico/app/assets/index-abc123.js">'
    '</script></head><body><div id="raiz"></div></body></html>'
)


def _com_build(c: ClienteWeb, diretorio) -> ClienteWeb:
    c.app.state.dir_app_react = diretorio
    return c


def test_sem_sessao_redireciona_para_entrar(banco, tmp_path):
    (tmp_path / "index.html").write_text(INDEX_FALSO, encoding="utf-8")
    c = _com_build(ClienteWeb(app_de_teste(banco.url_app)), tmp_path)
    for caminho in ("/app", "/app/feed/12"):
        resposta = c.get(caminho)
        assert resposta.status_code == 303
        url = urlsplit(resposta.headers["location"])
        assert url.path == "/app/entrar"
        assert parse_qs(url.query)["destino"] == [caminho]


def test_com_sessao_devolve_o_index_do_build(banco, tmp_path):
    (tmp_path / "index.html").write_text(INDEX_FALSO, encoding="utf-8")
    c = _com_build(cliente(banco.url_app, usuario="leo"), tmp_path)
    for caminho in ("/app", "/app/", "/app/feed/12"):
        resposta = c.get(caminho)
        assert resposta.status_code == 200, caminho
        assert resposta.headers["content-type"].startswith("text/html")
        assert resposta.text == INDEX_FALSO
        assert resposta.headers["content-security-policy"] == CSP
        assert resposta.headers["cache-control"] == "no-store"
        assert resposta.headers["x-content-type-options"] == "nosniff"


def test_sem_build_responde_503(banco, tmp_path):
    c = _com_build(cliente(banco.url_app), tmp_path / "inexistente")
    resposta = c.get("/app")
    assert resposta.status_code == 503
    assert "Interface nova ainda não gerada" in resposta.text and "npm run build" in resposta.text
    assert resposta.headers["cache-control"] == "no-store"


def test_rotas_do_app_declaram_permissao(banco):
    app = app_de_teste(banco.url_app)
    rotas = {caminho: rota for caminho, rota in rotas_com_caminho(app.routes) if isinstance(rota, APIRoute)}
    for caminho in ("/app", "/app/{caminho:path}"):
        assert permissoes_da_rota(rotas[caminho]) == [Permissao.VER]


def test_sem_telas_jinja_no_servidor(banco):
    """ADR-100 (20/12/2026): o servidor não renderiza mais telas; os endereços antigos levam ao React."""
    c = cliente(banco.url_app)
    for antigo, novo in (("/mapa", "/app/mapa"), ("/perfil", "/app/perfil"), ("/referencias", "/app/referencias")):
        r = c.get(antigo)
        assert (r.status_code, r.headers["location"]) == (303, novo)
    assert not hasattr(c.app.state, "templates")
    assert not (DIR_ESTATICO / "css").exists() and not (DIR_ESTATICO / "js").exists()


def _estaticos(raiz) -> TestClient:
    """Mesmo arranjo da fábrica (middleware + montagem `/estatico`), sobre um diretório temporário."""
    app = Starlette()
    app.mount("/estatico", StaticFiles(directory=raiz), name="estatico")
    return TestClient(CabecalhosSeguranca(app, https=False, prefixo_estatico="/estatico/"))


def test_assets_do_build_com_cache_imutavel(tmp_path):
    (tmp_path / "app" / "assets").mkdir(parents=True)
    (tmp_path / "app" / "assets" / "index-abc123.js").write_text("console.log(1)", encoding="utf-8")
    (tmp_path / "app" / "assets" / "inter-latin-400-normal-abc123.woff2").write_bytes(b"wOF2")
    (tmp_path / "css").mkdir()
    (tmp_path / "css" / "painel.css").write_text("body{}", encoding="utf-8")
    c = _estaticos(tmp_path)

    for asset in ("index-abc123.js", "inter-latin-400-normal-abc123.woff2"):
        resposta = c.get(f"/estatico/app/assets/{asset}")
        assert resposta.status_code == 200
        assert resposta.headers["cache-control"] == CACHE_IMUTAVEL
        assert resposta.headers["content-security-policy"] == CSP

    # Asset inexistente não fica um ano em cache; os outros estáticos seguem como antes (sem Cache-Control).
    assert "immutable" not in c.get("/estatico/app/assets/nao-existe.js").headers.get("cache-control", "")
    assert "cache-control" not in c.get("/estatico/css/painel.css").headers
