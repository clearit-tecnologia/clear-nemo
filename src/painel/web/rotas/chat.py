"""Endereços do chatbot (spec 007) no servidor: só redirecionam para o React (`/app/chat`, ADR-100; D006-31).

As telas Jinja2 saíram em 18/12/2026 (o formulário `POST /chat` também: o React usa a API, `/api/chat/...`). A regra
continua toda no Python (`painel.chatbot`), servida pela API (`painel.web.api.chat`, que também monta o serviço e
registra os presumidos da 007). Os endereços antigos continuam válidos (favoritos e links gravados) e exigem sessão e
`USAR_CHATBOT` como antes:

- `GET /chat` → `/app/chat` com a mesma consulta (`?pergunta=<id>` abre uma resposta gravada, só da dona).
- `GET /chat/historico` → `/app/chat?historico=1` com a mesma consulta (`escopo=global` continua exigindo
  `VER_AUDITORIA`, conferido pela API do histórico).
"""

from __future__ import annotations

from typing import Annotated
from urllib.parse import parse_qsl, urlencode

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse

from painel.acesso.autorizacao import exige
from painel.acesso.contexto import ContextoAcesso
from painel.acesso.perfis import Permissao

roteador = APIRouter()

APP_CHAT = "/app/chat"


@roteador.get("/chat", include_in_schema=False)
def chat(request: Request, ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.USAR_CHATBOT))]) -> RedirectResponse:
    consulta = request.url.query
    return RedirectResponse(APP_CHAT + (f"?{consulta}" if consulta else ""), status_code=303)


@roteador.get("/chat/historico", include_in_schema=False)
def historico(
    request: Request, ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.USAR_CHATBOT))]
) -> RedirectResponse:
    resto = [(k, v) for k, v in parse_qsl(request.url.query, keep_blank_values=True) if k != "historico"]
    return RedirectResponse(f"{APP_CHAT}?{urlencode([('historico', '1'), *resto])}", status_code=303)
