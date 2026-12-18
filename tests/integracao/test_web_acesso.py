"""Web, fase A da spec 010: entrada, sessão, CSRF, autorização, auditoria, cabeçalhos e páginas de erro."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Annotated

import psycopg
import pytest
from fastapi import Depends, Request
from fastapi.routing import APIRoute
from starlette.routing import Mount

from painel.acesso.autorizacao import administradoras_da_sessao, exige
from painel.acesso.contexto import ContextoAcesso
from painel.acesso.perfis import Permissao
from painel.nucleo.tempo import RelogioFalso
from painel.web.banco import conexao
from painel.web.render import contexto_comum
from tests.apoio.web import (
    INICIO,
    IP_CLIENTE,
    SENHA,
    ClienteWeb,
    app_de_teste,
    cliente,
    permissoes_da_rota,
    rotas_com_caminho,
)
from tests.integracao.coleta_aux import consulta

PUBLICAS = {"/saude", "/entrar", "/app/entrar", "/app/entrar/"}
# Na API só a entrada é pública (antes do login não há sessão); o resto, inclusive `GET /api/sessao`, exige.
PUBLICAS_API = {("GET", "/api/sessao/entrada"), ("POST", "/api/sessao")}


def _auditoria(banco, operacao: str) -> list[dict]:
    return consulta(
        banco,
        "SELECT ator, ator_id, perfil, host(ip) AS ip, sessao_id, entidade, entidade_id, depois, justificativa "
        "FROM nucleo.auditoria WHERE operacao = %s ORDER BY id",
        operacao,
    )


def _sessoes(banco) -> list[dict]:
    return consulta(banco, "SELECT * FROM acesso.sessao ORDER BY criada_em")


# ---- entrada ---------------------------------------------------------------------------------------------
def test_entrada_com_sucesso_cria_sessao_e_audita(banco):
    relogio = RelogioFalso(INICIO)
    c = ClienteWeb(app_de_teste(banco.url_app, relogio))
    resposta = c.entrar("ana", destino="/mapa?x=1")
    assert resposta.status_code == 303
    assert resposta.headers["location"] == "/mapa?x=1"
    cookie = resposta.headers["set-cookie"]
    assert "painel_sessao=" in cookie and "HttpOnly" in cookie and "SameSite=lax" in cookie and "Path=/" in cookie
    assert "Secure" not in cookie
    [s] = _sessoes(banco)
    assert s["ator"] == "ana" and s["ator_id"] == "teste:ana" and s["perfil"] == "administradora"
    assert s["expira_em"] == INICIO + timedelta(hours=8) and s["encerrada_em"] is None
    assert bytes(s["token_sha256"]) != c.token_sessao.encode()  # só o hash vai para o banco
    [aud] = _auditoria(banco, "login")
    assert aud["ator"] == "ana" and aud["ator_id"] == "teste:ana" and aud["perfil"] == "administradora"
    assert aud["ip"] == IP_CLIENTE and aud["sessao_id"] == s["id"]
    assert aud["justificativa"] == "entrada pelo provedor teste"
    assert c.get("/mapa").status_code == 200


def test_cada_entrada_gera_token_novo(banco):
    c = cliente(banco.url_app)
    primeiro = c.token_sessao
    c.enviar("/sair")
    assert c.entrar("ana").status_code == 303
    assert c.token_sessao and c.token_sessao != primeiro
    assert len({bytes(s["token_sha256"]) for s in _sessoes(banco)}) == 2


def test_get_entrar_com_sessao_vai_para_o_destino(banco):
    c = cliente(banco.url_app)
    resposta = c.get("/entrar", params={"destino": "/acoes"})
    assert resposta.status_code == 303 and resposta.headers["location"] == "/acoes"


@pytest.mark.parametrize("destino", ["//evil.example/x", "https://evil.example", "/\\evil.example", "javascript:x"])
def test_destino_externo_vira_raiz(banco, destino):
    c = ClienteWeb(app_de_teste(banco.url_app))
    resposta = c.entrar("ana", destino=destino)
    assert resposta.status_code == 303 and resposta.headers["location"] == "/"


def test_senha_errada_e_conta_inexistente_sao_recusadas_e_auditadas_sem_senha(banco):
    c = ClienteWeb(app_de_teste(banco.url_app))
    r1 = c.entrar("ana", "senha-errada-xyz")
    r2 = c.entrar("ninguem", "senha-errada-xyz")
    assert r1.status_code == r2.status_code == 401
    assert "Usuário ou senha inválidos." in r1.text and "Usuário ou senha inválidos." in r2.text
    assert c.token_sessao is None and _sessoes(banco) == []
    recusas = _auditoria(banco, "login_recusado")
    assert [(a["ator"], a["depois"]["motivo"]) for a in recusas] == [
        ("ana", "senha_incorreta"),
        ("desconhecido", "conta_inexistente"),
    ]
    tudo = consulta(banco, "SELECT * FROM nucleo.auditoria")
    assert "senha-errada-xyz" not in str(tudo) and "ninguem" not in str(tudo)


def test_bloqueio_apos_cinco_falhas_por_cinco_minutos(banco):
    relogio = RelogioFalso(INICIO)
    c = ClienteWeb(app_de_teste(banco.url_app, relogio))
    codigos = [c.entrar("ana", "errada-123").status_code for _ in range(5)]
    assert codigos == [401, 401, 401, 401, 429]
    bloqueado = c.entrar("ana")  # senha certa, mas bloqueado
    assert bloqueado.status_code == 429 and "Aguarde 5 minutos" in bloqueado.text
    assert c.token_sessao is None
    assert ClienteWeb(c.app, client=("192.0.2.99", 1)).entrar("ana").status_code == 303  # outro IP não é afetado
    relogio.avancar(timedelta(minutes=5))
    assert c.entrar("ana").status_code == 303
    motivos = [a["depois"]["motivo"] for a in _auditoria(banco, "login_recusado")]
    assert motivos == ["senha_incorreta"] * 5 + ["bloqueado"]


def test_entrada_sem_csrf_ou_de_outra_origem_e_recusada(banco):
    c = ClienteWeb(app_de_teste(banco.url_app))
    c.get("/entrar")
    sem_token = c.post("/entrar", data={"usuario": "ana", "senha": "x"}, headers={"Origin": "http://testserver"})
    assert sem_token.status_code == 403
    c2 = ClienteWeb(c.app)
    assert c2.entrar("ana").status_code == 303
    c3 = ClienteWeb(c.app)
    c3.get("/entrar")
    from painel.acesso import csrf

    token = csrf.token_de_pre_sessao(c3.cookies.get("painel_login"))
    outra = c3.post(
        "/entrar", data={"usuario": "ana", "senha": "x", "csrf_token": token}, headers={"Origin": "http://evil.example"}
    )
    assert outra.status_code == 403 and c3.token_sessao is None
    assert [a["depois"]["motivo"] for a in _auditoria(banco, "login_recusado")] == ["csrf", "csrf"]


# ---- saída ---------------------------------------------------------------------------------------------
def test_sair_encerra_a_sessao_e_audita(banco):
    c = cliente(banco.url_app)
    resposta = c.enviar("/sair")
    assert resposta.status_code == 303 and resposta.headers["location"] == "/app/entrar?msg=saiu"
    [s] = _sessoes(banco)
    assert s["motivo_encerramento"] == "logout" and s["encerrada_em"] is not None
    [aud] = _auditoria(banco, "logout")
    assert aud["sessao_id"] == s["id"] and aud["ator"] == "ana"
    assert c.get("/feed").status_code == 303  # o cookie foi apagado e a sessão não vale mais


def test_post_sem_csrf_ou_de_outra_origem_da_403_e_audita(banco):
    c = cliente(banco.url_app)
    assert c.enviar("/sair", com_csrf=False).status_code == 403
    assert c.enviar("/sair", origem="http://evil.example").status_code == 403
    assert c.enviar("/sair", origem=None).status_code == 403  # sem Origin nem Referer
    negados = _auditoria(banco, "acesso_negado")
    assert [(a["entidade_id"], a["depois"]["motivo"]) for a in negados] == [("POST /sair", "csrf")] * 3
    assert _sessoes(banco)[0]["encerrada_em"] is None
    assert c.post("/sair", headers={"X-CSRF-Token": c.csrf_token, "Origin": "http://testserver"}).status_code == 303


def test_referer_do_painel_vale_sem_origin(banco):
    c = cliente(banco.url_app)
    resposta = c.post("/sair", data={"csrf_token": c.csrf_token}, headers={"Referer": "http://testserver/mapa"})
    assert resposta.status_code == 303


# ---- sessão ----------------------------------------------------------------------------------------------
def test_sem_sessao_redireciona_para_entrar_com_destino(banco):
    c = ClienteWeb(app_de_teste(banco.url_app))
    resposta = c.get("/mapa", params={"a": "1"})
    assert resposta.status_code == 303
    assert resposta.headers["location"] == "/app/entrar?destino=%2Fmapa%3Fa%3D1"
    assert consulta(banco, "SELECT count(*) AS n FROM nucleo.auditoria") == [{"n": 0}]  # anônimo não audita
    assert c.post("/sair").headers["location"] == "/app/entrar"


def test_sessao_expira_por_inatividade(banco):
    relogio = RelogioFalso(INICIO)
    c = cliente(banco.url_app, relogio)
    relogio.avancar(timedelta(minutes=29, seconds=59))
    assert c.get("/feed").status_code == 200
    relogio.avancar(timedelta(minutes=30))
    resposta = c.get("/feed")
    assert resposta.status_code == 303
    assert resposta.headers["location"] == "/app/entrar?destino=%2Ffeed&msg=sessao_expirada"
    [s] = _sessoes(banco)
    assert s["motivo_encerramento"] == "inatividade"


def test_sessao_expira_no_limite_de_8_horas_mesmo_em_uso(banco):
    relogio = RelogioFalso(INICIO)
    c = cliente(banco.url_app, relogio)
    for _ in range(23):  # 23 × 20 min = 7 h 40 min
        relogio.avancar(timedelta(minutes=20))
        assert c.get("/feed").status_code == 200
    relogio.avancar(timedelta(minutes=20))
    assert c.get("/feed").status_code == 303
    assert _sessoes(banco)[0]["motivo_encerramento"] == "expirada"


def test_ultimo_uso_atualizado_no_maximo_uma_vez_por_minuto(banco):
    relogio = RelogioFalso(INICIO)
    c = cliente(banco.url_app, relogio)
    relogio.avancar(timedelta(seconds=59))
    c.get("/feed")
    assert _sessoes(banco)[0]["ultimo_uso_em"] == INICIO
    relogio.avancar(timedelta(seconds=1))
    c.get("/feed")
    assert _sessoes(banco)[0]["ultimo_uso_em"] == INICIO + timedelta(minutes=1)


def test_aviso_de_informacoes_novas_nao_renova_a_sessao(banco):  # D010-03, ADR-94 do plano 008 (T01)
    relogio = RelogioFalso(INICIO)
    c = cliente(banco.url_app, relogio)
    for _ in range(14):  # a barra do React consulta a cada 2 min: 28 min só de `/api/estado`
        relogio.avancar(timedelta(minutes=2))
        assert c.get("/api/estado").status_code == 200
    assert _sessoes(banco)[0]["ultimo_uso_em"] == INICIO
    relogio.avancar(timedelta(minutes=2))  # 30 min sem uso real
    r = c.get("/api/estado")
    assert r.status_code == 401 and "msg=sessao_expirada" in r.json()["entrar"]
    assert _sessoes(banco)[0]["motivo_encerramento"] == "inatividade"


def test_uso_real_continua_renovando_a_sessao(banco):
    relogio = RelogioFalso(INICIO)
    c = cliente(banco.url_app, relogio)
    relogio.avancar(timedelta(minutes=5))
    assert c.get("/api/sessao").status_code == 200
    assert _sessoes(banco)[0]["ultimo_uso_em"] == INICIO + timedelta(minutes=5)


def test_token_adulterado_ou_inventado_nao_entra(banco):
    c = cliente(banco.url_app)
    for falso in (c.token_sessao[:-2] + "xx", "inventado", "x" * 500):
        outro = ClienteWeb(c.app)
        outro.cookies.set("painel_sessao", falso)
        assert outro.get("/feed").status_code == 303
    assert c.get("/feed").status_code == 200


# ---- autorização -------------------------------------------------------------------------------------------
def test_leitura_nao_ve_auditoria_e_a_negacao_e_auditada(banco):
    c = cliente(banco.url_app, usuario="leo")
    resposta = c.get("/auditoria")
    assert resposta.status_code == 403
    assert "O seu perfil não tem permissão" in resposta.text
    [aud] = _auditoria(banco, "acesso_negado")
    assert aud["ator"] == "leo" and aud["perfil"] == "leitura" and aud["entidade_id"] == "GET /auditoria"
    assert aud["depois"] == {"metodo": "GET", "rota": "/auditoria", "permissao": "ver_auditoria", "motivo": "perfil"}
    assert cliente(banco.url_app, usuario="ana").get("/auditoria").status_code == 200


def test_toda_rota_declara_permissao(banco):
    """Toda rota declara a permissão com `exige()`, salvo as públicas (na API, só a entrada)."""
    app = app_de_teste(banco.url_app)
    caminhos = set()
    for caminho, rota in rotas_com_caminho(app.routes):
        if isinstance(rota, Mount):
            assert rota.path == "/estatico", f"montagem inesperada: {rota.path}"
            continue
        assert isinstance(rota, APIRoute), f"rota fora do padrão: {rota!r}"
        caminhos.add(caminho)
        if caminho in PUBLICAS and not caminho.startswith("/api"):
            continue
        if {(m, caminho) for m in rota.methods} <= PUBLICAS_API:
            continue
        assert permissoes_da_rota(rota), f"{sorted(rota.methods)} {caminho} não declara permissão (exige)"
    assert {"/", "/mapa", "/auditoria", "/sair", "/entrar", "/saude"} <= caminhos
    assert {"/api/sessao", "/api/feed", "/api/resumo-do-dia"} <= caminhos


def test_administradoras_da_sessao():
    from painel.acesso.perfis import Perfil

    def ctx(perfil):
        return ContextoAcesso("Ana", "teste:ana", "Ana", perfil, uuid.uuid4(), None, "t")

    assert administradoras_da_sessao(ctx(Perfil.ADMINISTRADORA), Permissao.EDITAR_PERFIL) == frozenset({"ana"})
    assert administradoras_da_sessao(ctx(Perfil.LEITURA), Permissao.EDITAR_PERFIL) == frozenset()


def test_servico_da_003_aceita_a_conexao_da_web(banco):
    """`exigir_administradora` exige conexão fora de transação: a conexão da web (autocommit) atende."""
    from painel.referencia.acesso import AcessoNegado, exigir_administradora

    app = app_de_teste(banco.url_app)

    @app.get("/_teste/servico")
    def servico(
        ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
        con: Annotated[psycopg.Connection, Depends(conexao)],
    ):
        try:
            exigir_administradora(
                con, ctx.ator, "editar o Perfil Fiscal", lista=administradoras_da_sessao(ctx, Permissao.EDITAR_PERFIL)
            )
        except AcessoNegado:
            return {"resultado": "negado"}
        return {"resultado": "ok"}

    adm = ClienteWeb(app)
    adm.entrar("ana")
    leitura = ClienteWeb(app)
    leitura.entrar("leo")
    assert adm.get("/_teste/servico").json() == {"resultado": "ok"}
    assert leitura.get("/_teste/servico").json() == {"resultado": "negado"}


# ---- render, cabeçalhos e erros ---------------------------------------------------------------------------
def test_contexto_comum_entregue_aos_templates(banco):
    app = app_de_teste(banco.url_app)

    @app.get("/_teste/contexto")
    def ver(request: Request, ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))]):
        dados = contexto_comum(request)
        return {
            "chaves": sorted(dados),
            "nav": [i.area for i in dados["nav"]],
            "area_ativa": dados["area_ativa"],
            "mensagens": [(m.nivel, m.texto) for m in dados["mensagens"]],
            "tema": dados["tema"],
            "rotulo_ambiente": dados["rotulo_ambiente"],
            "atualizacao": sorted(dados["atualizacao"]),
            "csrf_ok": dados["csrf_token"] == ctx.csrf_token,
        }

    leitura = ClienteWeb(app)
    leitura.entrar("leo")
    leitura.cookies.set("painel_tema", "escuro")
    dados = leitura.get("/_teste/contexto", params=[("msg", "salvo"), ("msg", "<script>"), ("msg", "salvo")]).json()
    assert dados["chaves"] == sorted(
        [
            "ctx",
            "csrf_token",
            "nav",
            "area_ativa",
            "titulo",
            "atualizacao",
            "mensagens",
            "tema",
            "ambiente",
            "rotulo_ambiente",
            "presumidos",
        ]
    )
    assert "auditoria" not in dados["nav"] and dados["nav"][0] == "dashboard" and len(dados["nav"]) == 9
    assert "chat" not in dados["nav"]  # o chatbot só existe no React (ADR-100); o menu React tem o item
    assert dados["mensagens"] == [["sucesso", "Alterações salvas."]]
    assert dados["tema"] == "escuro"
    assert dados["rotulo_ambiente"] == "Ambiente de demonstração · dados fictícios"
    assert dados["atualizacao"] == ["atualizado_em", "fontes_com_falha", "ha_fonte_com_falha"]
    assert dados["csrf_ok"] is True
    leitura.cookies.set("painel_tema", "roxo")
    assert leitura.get("/_teste/contexto").json()["tema"] is None


def test_cabecalhos_de_seguranca(banco):
    c = cliente(banco.url_app)
    for caminho in ("/", "/entrar", "/nao-existe", "/saude"):
        h = c.get(caminho).headers
        assert h["content-security-policy"].startswith("default-src 'self'; script-src 'self'"), caminho
        assert "frame-ancestors 'none'" in h["content-security-policy"]
        assert h["x-content-type-options"] == "nosniff" and h["referrer-policy"] == "same-origin"
        assert h["cache-control"] == "no-store", caminho
        assert "strict-transport-security" not in h


def test_paginas_em_construcao_e_saude(banco):
    c = cliente(banco.url_app)
    pagina = c.get("/auditoria")  # a 006 entregou /revisao; /auditoria (010) segue em construção
    assert pagina.status_code == 200 and "text/html" in pagina.headers["content-type"]
    assert "Auditoria" in pagina.text and "010" in pagina.text
    assert ClienteWeb(c.app).get("/saude").json() == {"estado": "ok"}


def test_pagina_404_e_500(banco):
    app = app_de_teste(banco.url_app)

    @app.get("/_teste/quebra")
    def quebra(ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))]):
        raise RuntimeError("falha proposital do teste")

    c = ClienteWeb(app, raise_server_exceptions=False)
    assert c.get("/nao-existe").status_code == 404
    c.entrar("ana")
    nao_existe = c.get("/nao-existe")
    assert nao_existe.status_code == 404 and "text/html" in nao_existe.headers["content-type"]
    quebrou = c.get("/_teste/quebra")
    assert quebrou.status_code == 500 and "falha proposital" not in quebrou.text
    assert quebrou.headers["content-security-policy"].startswith("default-src")
    assert quebrou.headers["cache-control"] == "no-store"


def test_https_usa_cookie_host_e_secure(banco):
    app = app_de_teste(banco.url_app, web_url_publica="https://painel.exemplo.invalid")
    c = ClienteWeb(app, base_url="https://painel.exemplo.invalid")
    c.get("/entrar")
    from painel.acesso import csrf

    pre = c.cookies.get("__Host-painel_login")
    assert pre
    resposta = c.post(
        "/entrar",
        data={"usuario": "ana", "senha": SENHA, "csrf_token": csrf.token_de_pre_sessao(pre)},
        headers={"Origin": "https://painel.exemplo.invalid"},
    )
    assert resposta.status_code == 303
    cookie = next(v for k, v in resposta.headers.multi_items() if k == "set-cookie" and "painel_sessao" in v)
    assert cookie.startswith("__Host-painel_sessao=") and "Secure" in cookie and "Path=/" in cookie
    assert "max-age=31536000" in c.get("/feed").headers["strict-transport-security"]


def test_limite_global_do_corpo(banco):  # auditoria de segurança: 64 KB, exceto cargas e evidências
    from painel.web.limite_corpo import MAX_CORPO, _excecao

    c = ClienteWeb(app_de_teste(banco.url_app))
    grande = c.post("/entrar", content=b"x" * (1024 * 1024), headers={"Content-Type": "application/octet-stream"})
    assert grande.status_code == 413 and grande.headers["X-Content-Type-Options"] == "nosniff"
    assert c.post("/entrar", content=b"x" * (MAX_CORPO + 1)).status_code == 413

    def pedacos():
        yield b"usuario=ana"

    sem_tamanho = c.post("/entrar", content=pedacos())  # Transfer-Encoding: chunked, sem Content-Length
    assert sem_tamanho.status_code == 411
    assert c.post("/entrar", data={"usuario": "ana", "senha": "x"}).status_code not in (411, 413)
    assert _excecao("/referencias/cargas") and _excecao(f"/acoes/{uuid.uuid4()}/evidencias")
    assert not _excecao("/referencias/cargas/1/decisao") and not _excecao("/acoes/x/evidencias/y")
