"""`GET /saude`: healthcheck do Compose (sem sessão e sem dado do painel)."""

from __future__ import annotations

from typing import Annotated

import psycopg
from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from painel.web.banco import conexao

roteador = APIRouter()


@roteador.get("/saude", include_in_schema=False)
def saude(con: Annotated[psycopg.Connection, Depends(conexao)]) -> JSONResponse:
    con.execute("SELECT 1").fetchone()  # banco fora do ar: a conexão já falhou e o tratador devolve 500
    return JSONResponse({"estado": "ok"})
