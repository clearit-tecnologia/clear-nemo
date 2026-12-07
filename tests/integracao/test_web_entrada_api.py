"""Entrada e saída pela API, para a tela da SPA (`/app/entrar`): `GET /api/sessao/entrada`, `POST /api/sessao` e
`POST /api/sessao/sair`, com a mesma regra do formulário (`acesso.autenticar`), e os redirecionamentos para a
entrada da SPA."""

from __future__ import annotations

from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

import pytest

from painel.acesso import csrf
from painel.acesso.autorizacao import MENSAGEM_CSRF
from painel.acesso.limite import JANELA_CSRF, MAX_RECUSAS_CSRF
from painel.nucleo.tempo import RelogioFalso
from painel.web.rotas.acesso import ERRO_BLOQUEIO, ERRO_CREDENCIAL
from tests.apoio.web import INICIO, IP_CLIENTE, SENHA, URL_BASE, ClienteWeb, app_de_teste, cliente
from tests.integracao.coleta_aux import consulta

pytestmark = pytest.mark.integracao

INDEX_FALSO = '<!doctype html><html lang="pt-BR"><head></head><body><div id="raiz"></div></body></html>'


def _auditoria(banco, operacao: str) -> list[dict]:
    return consulta(
        banco,
        "SELECT ator, host(ip) AS ip, sessao_id, depois, justificativa FROM nucleo.auditoria "
        "WHERE operacao = %s ORDER BY id",
        operacao,
    )


def _sessoes(banco) -> list[dict]:
    return consulta(banco, "SELECT * FROM acesso.sessao ORDER BY criada_em")


def _com_build(tmp_path):
    (tmp_path / "index.html").write_text(INDEX_FALSO, encoding="utf-8")
    return tmp_path


def _entrada(c: ClienteWeb, destino: str | None = None) -> dict:
    r = c.get("/api/sessao/entrada", params={"destino": destino} if destino is not None else None)
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/json")
    return r.json()


def _entrar_api(
    c: ClienteWeb,
    usuario: str = "ana",
    senha: str = SENHA,
    *,
    destino: str = "/app",
    csrf: str | None = "auto",
    origem: str | None = URL_BASE,
):
    """Como a tela da SPA: pega o CSRF de pré-sessão e manda o JSON com `X-CSRF-Token` e `Origin`."""
    token = _entrada(c)["csrf"] if csrf == "auto" else csrf
    cabecalhos = {}
    if token:
        cabecalhos["X-CSRF-Token"] = token
    if origem:
        cabecalhos["Origin"] = origem
    return c.post("/api/sessao", json={"usuario": usuario, "senha": senha, "destino": destino}, headers=cabecalhos)


# ---- GET /api/sessao/entrada ------------------------------------------------------------------------------


def test_entrada_cria_e_renova_a_pre_sessao_sem_nada_sensivel(banco):
    c = ClienteWeb(app_de_teste(banco.url_app))
    r = c.get("/api/sessao/entrada", params={"destino": "/app/feed?aba=governo"})
    corpo = r.json()
    assert set(corpo) == {"ja_autenticado", "destino", "csrf", "provedor", "modo"}
    assert corpo["ja_autenticado"] is False and corpo["destino"] == "/app/feed?aba=governo"
    assert corpo["provedor"] == "teste" and corpo["modo"] == "usuario_senha" and corpo["csrf"]
    cookie = r.headers["set-cookie"]
    assert "painel_login=" in cookie and "HttpOnly" in cookie and "SameSite=lax" in cookie
    pre = c.cookies.get("painel_login")
    assert pre and pre not in r.text  # só o token derivado vai no corpo
    assert SENHA not in r.text
    # renova o mesmo cookie: o token continua válido
    assert _entrada(c)["csrf"] == corpo["csrf"] and c.cookies.get("painel_login") == pre
    assert _sessoes(banco) == [] and consulta(banco, "SELECT count(*) AS n FROM nucleo.auditoria") == [{"n": 0}]


