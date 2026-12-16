"""Original arquivado de um item (spec 008 CA008-08, ADR-92; T07): `GET /itens/{id}/versoes/{versao_id}/original`.

- A versão tem de ser de um documento do próprio item; senão 404 (não se lê arquivo por id solto).
- O conteúdo é conferido pelo hash no armazenamento (`Armazenamento.abrir`); arquivo ausente ou divergente → 404.
- `nosniff` sempre (middleware). HTML de portal, SVG, XML e qualquer tipo que o navegador executaria vão como anexo,
  com CSP `sandbox` (somada à política padrão): nunca rodam na origem do painel. PDF, texto puro e imagens
  rasterizadas abrem na aba.
"""

from __future__ import annotations

import logging
from typing import Annotated
from urllib.parse import quote
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response

from painel.acesso.autorizacao import exige
from painel.acesso.contexto import ContextoAcesso
from painel.acesso.perfis import Permissao
from painel.dashboard import origem
from painel.nucleo.arquivos import ArquivoCorrompido
from painel.web.banco import conexao

roteador = APIRouter()
log = logging.getLogger(__name__)
LIMITE_VERSAO_ID = 2**63 - 1  # bigserial


def _nome(versao: dict, tipo: str) -> str:
    if versao.get("nome_original"):
        return versao["nome_original"]
    extensao = {"application/pdf": ".pdf", "text/html": ".html", "text/plain": ".txt"}.get(tipo, "")
    return f"original-versao-{versao['numero']}{extensao}"


def _disposicao(modo: str, nome: str) -> str:
    ascii_ = "".join(c if c.isascii() and (c.isalnum() or c in "._-") else "_" for c in nome) or "original"
    return f"{modo}; filename=\"{ascii_}\"; filename*=UTF-8''{quote(nome)}"


@roteador.get("/itens/{item_id:uuid}/versoes/{versao_id:int}/original", include_in_schema=False)
def original(
    request: Request,
    item_id: UUID,
    versao_id: int,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> Response:
    if not 0 < versao_id <= LIMITE_VERSAO_ID:
        raise HTTPException(404, "Versão inexistente para este item.")
    versao = origem.versao_do_item(con, str(item_id), versao_id)
    if versao is None:
        raise HTTPException(404, "Versão inexistente para este item.")
    arm = request.app.state.armazenamento
    if arm is None:
        raise HTTPException(503, "Armazenamento de arquivos não configurado (PAINEL_ARQUIVOS_DIR).")
    try:
        conteudo = arm.abrir(versao["sha256"])
    except (FileNotFoundError, ArquivoCorrompido) as erro:
        log.error(
            "original arquivado ausente ou corrompido",
            extra={"item_id": str(item_id), "versao_id": versao_id, "erro": type(erro).__name__},
        )
        raise HTTPException(404, "O original desta versão não está disponível; avise a equipe ClearAI.") from None
    tipo = origem.tipo_base(versao["tipo_mime"]) or "application/octet-stream"
    nome = _nome(versao, tipo)
    if origem.exibivel(tipo):
        cabecalhos = {"Content-Disposition": _disposicao("inline", nome)}
    else:
        cabecalhos = {"Content-Disposition": _disposicao("attachment", nome),
                      "Content-Security-Policy": origem.CSP_ORIGINAL}  # fmt: skip
    media = versao["tipo_mime"] if origem.exibivel(tipo) else tipo
    return Response(conteudo, media_type=media, headers=cabecalhos | {"X-Content-Type-Options": "nosniff"})
