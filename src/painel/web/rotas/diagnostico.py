"""Endereço do pré-diagnóstico (spec 005) no servidor: só redireciona para o React (ADR-100).

A tela Jinja2 só leitura saiu em 20/12/2026: `GET /revisao/diagnosticos/{id}` → `/app/revisao/{id}` (a tela React da
revisão mostra o mesmo pré-diagnóstico, servido por `GET /api/revisao/{id}`), com a mesma consulta e exigindo sessão
e `VER` como antes. Id que não é UUID → 404.

Os presumidos da 005 são registrados pela API da revisão (`painel.web.api.revisao`).
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse

from painel.acesso.autorizacao import exige
from painel.acesso.contexto import ContextoAcesso
from painel.acesso.perfis import Permissao
from painel.web.rotas.app_react import para_o_app

roteador = APIRouter()


@roteador.get("/revisao/diagnosticos/{diagnostico_id}", include_in_schema=False)
def detalhe(
    request: Request, diagnostico_id: str, ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))]
) -> RedirectResponse:
    try:
        did = UUID(diagnostico_id)
    except ValueError:
        raise HTTPException(404, "Pré-diagnóstico não encontrado.") from None
    return para_o_app(request, f"/revisao/{did}")
