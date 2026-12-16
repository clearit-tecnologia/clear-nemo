"""Autorização no servidor (spec 010 §5.2): toda rota declara a permissão com `Depends(exige(Permissao.X))`.

- Sem sessão: redireciona para `/app/entrar?destino=<caminho>` (sem auditoria: é ruído anônimo; plano 010 §6).
- Método que altera dados (POST, PUT, PATCH, DELETE): exige `Origin`/`Referer` permitido e o token CSRF da
  sessão (campo `csrf_token` do formulário ou cabeçalho `X-CSRF-Token`).
- Perfil sem a permissão ou CSRF inválido: 403 em pt-BR + auditoria `acesso_negado`.
"""

from __future__ import annotations

import ipaddress
from collections.abc import Callable
from typing import Annotated

import psycopg
from fastapi import Depends, HTTPException, Request

from painel.acesso import auditoria_web, csrf, sessao
from painel.acesso.contexto import ContextoAcesso
from painel.acesso.perfis import Permissao
from painel.web.banco import conexao

METODOS_SEGUROS = frozenset({"GET", "HEAD", "OPTIONS"})
TIPOS_FORMULARIO = ("application/x-www-form-urlencoded", "multipart/form-data")
PREFIXO_API = "/api/"  # mesmo de `painel.web.api.erros` (importá-lo aqui seria circular)
MENSAGEM_PERFIL = "O seu perfil não tem permissão para esta ação."
MENSAGEM_CSRF = "A página expirou ou a requisição não veio do painel. Recarregue a página e tente de novo."
# Consultas automáticas da tela, que não contam como uso: não renovam a sessão (D010-03, ADR-94 do plano 008).
ROTAS_SEM_TOQUE = frozenset({"/api/estado"})


class SemSessao(Exception):
    """Requisição sem sessão válida; o tratador redireciona para a entrada."""

    def __init__(self, destino: str | None) -> None:
        super().__init__("sem sessão")
        self.destino = destino


def nome_cookie_sessao(https: bool) -> str:
    # `__Host-` exige Secure, Path=/ e nenhum Domain: o navegador não aceita o cookie vindo de subdomínio.
    return "__Host-painel_sessao" if https else "painel_sessao"


def nome_cookie_pre_sessao(https: bool) -> str:
    return "__Host-painel_login" if https else "painel_login"


def ip_de(request: Request) -> str | None:
    """IP do socket (sem confiar em `X-Forwarded-For`; proxies confiáveis ficam para a fase B)."""
    host = request.client.host if request.client else None
    if not host:
        return None
    try:
        return str(ipaddress.ip_address(host))
    except ValueError:
        return None


def contexto_opcional(request: Request, con: Annotated[psycopg.Connection, Depends(conexao)]) -> ContextoAcesso | None:
    if hasattr(request.state, "ctx"):  # já carregado nesta requisição
        return request.state.ctx
    app = request.app
    cfg = app.state.cfg
    token = request.cookies.get(nome_cookie_sessao(cfg.https))
    ctx = sessao.carregar(
        con,
        token,
        ip=ip_de(request),
        relogio=app.state.relogio,
        inatividade=app.state.inatividade,
        tocar=request.url.path not in ROTAS_SEM_TOQUE,
    )
    request.state.ctx = ctx
    request.state.sessao_vencida = bool(token) and ctx is None
    return ctx


def sessao_atual(request: Request, ctx: Annotated[ContextoAcesso | None, Depends(contexto_opcional)]) -> ContextoAcesso:
    if ctx is None:
        destino = None
        if request.method in METODOS_SEGUROS:
            destino = request.url.path + (f"?{request.url.query}" if request.url.query else "")
        raise SemSessao(destino)
    return ctx


async def _token_enviado(request: Request) -> str | None:
    """Token CSRF enviado (cabeçalho ou campo do formulário). Só lê o corpo depois de a sessão ser válida:
    `exige` declara `sessao_atual` antes desta dependência. Na API (`/api/*`) vale só o cabeçalho, inclusive no
    multipart das evidências: o corpo nem é lido aqui."""
    if request.method in METODOS_SEGUROS:
        return None
    cabecalho = request.headers.get(csrf.CABECALHO)
    if cabecalho:
        return cabecalho
    if request.url.path.startswith(PREFIXO_API):
        return None
    if request.headers.get("content-type", "").startswith(TIPOS_FORMULARIO):
        valor = (await request.form()).get(csrf.CAMPO_FORMULARIO)
        return valor if isinstance(valor, str) else None
    return None


def modelo_da_rota(request: Request) -> str:
    rota = request.scope.get("route")
    return getattr(rota, "path", None) or "desconhecida"


def exige(permissao: Permissao) -> Callable[..., ContextoAcesso]:
    """Dependência FastAPI: devolve o `ContextoAcesso` ou levanta 403 (auditado) / `SemSessao`."""

    def dependencia(
        request: Request,
        ctx: Annotated[ContextoAcesso, Depends(sessao_atual)],
        token: Annotated[str | None, Depends(_token_enviado)],
        con: Annotated[psycopg.Connection, Depends(conexao)],
    ) -> ContextoAcesso:
        metodo, rota = request.method, modelo_da_rota(request)
        if metodo not in METODOS_SEGUROS:
            origem_ok = csrf.conferir_origem(
                request.headers.get("origin"), request.headers.get("referer"), request.app.state.cfg.origens_permitidas
            )
            if not (origem_ok and csrf.conferir_token(token, ctx.csrf_token)):
                auditoria_web.acesso_negado(con, ctx, metodo=metodo, rota=rota, permissao=str(permissao), motivo="csrf")
                raise HTTPException(status_code=403, detail=MENSAGEM_CSRF)
        if not ctx.pode(permissao):
            auditoria_web.acesso_negado(con, ctx, metodo=metodo, rota=rota, permissao=str(permissao), motivo="perfil")
            raise HTTPException(status_code=403, detail=MENSAGEM_PERFIL)
        return ctx

    dependencia.permissao = permissao  # type: ignore[attr-defined]  # lido pelo teste de cobertura das rotas
    dependencia.__name__ = f"exige_{permissao}"
    return dependencia


def administradoras_da_sessao(ctx: ContextoAcesso, permissao: Permissao) -> frozenset[str]:
    """Lista para o `lista=` de `referencia.acesso.exigir_administradora` (serviços da 003): a própria pessoa,
    se o perfil tiver a permissão; senão, lista vazia (o serviço recusa e audita)."""
    return frozenset({ctx.ator.strip().casefold()}) if ctx.pode(permissao) else frozenset()
