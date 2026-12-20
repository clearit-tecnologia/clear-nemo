"""Endereços dos alertas (spec 009) no servidor: só redirecionam para o React (ADR-100).

As telas Jinja2 (caixa da lista `fiscal` e detalhe) e os formulários de "não lido" e "marcar como lidos" saíram em
20/12/2026; o React usa a API (`painel.web.api.alertas`): abrir o detalhe pela API marca como lido, e a lista da
equipe ClearAI continua fora (P10). Os endereços antigos continuam válidos (links dos e-mails e do Teams) e exigem
sessão e `VER` como antes, com a mesma consulta: `GET /alertas` → `/app/alertas`; `GET /alertas/{id}` →
`/app/alertas/{id}`.
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse

from painel.acesso.autorizacao import exige
from painel.acesso.contexto import ContextoAcesso
from painel.acesso.perfis import Permissao
from painel.alertas import presumidos as presumidos_009
from painel.web.rotas.app_react import para_o_app

roteador = APIRouter()

presumidos_009.registrar()  # PRESUMIDO(m365-teams), PRESUMIDO(m365-email), PRESUMIDO(m365-clearai), C4


@roteador.get("/alertas", include_in_schema=False)
def lista(request: Request, ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))]) -> RedirectResponse:
    return para_o_app(request, "/alertas")


@roteador.get("/alertas/{alerta_id:uuid}", include_in_schema=False)
def detalhe(
    request: Request, alerta_id: UUID, ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))]
) -> RedirectResponse:
    return para_o_app(request, f"/alertas/{alerta_id}")
