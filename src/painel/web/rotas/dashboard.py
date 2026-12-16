"""Endereços do dashboard (spec 008) no servidor: só redirecionam para o React (`/app`, ADR-100, T12).

As telas Jinja2 da demo saíram; a regra continua toda no Python (`painel.dashboard.servico`), servida pela API
(`/api/dashboard`, `/api/prioridades`, ...). Os endereços antigos continuam válidos (favoritos, links de alerta e
os `href` da API, que o React mapeia em `util/rotas.ts`) e exigem sessão como antes."""

from __future__ import annotations

from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse

from painel.acesso.autorizacao import exige
from painel.acesso.contexto import ContextoAcesso
from painel.acesso.perfis import Permissao

roteador = APIRouter()

APP = "/app"


def _para_o_app(request: Request, caminho: str) -> RedirectResponse:
    consulta = request.url.query
    return RedirectResponse(APP + caminho + (f"?{consulta}" if consulta else ""), status_code=303)


@roteador.get("/", include_in_schema=False)
def dashboard(request: Request, ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))]) -> RedirectResponse:
    return _para_o_app(request, "/painel")


@roteador.get("/prioridades", include_in_schema=False)
def prioridades(request: Request, ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))]) -> RedirectResponse:
    return _para_o_app(request, "/prioridades")


@roteador.get("/vigencias", include_in_schema=False)
def vigencias(request: Request, ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))]) -> RedirectResponse:
    return _para_o_app(request, "/vigencias")


@roteador.get("/zona-franca", include_in_schema=False)
def zona_franca(request: Request, ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))]) -> RedirectResponse:
    return _para_o_app(request, "/zona-franca")


@roteador.get("/temas/{codigo}", include_in_schema=False)
def novidades_tema(
    codigo: str, request: Request, ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))]
) -> RedirectResponse:
    return _para_o_app(request, f"/temas/{quote(codigo[:80], safe='')}")


@roteador.get("/pendencias/{tipo}", include_in_schema=False)
def pendencia(
    tipo: str, request: Request, ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.RECLASSIFICAR))]
) -> RedirectResponse:
    return _para_o_app(request, f"/pendencias/{quote(tipo[:80], safe='')}")
