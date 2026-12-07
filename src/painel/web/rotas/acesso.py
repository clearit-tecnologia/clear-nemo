"""Entrada e saída (`/entrar`, `/sair`).

Na fase A a entrada é pelo provedor de teste (dev e demo). O formulário de entrada usa um token CSRF de
pré-sessão (cookie `painel_login`), e o `POST /entrar` também confere `Origin`/`Referer`.

A regra da entrada (origem, CSRF de pré-sessão, limite de tentativas, provedor, auditoria e sessão nova) fica em
`autenticar`, usada pelo formulário daqui e pela API da SPA (`painel.web.api.sessao`). Com o build da SPA presente,
`GET /entrar` redireciona para `/app/entrar`; o `POST /entrar` continua aceito, por compatibilidade.
"""

from __future__ import annotations

import re
import secrets
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated
from urllib.parse import urlencode, urlsplit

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
from painel.acesso.limite import MAX_RECUSAS_CSRF
from painel.acesso.perfis import Permissao
from painel.acesso.provedores import LoginRecusado
from painel.web.banco import conexao
from painel.web.render import renderizar

roteador = APIRouter()

LIMITE_DESTINO = 512
LIMITE_USUARIO = 200
LIMITE_SENHA = 1024
LIMITE_CSRF = 200
ERRO_CREDENCIAL = "Usuário ou senha inválidos."
ERRO_BLOQUEIO = "Muitas tentativas sem sucesso. Aguarde 5 minutos e tente de novo."
ENTRAR_SPA = "/app/entrar"
_CONTROLE = re.compile(r"[\x00-\x1f\x7f\\]")
MENSAGENS_ENTRADA = frozenset({"saiu", "sessao_expirada"})  # `msg=` aceito na URL de entrada
_CAMINHOS_DE_ACESSO = frozenset({"/entrar", "/sair", ENTRAR_SPA, ENTRAR_SPA + "/"})


def destino_seguro(destino: str | None, padrao: str = "/") -> str:
    """Só caminho interno (anti open-redirect): começa com uma `/`, sem `//`, sem esquema, sem barra invertida
    nem caractere de controle, e não é a própria entrada/saída. Qualquer outra coisa vira `padrao`."""
    if not destino or len(destino) > LIMITE_DESTINO or _CONTROLE.search(destino):
        return padrao
    if not destino.startswith("/") or destino.startswith("//"):
        return padrao
    partes = urlsplit(destino)
    if partes.scheme or partes.netloc:
        return padrao
    if partes.path in _CAMINHOS_DE_ACESSO:
        return padrao
    return destino


def aparar_usuario(usuario: str) -> str:
    return usuario.strip()[:80]


def url_entrar(destino: str | None = None, msg: str | None = None) -> str:
    """URL da entrada (tela da SPA): `/app/entrar?destino=...&msg=...`. Sem o build da SPA, `/app/entrar`
    devolve para a tela antiga (`/entrar`) com os mesmos parâmetros."""
    if msg not in MENSAGENS_ENTRADA:
        msg = None
    parametros = {chave: valor for chave, valor in (("destino", destino), ("msg", msg)) if valor}
    return ENTRAR_SPA + (f"?{urlencode(parametros)}" if parametros else "")


def build_spa_presente(request: Request) -> bool:
    return (Path(request.app.state.dir_app_react) / "index.html").is_file()


def _definir_cookie(resposta: Response, nome: str, valor: str, *, https: bool) -> None:
    resposta.set_cookie(nome, valor, path="/", httponly=True, samesite="lax", secure=https)


def _apagar_cookie(resposta: Response, nome: str, *, https: bool) -> None:
    resposta.delete_cookie(nome, path="/", httponly=True, samesite="lax", secure=https)


def pre_sessao_atual_ou_nova(request: Request) -> str:
    return request.cookies.get(nome_cookie_pre_sessao(request.app.state.cfg.https)) or secrets.token_urlsafe(32)


