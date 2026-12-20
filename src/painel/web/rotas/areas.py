"""Endereço da Auditoria (spec 010) no servidor: só redireciona para o React (ADR-100).

A página "em construção" (Jinja2) saiu em 20/12/2026: `GET /auditoria` → `/app/auditoria` com a mesma consulta,
exigindo sessão e `VER_AUDITORIA` como antes (a negação continua auditada pelo `exige`).
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse

from painel.acesso.autorizacao import exige
from painel.acesso.contexto import ContextoAcesso
from painel.acesso.perfis import Permissao
from painel.web.rotas.app_react import para_o_app

roteador = APIRouter()


@roteador.get("/auditoria", include_in_schema=False)
def auditoria(
    request: Request, ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER_AUDITORIA))]
) -> RedirectResponse:
    return para_o_app(request, "/auditoria")