def test_entrada_sem_destino_vai_para_o_inicio_da_spa(banco):
    assert _entrada(ClienteWeb(app_de_teste(banco.url_app)))["destino"] == "/app"


def test_entrada_ja_autenticado(banco):
    c = cliente(banco.url_app)
    r = c.get("/api/sessao/entrada", params={"destino": "/app/acoes"})
    assert r.status_code == 200 and r.json() == {"ja_autenticado": True, "destino": "/app/acoes"}
    assert "painel_login" not in r.headers.get("set-cookie", "")
    assert c.get("/api/sessao/entrada", params={"destino": "//evil.example"}).json()["destino"] == "/app"


# ---- POST /api/sessao -----------------------------------------------------------------------------------


def test_entrar_com_sucesso_cria_sessao_audita_e_apaga_a_pre_sessao(banco):
    c = ClienteWeb(app_de_teste(banco.url_app, RelogioFalso(INICIO)))
    r = _entrar_api(c, destino="/app/feed?aba=governo")
    assert r.status_code == 200 and r.json() == {"destino": "/app/feed?aba=governo"}
    cookies = r.headers.get_list("set-cookie")
    sessao = next(k for k in cookies if k.startswith("painel_sessao="))
    assert "HttpOnly" in sessao and "SameSite=lax" in sessao and "Path=/" in sessao
    assert any(k.startswith('painel_login=""') or "painel_login=;" in k for k in cookies)  # pré-sessão apagada
    assert c.cookies.get("painel_login") is None
    [s] = _sessoes(banco)
    assert s["ator"] == "ana" and s["expira_em"] == INICIO + timedelta(hours=8)
    [aud] = _auditoria(banco, "login")
    assert aud["ator"] == "ana" and aud["ip"] == IP_CLIENTE and aud["sessao_id"] == s["id"]
    assert aud["justificativa"] == "entrada pelo provedor teste"
    assert c.get("/api/sessao").json()["nome"]  # a sessão vale na API


def test_cada_entrada_pela_api_gera_token_novo(banco):
    c = ClienteWeb(app_de_teste(banco.url_app))
    assert _entrar_api(c).status_code == 200
    primeiro = c.token_sessao
    assert c.post("/api/sessao/sair", headers={"Origin": URL_BASE, "X-CSRF-Token": c.csrf_token}).status_code == 200
    assert _entrar_api(c).status_code == 200
    assert c.token_sessao and c.token_sessao != primeiro
    assert len({bytes(s["token_sha256"]) for s in _sessoes(banco)}) == 2


def test_senha_errada_401_em_json_e_auditada_sem_senha(banco):
    c = ClienteWeb(app_de_teste(banco.url_app))
    r1 = _entrar_api(c, "ana", "senha-errada-xyz")
    r2 = _entrar_api(c, "ninguem", "senha-errada-xyz")
    for r in (r1, r2):
        assert r.status_code == 401 and r.json() == {"erro": "credencial", "mensagem": ERRO_CREDENCIAL}
    assert c.token_sessao is None and _sessoes(banco) == []
    assert c.cookies.get("painel_login")  # a pré-sessão continua: dá para tentar de novo
    recusas = _auditoria(banco, "login_recusado")
    assert [(a["ator"], a["depois"]["motivo"]) for a in recusas] == [
        ("ana", "senha_incorreta"),
        ("desconhecido", "conta_inexistente"),
    ]
    tudo = str(consulta(banco, "SELECT * FROM nucleo.auditoria"))
    assert "senha-errada-xyz" not in tudo and "ninguem" not in tudo


