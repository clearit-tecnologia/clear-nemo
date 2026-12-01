"""Entrada e saída (`/entrar`, `/sair`).

Na fase A a entrada é pelo provedor de teste (dev e demo). O formulário de entrada usa um token CSRF de
pré-sessão (cookie `painel_login`), e o `POST /entrar` também confere `Origin`/`Referer`.
"""

from __future__ import annotations

import re
import secrets
from typing import Annotated
from urllib.parse import urlsplit

import psycopg
from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from painel.acesso import auditoria_web, csrf, sessao
from painel.acesso.autorizacao import (
    MENSAGEM_CSRF,
    contexto_opcional,
    exige,
    ip_de,
    nome_cookie_pre_sessao,
    nome_cookie_sessao,
)
from painel.acesso.contexto import ContextoAcesso
from painel.acesso.perfis import Permissao
from painel.acesso.provedores import LoginRecusado
from painel.web.banco import conexao
from painel.web.render import renderizar

roteador = APIRouter()

LIMITE_DESTINO = 512
ERRO_CREDENCIAL = "Usuário ou senha inválidos."
ERRO_BLOQUEIO = "Muitas tentativas sem sucesso. Aguarde 5 minutos e tente de novo."
_CONTROLE = re.compile(r"[\x00-\x1f\x7f\\]")


def destino_seguro(destino: str | None) -> str:
    """Só caminho interno (anti open-redirect): começa com uma `/`, sem `//`, sem esquema, sem barra invertida
    nem caractere de controle. Qualquer outra coisa vira `/`."""
    if not destino or len(destino) > LIMITE_DESTINO or _CONTROLE.search(destino):
        return "/"
    if not destino.startswith("/") or destino.startswith("//"):
        return "/"
    partes = urlsplit(destino)
    if partes.scheme or partes.netloc:
        return "/"
    if partes.path in ("/entrar", "/sair"):
        return "/"
    return destino


def _definir_cookie(resposta: Response, nome: str, valor: str, *, https: bool) -> None:
    resposta.set_cookie(nome, valor, path="/", httponly=True, samesite="lax", secure=https)


def _apagar_cookie(resposta: Response, nome: str, *, https: bool) -> None:
    resposta.delete_cookie(nome, path="/", httponly=True, samesite="lax", secure=https)


def _tela_entrar(
    request: Request,
    pre_sessao: str,
    *,
    erro: str | None = None,
    usuario: str = "",
    destino: str = "/",
    status: int = 200,
) -> HTMLResponse:
    https = request.app.state.cfg.https
    resposta = renderizar(
        request,
        "acesso/entrar.html",
        {
            "erro": erro,
            "usuario": usuario,
            "destino": destino,
            "csrf_login": csrf.token_de_pre_sessao(pre_sessao),
            "titulo": "Entrar",
        },
        status=status,
    )
    _definir_cookie(resposta, nome_cookie_pre_sessao(https), pre_sessao, https=https)
    return resposta


@roteador.get("/entrar", response_class=HTMLResponse, include_in_schema=False)
def entrar_formulario(
    request: Request,
    ctx: Annotated[ContextoAcesso | None, Depends(contexto_opcional)],
    destino: str | None = None,
) -> Response:
    alvo = destino_seguro(destino)
    if ctx is not None:
        return RedirectResponse(alvo, status_code=303)
    https = request.app.state.cfg.https
    pre_sessao = request.cookies.get(nome_cookie_pre_sessao(https)) or secrets.token_urlsafe(32)
    return _tela_entrar(request, pre_sessao, destino=alvo)


@roteador.post("/entrar", include_in_schema=False)
def entrar(
    request: Request,
    con: Annotated[psycopg.Connection, Depends(conexao)],
    usuario: Annotated[str, Form(max_length=200)] = "",
    senha: Annotated[str, Form(max_length=1024)] = "",
    destino: Annotated[str, Form(max_length=LIMITE_DESTINO * 2)] = "/",
    csrf_token: Annotated[str, Form(max_length=200)] = "",
) -> Response:
    app = request.app
    cfg, provedor, limite = app.state.cfg, app.state.provedor, app.state.limite
    ip = ip_de(request)
    alvo = destino_seguro(destino)
    usuario = usuario.strip()[:80]
    request.state.ctx = None
    cookie_pre = request.cookies.get(nome_cookie_pre_sessao(cfg.https))

    origem_ok = csrf.conferir_origem(
        request.headers.get("origin"), request.headers.get("referer"), cfg.origens_permitidas
    )
    if not (origem_ok and cookie_pre and csrf.conferir_token(csrf_token, csrf.token_de_pre_sessao(cookie_pre))):
        auditoria_web.login_recusado(con, usuario_conhecido=None, motivo="csrf", ip=ip, provedor=provedor.nome)
        return _tela_entrar(
            request, secrets.token_urlsafe(32), erro=MENSAGEM_CSRF, usuario=usuario, destino=alvo, status=403
        )

    conhecido = usuario.lower() if provedor.conhece(usuario) else None
    if limite.bloqueado(usuario, ip):
        auditoria_web.login_recusado(
            con, usuario_conhecido=conhecido, motivo="bloqueado", ip=ip, provedor=provedor.nome
        )
        return _tela_entrar(request, cookie_pre, erro=ERRO_BLOQUEIO, usuario=usuario, destino=alvo, status=429)

    try:
        identidade = provedor.autenticar(usuario, senha)
    except LoginRecusado as recusa:
        bloqueou = limite.registrar_falha(usuario, ip)
        auditoria_web.login_recusado(
            con, usuario_conhecido=conhecido, motivo=recusa.motivo, ip=ip, provedor=provedor.nome
        )
        return _tela_entrar(
            request,
            cookie_pre,
            erro=ERRO_BLOQUEIO if bloqueou else ERRO_CREDENCIAL,
            usuario=usuario,
            destino=alvo,
            status=429 if bloqueou else 401,
        )

    limite.limpar(usuario, ip)
    with con.transaction():
        token, ctx = sessao.criar(
            con,
            identidade,
            ip=ip,
            user_agent=request.headers.get("user-agent"),
            relogio=app.state.relogio,
            maxima=app.state.maxima,
        )
    auditoria_web.login(con, ctx, provedor=provedor.nome)
    resposta = RedirectResponse(alvo, status_code=303)
    _definir_cookie(resposta, nome_cookie_sessao(cfg.https), token, https=cfg.https)  # token novo a cada entrada
    _apagar_cookie(resposta, nome_cookie_pre_sessao(cfg.https), https=cfg.https)
    return resposta


@roteador.post("/sair", include_in_schema=False)
def sair(
    request: Request,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> Response:
    cfg = request.app.state.cfg
    if sessao.encerrar(con, ctx.sessao_id, "logout", relogio=request.app.state.relogio):
        auditoria_web.logout(con, ctx)
    resposta = RedirectResponse("/entrar?msg=saiu", status_code=303)
    _apagar_cookie(resposta, nome_cookie_sessao(cfg.https), https=cfg.https)
    return resposta
