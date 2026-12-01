"""Dashboard (`GET /`, spec 008): prioridades da semana, feeds Governo × Mercado, cartões por tema, pendências de
processamento (só administradoras) e saúde da coleta. Só leitura; a montagem é do `painel.dashboard.servico`."""

from __future__ import annotations

from typing import Annotated

import psycopg
from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse

from painel.acesso.autorizacao import exige
from painel.acesso.contexto import ContextoAcesso
from painel.acesso.perfis import Permissao
from painel.dashboard import servico
from painel.nucleo import tempo
from painel.web.banco import conexao
from painel.web.render import renderizar

roteador = APIRouter()


@roteador.get("/", response_class=HTMLResponse, include_in_schema=False)
def dashboard(
    request: Request,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> HTMLResponse:
    p = servico.montar(con, ctx, hoje=tempo.hoje_local(request.app.state.relogio))
    contexto = {"titulo": "Dashboard", "painel": p, "atualizacao": p.atualizacao}
    return renderizar(request, "dashboard/index.html", contexto)