def test_bloqueio_429_apos_cinco_falhas(banco):
    relogio = RelogioFalso(INICIO)
    c = ClienteWeb(app_de_teste(banco.url_app, relogio))
    respostas = [_entrar_api(c, "ana", "errada-123") for _ in range(5)]
    assert [r.status_code for r in respostas] == [401, 401, 401, 401, 429]
    assert respostas[-1].json() == {"erro": "bloqueio", "mensagem": ERRO_BLOQUEIO}
    bloqueado = _entrar_api(c, "ana")  # senha certa, mas bloqueado
    assert bloqueado.status_code == 429 and bloqueado.json()["erro"] == "bloqueio"
    assert c.token_sessao is None
    motivos = [a["depois"]["motivo"] for a in _auditoria(banco, "login_recusado")]
    assert motivos == ["senha_incorreta"] * 5 + ["bloqueado"]
    # o bloqueio é o mesmo do formulário antigo (mesmo usuário + IP)
    assert c.entrar("ana").status_code == 429
    relogio.avancar(timedelta(minutes=5))
    assert _entrar_api(c, "ana").status_code == 200


@pytest.mark.parametrize("csrf", [None, "token-inventado"])
def test_csrf_ausente_ou_invalido_403(banco, csrf):
    c = ClienteWeb(app_de_teste(banco.url_app))
    _entrada(c)
    r = _entrar_api(c, csrf=csrf)
    assert r.status_code == 403 and r.json() == {"erro": "csrf", "mensagem": MENSAGEM_CSRF}
    assert c.token_sessao is None and _sessoes(banco) == []
    assert [a["depois"]["motivo"] for a in _auditoria(banco, "login_recusado")] == ["csrf"]


def test_csrf_sem_cookie_de_pre_sessao_403(banco):
    c = ClienteWeb(app_de_teste(banco.url_app))
    token = _entrada(c)["csrf"]
    c.cookies.clear()
    assert _entrar_api(c, csrf=token).status_code == 403


def test_csrf_no_corpo_nao_vale(banco):
    c = ClienteWeb(app_de_teste(banco.url_app))
    token = _entrada(c)["csrf"]
    r = c.post(
        "/api/sessao",
        json={"usuario": "ana", "senha": SENHA, "destino": "/app", "csrf_token": token},
        headers={"Origin": URL_BASE},
    )
    assert r.status_code == 422 and r.json()["campos"] == {"csrf_token": "Campo não esperado."}
    assert c.token_sessao is None


@pytest.mark.parametrize("origem", ["http://evil.example", None])
def test_origem_errada_ou_ausente_403(banco, origem):
    c = ClienteWeb(app_de_teste(banco.url_app))
    r = _entrar_api(c, origem=origem)
    assert r.status_code == 403 and r.json()["erro"] == "csrf"
    assert c.token_sessao is None
    assert [a["depois"]["motivo"] for a in _auditoria(banco, "login_recusado")] == ["csrf"]


def test_recusas_csrf_em_excesso_param_de_auditar_na_janela(banco):
    relogio = RelogioFalso(INICIO)
    c = ClienteWeb(app_de_teste(banco.url_app, relogio))
    _entrada(c)
    respostas = [_entrar_api(c, csrf="token-inventado") for _ in range(MAX_RECUSAS_CSRF + 10)]
    assert {r.status_code for r in respostas} == {403}
    assert {tuple(r.json().items()) for r in respostas} == {(("erro", "csrf"), ("mensagem", MENSAGEM_CSRF))}
    motivos = [a["depois"]["motivo"] for a in _auditoria(banco, "login_recusado")]
    assert motivos == ["csrf"] * MAX_RECUSAS_CSRF + ["csrf_em_excesso"]  # uma linha agregada, e só
    # o limite das recusas por CSRF não bloqueia a entrada legítima do mesmo IP
    assert _entrar_api(c).status_code == 200
    relogio.avancar(JANELA_CSRF + timedelta(seconds=1))  # janela nova: volta a auditar cada recusa
    assert _entrar_api(c, csrf="token-inventado").status_code == 403
    assert [a["depois"]["motivo"] for a in _auditoria(banco, "login_recusado")][-1] == "csrf"


