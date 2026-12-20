"""Endereços do filtro de relevância (spec 004 §5.4) no servidor: só redirecionam para o React (ADR-100).

As telas Jinja2 (feed, Descartados e detalhe do item) e os formulários de reclassificar e confirmar descarte saíram
em 20/12/2026; o React usa a API (`painel.web.api.feed`), com a mesma regra e auditoria. Os endereços antigos
continuam válidos (favoritos, links de alerta e os `href` da API) e exigem sessão e `VER` como antes:

- `GET /feed` → `/app/feed`; `GET /relevancia/descartados` → `/app/descartados`; `GET /itens/{id}` →
  `/app/itens/{id}` (id que não é UUID → 404), sempre com a mesma consulta.

Ficam aqui a configuração da 004 (carregada na subida) e os auxiliares que a API reaproveita.
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse

from painel.acesso.autorizacao import exige
from painel.acesso.contexto import ContextoAcesso
from painel.acesso.perfis import Permissao
from painel.relevancia import config as rconfig
from painel.relevancia.config import PRESUMIDO_365
from painel.web import presumidos
from painel.web.rotas.app_react import para_o_app

roteador = APIRouter()

JUSTIFICATIVA_MIN, JUSTIFICATIVA_MAX = 10, 1000

_CFG = rconfig.carregar()  # falha alta na subida se o arquivo estiver inválido (Princípio 5)
# PRESUMIDO(fis-d004-12): faixa de 31 a 365 dias só sobe para média com alteração estrutural
presumidos.registrar(PRESUMIDO_365, _CFG.presumidos[PRESUMIDO_365])


def _cfg() -> rconfig.ConfigRelevancia:
    return _CFG


def _item_id(item_id: str) -> str:
    try:
        return str(UUID(item_id))
    except ValueError:
        raise HTTPException(404, "Item inexistente.") from None


def _temas(con: psycopg.Connection) -> tuple[tuple[str, str], ...]:
    from painel.referencia.perfil import LeitorPerfil, PerfilAusente

    try:
        p = LeitorPerfil().vigente(con)
    except PerfilAusente:
        return ()
    return tuple((c, t.nome) for c, t in p.temas.items())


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
