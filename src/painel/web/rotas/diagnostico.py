"""Tela do pré-diagnóstico (spec 005; revisão na 006): detalhe só leitura.

`GET /revisao/diagnosticos/{id}` → `diagnostico/detalhe.html` com o dict `diag` de `painel.diagnostico.consulta`.
Id que não é UUID ou diagnóstico inexistente → 404.
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, Response

from painel.acesso.autorizacao import exige
from painel.acesso.contexto import ContextoAcesso
from painel.acesso.perfis import Permissao
from painel.diagnostico import consulta
from painel.diagnostico.regras import juridico, prioridade
from painel.web import presumidos
from painel.web.banco import conexao
from painel.web.render import renderizar

roteador = APIRouter()

# PRESUMIDO(fis-d005-03), PRESUMIDO(fis-d005-15), PRESUMIDO(dir-d005-06): exibidos com o selo na tela
presumidos.registrar(
    prioridade.PRESUMIDO_ID, "Cortes de urgência e matriz urgência × esforço aguardam validação do fiscal."
)
presumidos.registrar(juridico.PRESUMIDO_ID, "Lista de termos que levam ao jurídico aguarda validação do fiscal.")
presumidos.registrar(juridico.DESTINO_PRESUMIDO_ID, "Quem é o jurídico (interno ou escritório) cabe à ClearIT.")


@roteador.get("/revisao/diagnosticos/{diagnostico_id}", response_class=HTMLResponse, include_in_schema=False)
def detalhe(
    request: Request,
    diagnostico_id: str,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> Response:
    try:
        UUID(diagnostico_id)
    except ValueError:
        raise HTTPException(404, "Pré-diagnóstico não encontrado.") from None
    diag = consulta.detalhe(con, diagnostico_id)
    if diag is None:
        raise HTTPException(404, "Pré-diagnóstico não encontrado.")
    return renderizar(request, "diagnostico/detalhe.html", {"diag": diag})
