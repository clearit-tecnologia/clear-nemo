"""Endereços do filtro de relevância (spec 004 §5.4) no servidor: só redirecionam para o React (ADR-100).

As telas Jinja2 (feed, Descartados e detalhe do item) e os formulários de reclassificar e confirmar descarte saíram
em 20/12/2026; o React usa a API (`painel.web.api.feed`), com a mesma regra e auditoria. Os endereços antigos
continuam válidos (favoritos, links de alerta e os `href` da API) e exigem sessão e `VER` como antes:

- `GET /feed` → `/app/feed`; `GET /relevancia/descartados` → `/app/descartados`; `GET /itens/{id}` →
  `/app/itens/{id}` (id que não é UUID → 404), sempre com a mesma consulta.

A configuração da 004 e os auxiliares da decisão ficam na API (`painel.web.api.feed`, `painel.web.api.apoio`).
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse

from painel.acesso.autorizacao import exige
from painel.acesso.contexto import ContextoAcesso
from painel.acesso.perfis import Permissao
from painel.web.api.apoio import item_id as _item_id
from painel.web.rotas.app_react import para_o_app

roteador = APIRouter()


@roteador.get("/feed", include_in_schema=False)
def feed(request: Request, ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))]) -> RedirectResponse:
    return para_o_app(request, "/feed")


@roteador.get("/relevancia/descartados", include_in_schema=False)
def descartados(request: Request, ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))]) -> RedirectResponse:
    return para_o_app(request, "/descartados")


@roteador.get("/itens/{item_id}", include_in_schema=False)
def item(
    request: Request, item_id: str, ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))]
) -> RedirectResponse:
    return para_o_app(request, f"/itens/{_item_id(item_id)}")
