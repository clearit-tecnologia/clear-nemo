"""`GET /api/resumo-do-dia`: saudação e frases do `painel.resumo_dia` (por código, sem IA)."""

from __future__ import annotations

from typing import Annotated

import psycopg
from fastapi import APIRouter, Depends, Request

from painel.acesso.autorizacao import exige
from painel.acesso.contexto import ContextoAcesso
from painel.acesso.perfis import Permissao
from painel.resumo_dia import servico
from painel.web.api import esquemas
from painel.web.banco import conexao

roteador = APIRouter(tags=["resumo do dia"])


@roteador.get("/resumo-do-dia", response_model=esquemas.ResumoDia)
def resumo_do_dia(
    request: Request,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> esquemas.ResumoDia:
    return esquemas.ResumoDia.model_validate(servico.montar(con, ctx, relogio=request.app.state.relogio))
