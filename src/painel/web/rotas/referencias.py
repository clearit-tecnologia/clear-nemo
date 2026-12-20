"""Endereços das tabelas de referência (spec 003 §5.3 e §5.4) no servidor: só redirecionam para o React (ADR-100).

As telas Jinja2 (situação, envio, carga, pendências e registros vigentes) e os formulários de envio e de decisão da
carga saíram em 20/12/2026; o React usa a API (`painel.web.api.referencias`), com os mesmos serviços e a mesma
privacidade (Princípio 4; D003-14). Os endereços antigos continuam válidos e exigem sessão e a mesma permissão de antes,
sempre com a mesma consulta:

- `GET /referencias` → `/app/referencias` (`VER`);
- `GET /referencias/cargas` → `/app/referencias/enviar` (`UPLOAD_REFERENCIA`);
- `GET /referencias/cargas/{id}` → `/app/referencias/cargas/{id}` (`VER`; id que não é número → 404);
- `GET /referencias/pendencias` → `/app/referencias/pendencias` (`VER_REFERENCIA_INDIVIDUAL`);
- `GET /referencias/tabelas/{tabela}` → `/app/referencias/tabelas/{tabela}` (`VER_REFERENCIA_INDIVIDUAL`; tabela
  inexistente → 404).
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse

from painel.acesso.autorizacao import exige
from painel.acesso.contexto import ContextoAcesso
from painel.acesso.perfis import Permissao
from painel.referencia import consultas_web
from painel.web.rotas.app_react import para_o_app

roteador = APIRouter()


@roteador.get("/referencias", include_in_schema=False)
def ver(request: Request, ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))]) -> RedirectResponse:
    return para_o_app(request, "/referencias")


@roteador.get("/referencias/cargas", include_in_schema=False)
def enviar(
    request: Request, ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.UPLOAD_REFERENCIA))]
) -> RedirectResponse:
    return para_o_app(request, "/referencias/enviar")


@roteador.get("/referencias/cargas/{carga_id}", include_in_schema=False)
def carga(
    request: Request, carga_id: str, ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))]
) -> RedirectResponse:
    if not carga_id.isdigit() or len(carga_id) > 18:
        raise HTTPException(404, "Carga inexistente.")
    return para_o_app(request, f"/referencias/cargas/{int(carga_id)}")


@roteador.get("/referencias/pendencias", include_in_schema=False)
def pendencias(
    request: Request, ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER_REFERENCIA_INDIVIDUAL))]
) -> RedirectResponse:
    return para_o_app(request, "/referencias/pendencias")


@roteador.get("/referencias/tabelas/{tabela}", include_in_schema=False)
def tabela(
    request: Request, tabela: str, ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER_REFERENCIA_INDIVIDUAL))]
) -> RedirectResponse:
    if tabela not in consultas_web.TABELAS:
        raise HTTPException(404, "Tabela de referência inexistente.")
    return para_o_app(request, f"/referencias/tabelas/{tabela}")
