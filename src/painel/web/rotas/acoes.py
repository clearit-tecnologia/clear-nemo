"""Endereços do plano de ação (spec 006 §5.2, §5.4, §5.6) no servidor: redirecionam para o React (ADR-100), e o
download da evidência.

As telas Jinja2 (lista e detalhe) e os formulários de andamento (iniciar, concluir, cancelar) e de evidência saíram
em 20/12/2026; o React usa a API (`painel.web.api.acoes`), com os mesmos serviços. Os endereços antigos continuam
válidos e exigem sessão e `VER` como antes, com a mesma consulta: `GET /acoes` → `/app/acoes` e
`GET /acoes/{id}` → `/app/acoes/{id}`.

`GET /acoes/{id}/evidencias/{id}` continua aqui (não é tela: é o `href` de download que a API devolve): sai como
`attachment` + `nosniff`; link vira 303 para a URL gravada. `limite_corpo` é usado pelo upload da API: roda **antes**
do `exige` (que lê o corpo para o CSRF): sem `Content-Length` → 411, acima de 26 MB → 413.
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
from painel.revisao import PRESUMIDO_ANTIVIRUS, PRESUMIDO_EVIDENCIA, PRESUMIDO_ORDEM, NaoEncontrado, evidencias
from painel.web import presumidos
from painel.web.banco import conexao
from painel.web.rotas.app_react import para_o_app

log = logging.getLogger(__name__)
roteador = APIRouter()

presumidos.registrar(
    PRESUMIDO_ORDEM,
    "Ordem de início: atrasadas, vencendo em até 2 dias, depois faixa de urgência e menor esforço primeiro.",
)
presumidos.registrar(PRESUMIDO_EVIDENCIA, "Tipos e tamanho das evidências (até 25 MB) e guarda de 5 anos.")
presumidos.registrar(PRESUMIDO_ANTIVIRUS, "Sem antivírus na demo; a verificação de arquivos cabe à TI da ClearIT.")

MAX_CORPO_EVIDENCIA = 26 * 1024 * 1024
FILTRO_ESTADOS = (
    ("abertas", "Abertas"),
    ("a_fazer", "A fazer"),
    ("em_andamento", "Em andamento"),
    ("concluida", "Concluídas"),
    ("cancelada", "Canceladas"),
)


def limite_corpo(request: Request) -> None:
    """Antes de qualquer leitura do corpo (e antes do `exige`)."""
    bruto = request.headers.get("content-length")
    if bruto is None:
        raise HTTPException(411, "Informe o tamanho do envio (Content-Length).")
    if not bruto.isdigit() or int(bruto) > MAX_CORPO_EVIDENCIA:
        raise HTTPException(413, "Arquivo grande demais.")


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
