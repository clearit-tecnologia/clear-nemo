"""Endereços do Mapa de Benefícios (spec 003 §5.2) no servidor: só redirecionam para o React (ADR-100).

As telas Jinja2 (Mapa vigente e detalhe do benefício) e os formulários de mudança de status e de decisão das sugestões
saíram em 20/12/2026; o React usa a API (`painel.web.api.mapa`), com o mesmo serviço da 003. Os endereços antigos
continuam válidos (favoritos, links do Dashboard e os `href` da API) e exigem sessão e `VER` como antes, sempre com a
mesma consulta: `GET /mapa` → `/app/mapa`; `GET /mapa/beneficios/{codigo}` → `/app/mapa/beneficios/{codigo}` (o
código inexistente é tratado pela tela, que recebe 404 da API).
"""

from __future__ import annotations

from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse

from painel.acesso.autorizacao import exige
from painel.acesso.contexto import ContextoAcesso
from painel.acesso.perfis import Permissao
from painel.web.rotas.app_react import para_o_app

roteador = APIRouter()


@roteador.get("/mapa", include_in_schema=False)
def ver(request: Request, ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))]) -> RedirectResponse:
    return para_o_app(request, "/mapa")


@roteador.get("/mapa/beneficios/{codigo}", include_in_schema=False)
def beneficio(
    request: Request, codigo: str, ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))]
) -> RedirectResponse:
    return para_o_app(request, f"/mapa/beneficios/{quote(codigo, safe='')}")