@pytest.mark.parametrize("pela_api", [True, False])
def test_entrar_com_sessao_ativa_encerra_a_anterior(banco, pela_api):
    c = ClienteWeb(app_de_teste(banco.url_app))
    assert _entrar_api(c).status_code == 200
    antigo = c.token_sessao
    assert c.get("/api/sessao").status_code == 200
    # com sessão, `GET /api/sessao/entrada` não dá pré-sessão: ela vem de outra aba aberta antes da entrada
    c.cookies.set("painel_login", "pre-sessao-de-outra-aba")
    token_pre = csrf.token_de_pre_sessao("pre-sessao-de-outra-aba")
    if pela_api:
        r = _entrar_api(c, "leo", csrf=token_pre)
    else:
        dados = {"usuario": "leo", "senha": SENHA, "destino": "/", "csrf_token": token_pre}
        r = c.post("/entrar", data=dados, headers={"Origin": URL_BASE})
    assert r.status_code == (200 if pela_api else 303), r.text
    assert c.token_sessao and c.token_sessao != antigo
    assert c.get("/api/sessao").json()["nome"]  # a sessão nova vale
    velho = ClienteWeb(c.app)
    velho.cookies.set("painel_sessao", antigo)
    assert velho.get("/api/sessao").status_code == 401  # o token antigo deixou de valer
    anterior, nova = _sessoes(banco)
    assert anterior["ator"] == "ana" and anterior["encerrada_em"] is not None
    assert anterior["motivo_encerramento"] == "logout"
    assert nova["ator"] == "leo" and nova["encerrada_em"] is None


@pytest.mark.parametrize(
    "destino",
    [
        "//evil.example/x",
        "https://evil.example",
        "/\\evil.example",
        "javascript:alert(1)",
        "/app/entrar",
        "",
        "x" * 600,
    ],
)
def test_destino_malicioso_vira_inicio_da_spa(banco, destino):
    c = ClienteWeb(app_de_teste(banco.url_app))
    assert _entrada(c, destino)["destino"] == "/app"
    r = _entrar_api(c, destino=destino)
    assert r.status_code == 200 and r.json() == {"destino": "/app"}


def test_campos_grandes_demais_422(banco):
    c = ClienteWeb(app_de_teste(banco.url_app))
    for campo, tamanho in (("usuario", 201), ("senha", 1025), ("destino", 1025)):
        corpo = {"usuario": "ana", "senha": SENHA, "destino": "/app", campo: "x" * tamanho}
        r = c.post("/api/sessao", json=corpo, headers={"Origin": URL_BASE, "X-CSRF-Token": _entrada(c)["csrf"]})
        assert r.status_code == 422 and campo in r.json()["campos"], campo
    assert _sessoes(banco) == []


# ---- POST /api/sessao/sair --------------------------------------------------------------------------------


def test_sair_pela_api(banco):
    c = cliente(banco.url_app)
    sem_csrf = c.post("/api/sessao/sair", headers={"Origin": URL_BASE})
    assert sem_csrf.status_code == 403 and sem_csrf.json()["erro"] == "csrf"
    outra_origem = c.post("/api/sessao/sair", headers={"Origin": "http://evil.example", "X-CSRF-Token": c.csrf_token})
    assert outra_origem.status_code == 403
    assert _sessoes(banco)[0]["encerrada_em"] is None

    r = c.post("/api/sessao/sair", headers={"Origin": URL_BASE, "X-CSRF-Token": c.csrf_token})
    assert r.status_code == 200 and r.json() == {"entrar": "/app/entrar?msg=saiu"}
    assert "painel_sessao=" in r.headers["set-cookie"] and c.token_sessao is None
    [s] = _sessoes(banco)
    assert s["motivo_encerramento"] == "logout"
    [aud] = _auditoria(banco, "logout")
    assert aud["sessao_id"] == s["id"]
    assert c.get("/api/sessao").status_code == 401


def test_sair_sem_sessao_401(banco):
    c = ClienteWeb(app_de_teste(banco.url_app))
    r = c.post("/api/sessao/sair", headers={"Origin": URL_BASE})
    assert r.status_code == 401 and r.json()["erro"] == "sem_sessao"