def definir_pre_sessao(resposta: Response, request: Request, pre_sessao: str) -> None:
    https = request.app.state.cfg.https
    _definir_cookie(resposta, nome_cookie_pre_sessao(https), pre_sessao, https=https)


def definir_sessao_nova(resposta: Response, request: Request, token: str) -> None:
    """Cookie de sessão novo (token novo a cada entrada) e pré-sessão apagada."""
    https = request.app.state.cfg.https
    _definir_cookie(resposta, nome_cookie_sessao(https), token, https=https)
    _apagar_cookie(resposta, nome_cookie_pre_sessao(https), https=https)


def apagar_sessao(resposta: Response, request: Request) -> None:
    https = request.app.state.cfg.https
    _apagar_cookie(resposta, nome_cookie_sessao(https), https=https)


@dataclass(frozen=True)
class ResultadoEntrada:
    """Desfecho de `autenticar`: `token` só no sucesso (`None` = recusada); nas recusas, `status` (401, 403 ou
    429), `motivo` (`credencial`, `bloqueio` ou `csrf`) e a `mensagem` em pt-BR para a pessoa."""

    token: str | None = None
    status: int = 200
    motivo: str | None = None
    mensagem: str | None = None


def autenticar(
    request: Request, con: psycopg.Connection, *, usuario: str, senha: str, csrf_enviado: str | None
) -> ResultadoEntrada:
    """Regra única da entrada (formulário e API): confere `Origin`/`Referer` e o CSRF de pré-sessão, o bloqueio
    por tentativas e a credencial no provedor; audita recusa e sucesso; no sucesso encerra a sessão ativa do
    cookie, se houver, e cria a sessão nova (token novo).
    Quem chama monta a resposta e os cookies (`definir_sessao_nova`). `usuario` já vem aparado
    (`aparar_usuario`)."""
    app = request.app
    cfg, provedor, limite = app.state.cfg, app.state.provedor, app.state.limite
    ip = ip_de(request)
    cookie_pre = request.cookies.get(nome_cookie_pre_sessao(cfg.https))

    origem_ok = csrf.conferir_origem(
        request.headers.get("origin"), request.headers.get("referer"), cfg.origens_permitidas
    )
    if not (origem_ok and cookie_pre and csrf.conferir_token(csrf_enviado, csrf.token_de_pre_sessao(cookie_pre))):
        # Auditada até `MAX_RECUSAS_CSRF` por IP na janela; a seguinte vira uma linha agregada e as demais da janela
        # não são gravadas. A resposta é sempre a mesma.
        recusas = app.state.recusas_csrf.registrar(ip)
        if recusas <= MAX_RECUSAS_CSRF:
            auditoria_web.login_recusado(con, usuario_conhecido=None, motivo="csrf", ip=ip, provedor=provedor.nome)
        elif recusas == MAX_RECUSAS_CSRF + 1:
            auditoria_web.login_recusado(
                con, usuario_conhecido=None, motivo="csrf_em_excesso", ip=ip, provedor=provedor.nome
            )
        return ResultadoEntrada(status=403, motivo="csrf", mensagem=MENSAGEM_CSRF)

    conhecido = usuario.lower() if provedor.conhece(usuario) else None
    if limite.bloqueado(usuario, ip):
        auditoria_web.login_recusado(
            con, usuario_conhecido=conhecido, motivo="bloqueado", ip=ip, provedor=provedor.nome
        )
        return ResultadoEntrada(status=429, motivo="bloqueio", mensagem=ERRO_BLOQUEIO)

    try:
        identidade = provedor.autenticar(usuario, senha)
    except LoginRecusado as recusa:
        bloqueou = limite.registrar_falha(usuario, ip)
        auditoria_web.login_recusado(
            con, usuario_conhecido=conhecido, motivo=recusa.motivo, ip=ip, provedor=provedor.nome
        )
        if bloqueou:
            return ResultadoEntrada(status=429, motivo="bloqueio", mensagem=ERRO_BLOQUEIO)
        return ResultadoEntrada(status=401, motivo="credencial", mensagem=ERRO_CREDENCIAL)

    limite.limpar(usuario, ip)
    token_atual = request.cookies.get(nome_cookie_sessao(cfg.https))
    with con.transaction():
        # Entrada com uma sessão ativa: encerra a atual antes de criar a nova (o token antigo deixa de valer). O
        # banco só aceita os motivos de `sessao.MotivoEncerramento` (não há "relogin"); "logout" é o equivalente.
        atual = sessao.carregar(con, token_atual, ip=ip, relogio=app.state.relogio, inatividade=app.state.inatividade)
        if atual is not None:
            sessao.encerrar(con, atual.sessao_id, "logout", relogio=app.state.relogio)
        token, ctx = sessao.criar(
            con,
            identidade,
            ip=ip,
            user_agent=request.headers.get("user-agent"),
            relogio=app.state.relogio,
            maxima=app.state.maxima,
        )
    auditoria_web.login(con, ctx, provedor=provedor.nome)
    return ResultadoEntrada(token=token)


