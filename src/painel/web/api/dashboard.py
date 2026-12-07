"""`GET /api/dashboard`: o `PainelDashboard` da 008 serializado (pendências `null` para o perfil leitura)."""

from __future__ import annotations

from typing import Annotated

import psycopg
from fastapi import APIRouter, Depends, Request

from painel.acesso.autorizacao import exige
from painel.acesso.contexto import ContextoAcesso
from painel.acesso.perfis import Permissao
from painel.dashboard import servico
from painel.nucleo import tempo
from painel.web.api import esquemas
from painel.web.banco import conexao

roteador = APIRouter(tags=["dashboard"])


@roteador.get("/dashboard", response_model=esquemas.Dashboard)
def dashboard(
    request: Request,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> esquemas.Dashboard:
    p = servico.montar(con, ctx, hoje=tempo.hoje_local(request.app.state.relogio))
    return esquemas.Dashboard.model_validate(p)
