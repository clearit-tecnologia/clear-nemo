"""Limite global do corpo da requisição (middleware ASGI puro, decide só pelos cabeçalhos, sem ler o corpo).

- `Content-Length` acima de `MAX_CORPO` (64 KB) ou inválido → 413.
- POST sem `Content-Length` (ex.: `Transfer-Encoding: chunked`) → 411.
- Em `/api/*` a recusa vem em JSON pt-BR (`painel.web.api.erros`).
- Exceções com limite próprio, aplicado na rota: `POST /referencias/cargas` (`limite_upload`),
  `POST /api/referencias/cargas` (`api.referencias.limite_corpo`) e `POST /api/acoes/{id}/evidencias`
  (`limite_corpo`; o formulário `POST /acoes/{id}/evidencias` saiu em 20/12/2026).
"""

from __future__ import annotations

import logging
import re

from starlette.responses import PlainTextResponse, Response
from starlette.types import ASGIApp, Receive, Scope, Send

from painel.web.api import erros as erros_api

log = logging.getLogger(__name__)

MAX_CORPO = 64 * 1024
EXCECOES = (
    re.compile(r"/referencias/cargas"),
    re.compile(r"/api/referencias/cargas"),
    re.compile(r"/api/acoes/[^/]+/evidencias"),
)


def _excecao(caminho: str) -> bool:
    return any(p.fullmatch(caminho) for p in EXCECOES)


def _recusa(caminho: str, status: int, texto: str) -> Response:
    if erros_api.caminho_eh_api(caminho):
        return erros_api.resposta(status)
    return PlainTextResponse(texto, status)


class LimiteCorpo:
    def __init__(self, app: ASGIApp, *, maximo: int = MAX_CORPO) -> None:
        self.app = app
        self.maximo = maximo

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or _excecao(scope["path"]):
            await self.app(scope, receive, send)
            return
        bruto = next((v for k, v in scope["headers"] if k == b"content-length"), None)
        if bruto is None:
            if scope["method"] == "POST":
                log.warning("corpo recusado: sem Content-Length", extra={"caminho": scope["path"], "status": 411})
                await _recusa(scope["path"], 411, "Informe o tamanho do envio (Content-Length).")(scope, receive, send)
                return
        elif not bruto.isdigit() or int(bruto) > self.maximo:
            log.warning("corpo recusado: grande demais", extra={"caminho": scope["path"], "status": 413})
            await _recusa(scope["path"], 413, "Envio grande demais.")(scope, receive, send)
            return
        await self.app(scope, receive, send)