def _tela_entrar(
    request: Request,
    pre_sessao: str,
    *,
    erro: str | None = None,
    usuario: str = "",
    destino: str = "/",
    status: int = 200,
) -> HTMLResponse:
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
    definir_pre_sessao(resposta, request, pre_sessao)
    return resposta


@roteador.get("/entrar", response_class=HTMLResponse, include_in_schema=False)
def entrar_formulario(
    request: Request,
    ctx: Annotated[ContextoAcesso | None, Depends(contexto_opcional)],
    destino: str | None = None,
    msg: str | None = None,
) -> Response:
    alvo = destino_seguro(destino)
    if ctx is not None:
        return RedirectResponse(alvo, status_code=303)
    if build_spa_presente(request):  # a tela de entrada é a da SPA; esta fica para quando não há build
        return RedirectResponse(url_entrar(alvo if alvo != "/" else None, msg), status_code=303)
    return _tela_entrar(request, pre_sessao_atual_ou_nova(request), destino=alvo)


@roteador.post("/entrar", include_in_schema=False)
def entrar(
    request: Request,
    con: Annotated[psycopg.Connection, Depends(conexao)],
    usuario: Annotated[str, Form(max_length=LIMITE_USUARIO)] = "",
    senha: Annotated[str, Form(max_length=LIMITE_SENHA)] = "",
    destino: Annotated[str, Form(max_length=LIMITE_DESTINO * 2)] = "/",
    csrf_token: Annotated[str, Form(max_length=LIMITE_CSRF)] = "",
) -> Response:
    alvo = destino_seguro(destino)
    usuario = aparar_usuario(usuario)
    request.state.ctx = None
    resultado = autenticar(request, con, usuario=usuario, senha=senha, csrf_enviado=csrf_token)
    if resultado.token is None:
        # CSRF recusado: pré-sessão nova; nas outras recusas, a mesma (o formulário continua válido).
        pre_sessao = secrets.token_urlsafe(32) if resultado.motivo == "csrf" else pre_sessao_atual_ou_nova(request)
        return _tela_entrar(
            request, pre_sessao, erro=resultado.mensagem, usuario=usuario, destino=alvo, status=resultado.status
        )
    resposta = RedirectResponse(alvo, status_code=303)
    definir_sessao_nova(resposta, request, resultado.token)
    return resposta


@roteador.post("/sair", include_in_schema=False)
def sair(
    request: Request,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> Response:
    encerrar_sessao(request, con, ctx)
    resposta = RedirectResponse(url_entrar(msg="saiu"), status_code=303)
    apagar_sessao(resposta, request)
    return resposta


def encerrar_sessao(request: Request, con: psycopg.Connection, ctx: ContextoAcesso) -> None:
    """Encerra a sessão (`logout`) e audita; usada pelo `POST /sair` e pela API."""
    if sessao.encerrar(con, ctx.sessao_id, "logout", relogio=request.app.state.relogio):
        auditoria_web.logout(con, ctx)
