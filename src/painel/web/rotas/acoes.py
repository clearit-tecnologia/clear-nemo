"""Endereços do plano de ação (spec 006 §5.2, §5.4, §5.6) no servidor: redirecionam para o React (ADR-100), e o
download da evidência.

As telas Jinja2 (lista e detalhe) e os formulários de andamento (iniciar, concluir, cancelar) e de evidência saíram
em 20/12/2026; o React usa a API (`painel.web.api.acoes`), com os mesmos serviços. Os endereços antigos continuam
válidos e exigem sessão e `VER` como antes, com a mesma consulta: `GET /acoes` → `/app/acoes` e
`GET /acoes/{id}` → `/app/acoes/{id}`.

`GET /acoes/{id}/evidencias/{id}` continua aqui (não é tela: é o `href` de download que a API devolve): sai como
`attachment` + `nosniff`; link vira 303 para a URL gravada. Os presumidos da 006 sobre o plano, o filtro de estados e o
`limite_corpo` do upload ficam na API (`painel.web.api.acoes`).
"""

from __future__ import annotations

import logging
from typing import Annotated
from urllib.parse import quote
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse, Response

from painel.acesso.autorizacao import exige
from painel.acesso.contexto import ContextoAcesso
from painel.acesso.perfis import Permissao
from painel.nucleo.arquivos import ArquivoCorrompido
from painel.revisao import NaoEncontrado, evidencias
from painel.web.banco import conexao
from painel.web.rotas.app_react import para_o_app

log = logging.getLogger(__name__)
roteador = APIRouter()


@roteador.get("/acoes", include_in_schema=False)
def lista(request: Request, ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))]) -> RedirectResponse:
    return para_o_app(request, "/acoes")


@roteador.get("/acoes/{acao_id:uuid}", include_in_schema=False)
def detalhe(
    request: Request, acao_id: UUID, ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))]
) -> RedirectResponse:
    return para_o_app(request, f"/acoes/{acao_id}")


@roteador.get("/acoes/{acao_id:uuid}/evidencias/{evidencia_id:uuid}", include_in_schema=False)
def baixar(
    request: Request,
    acao_id: UUID,
    evidencia_id: UUID,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> Response:
    try:
        ev = evidencias.ler(con, str(acao_id), str(evidencia_id))
    except NaoEncontrado:
        raise HTTPException(404, "Evidência não encontrada.") from None
    if ev["tipo"] == "link":
        return RedirectResponse(ev["url"], status_code=303)
    arm = request.app.state.armazenamento
    if arm is None:
        raise HTTPException(503, "Armazenamento de arquivos não configurado (PAINEL_ARQUIVOS_DIR).")
    try:
        conteudo = arm.abrir(ev["arquivo_sha256"])
    except (FileNotFoundError, ArquivoCorrompido):
        log.error("evidência ausente ou corrompida no armazenamento", extra={"evidencia_id": str(ev["id"])})
        raise HTTPException(404, "O arquivo da evidência não está disponível; avise a equipe ClearAI.") from None
    nome = ev["nome_original"] or "evidencia"
    ascii_ = "".join(c if c.isascii() and (c.isalnum() or c in "._-") else "_" for c in nome)
    return Response(
        conteudo,
        media_type=ev["tipo_mime"] or "application/octet-stream",
        headers={
            "Content-Disposition": f"attachment; filename=\"{ascii_}\"; filename*=UTF-8''{quote(nome)}",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )
