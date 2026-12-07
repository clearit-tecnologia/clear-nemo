"""`GET /api/resumo-do-dia`: saudação, frases (por código, sem IA) e contagens do `painel.resumo_dia`.

`?todas=1` devolve todas as frases, sem o corte de 7 (o "Ver tudo"). As `contagens` vêm de consulta, no mesmo retrato
das frases.
"""

from __future__ import annotations

from typing import Annotated

import psycopg
from fastapi import APIRouter, Depends, Query, Request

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
    todas: Annotated[bool, Query(description="Todas as frases, sem o limite de 7 (o “Ver tudo”)")] = False,
) -> esquemas.ResumoDia:
    r = servico.montar(con, ctx, relogio=request.app.state.relogio, todas=todas)
    return esquemas.ResumoDia.model_validate(r)