# ---- /app/entrar e redirecionamentos ------------------------------------------------------------------------


def test_app_entrar_publica_com_build(banco, tmp_path):
    c = ClienteWeb(app_de_teste(banco.url_app, dir_app_react=_com_build(tmp_path)))
    for caminho in ("/app/entrar", "/app/entrar/", "/app/entrar?destino=/app/feed&msg=saiu"):
        r = c.get(caminho)
        assert r.status_code == 200 and r.text == INDEX_FALSO, caminho
        assert r.headers["cache-control"] == "no-store"
    assert c.get("/app/feed").status_code == 303  # o resto da SPA continua exigindo sessão


def test_app_entrar_com_sessao_vai_para_o_destino_seguro(banco, tmp_path):
    c = cliente(banco.url_app)
    c.app.state.dir_app_react = _com_build(tmp_path)
    r = c.get("/app/entrar", params={"destino": "/app/acoes"})
    assert r.status_code == 303 and r.headers["location"] == "/app/acoes"
    for destino in ("//evil.example", "https://evil.example/x", None):
        r = c.get("/app/entrar", params={"destino": destino} if destino else None)
        assert r.status_code == 303 and r.headers["location"] == "/app", destino


def test_app_entrar_sem_build_volta_para_a_tela_antiga(banco):
    c = ClienteWeb(app_de_teste(banco.url_app))
    r = c.get("/app/entrar", params={"destino": "/mapa?a=1", "msg": "sessao_expirada"})
    assert r.status_code == 303
    url = urlsplit(r.headers["location"])
    assert url.path == "/entrar"
    assert parse_qs(url.query) == {"destino": ["/mapa?a=1"], "msg": ["sessao_expirada"]}
    assert c.get(r.headers["location"]).status_code == 200  # formulário Jinja, sem laço
    assert c.get("/app/entrar").headers["location"] == "/entrar"


def test_get_entrar_com_build_redireciona_para_a_spa(banco, tmp_path):
    c = ClienteWeb(app_de_teste(banco.url_app, dir_app_react=_com_build(tmp_path)))
    r = c.get("/entrar", params={"destino": "/mapa?a=1", "msg": "saiu"})
    assert r.status_code == 303 and r.headers["location"] == "/app/entrar?destino=%2Fmapa%3Fa%3D1&msg=saiu"
    assert c.get("/entrar", params={"destino": "//evil.example"}).headers["location"] == "/app/entrar"
    assert c.get("/entrar", params={"msg": "<script>"}).headers["location"] == "/app/entrar"
    assert "painel_login" not in r.headers.get("set-cookie", "")


def test_post_entrar_antigo_continua_com_build(banco, tmp_path):
    c = ClienteWeb(app_de_teste(banco.url_app, dir_app_react=_com_build(tmp_path)))
    token = _entrada(c)["csrf"]  # mesmo cookie de pré-sessão do formulário
    r = c.post(
        "/entrar",
        data={"usuario": "ana", "senha": SENHA, "destino": "/mapa", "csrf_token": token},
        headers={"Origin": URL_BASE},
    )
    assert r.status_code == 303 and r.headers["location"] == "/mapa" and c.token_sessao


def test_sem_sessao_redireciona_para_a_entrada_da_spa(banco, tmp_path):
    c = ClienteWeb(app_de_teste(banco.url_app, dir_app_react=_com_build(tmp_path)))
    r = c.get("/app/feed/12")
    assert r.status_code == 303 and r.headers["location"] == "/app/entrar?destino=%2Fapp%2Ffeed%2F12"
    corpo = c.get("/api/feed", headers={"Referer": f"{URL_BASE}/app/feed"}).json()
    assert corpo["entrar"] == "/app/entrar?destino=/app/feed"
    # a tela da SPA pega o destino e entra pela API
    destino = parse_qs(urlsplit(r.headers["location"]).query)["destino"][0]
    assert _entrar_api(c, destino=destino).json() == {"destino": "/app/feed/12"}
    assert c.get("/app/feed/12").status_code == 200
