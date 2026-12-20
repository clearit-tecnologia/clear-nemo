"""Interface nova (SPA React em `web/`): `GET /app` e `GET /app/{caminho}` devolvem o `index.html` do build.

- O build do Vite sai em `estatico/app/` (`base` `/estatico/app/`); os assets com hash são servidos pela montagem
  `/estatico` e o roteador do React usa o `basename` `/app`, por isso todo caminho abaixo de `/app` cai aqui.
- Exige sessão (`Permissao.VER`): sem sessão, o tratador de `SemSessao` redireciona para
  `/app/entrar?destino=/app/...`.
- Exceção: `/app/entrar` é pública (tela de entrada da SPA, que usa `/api/sessao/entrada` e `POST /api/sessao`).
  Com sessão, vai direto ao destino seguro; sem build, responde 503 como o resto da SPA (a tela Jinja de entrada
  saiu em 20/12/2026, ADR-100: não há mais para onde devolver).
- `para_o_app` monta o 303 dos endereços antigos do servidor (`/feed`, `/revisao/...`, ...) para a tela React
  equivalente, com a mesma consulta.
- O diretório do build vem de `app.state.dir_app_react` (os testes injetam um diretório temporário).
- Sem build, responde 503 com uma página simples (o build é gerado à parte, com `npm run build` em `web/`).
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from painel.acesso.autorizacao import contexto_opcional, exige
from painel.acesso.contexto import ContextoAcesso
from painel.acesso.perfis import Permissao
from painel.web.rotas.acesso import ENTRAR_SPA, destino_seguro

roteador = APIRouter()

APP = "/app"

PAGINA_SEM_BUILD = """<!doctype html>
<html lang="pt-BR">
<head><meta charset="utf-8"><title>Interface nova indisponível · Nemo</title></head>
<body>
<h1>Interface nova indisponível</h1>
<p>Interface nova ainda não gerada: rode <code>npm run build</code> em web/.</p>
<p><a href="/">Voltar ao Nemo</a></p>
</body>
</html>
"""


def _index(request: Request) -> Path:
    return Path(request.app.state.dir_app_react) / "index.html"


def _responder(request: Request) -> HTMLResponse:
    # `Cache-Control: no-store` e a CSP vêm do middleware `CabecalhosSeguranca` (caminho fora de `/estatico`).
    try:
        conteudo = _index(request).read_text(encoding="utf-8")
    except FileNotFoundError:
        return HTMLResponse(PAGINA_SEM_BUILD, status_code=503)
    return HTMLResponse(conteudo)


def para_o_app(request: Request, caminho: str) -> RedirectResponse:
    """303 para `/app{caminho}` preservando a consulta (endereços antigos das telas Jinja2, ADR-100)."""
    consulta = request.url.query
    return RedirectResponse(APP + caminho + (f"?{consulta}" if consulta else ""), status_code=303)


# Declaradas antes de `/app/{caminho:path}`, que exige sessão.
@roteador.get(ENTRAR_SPA, include_in_schema=False)
@roteador.get(ENTRAR_SPA + "/", include_in_schema=False)
def app_entrar(
    request: Request,
    ctx: Annotated[ContextoAcesso | None, Depends(contexto_opcional)],
    destino: str | None = None,
) -> Response:
    if ctx is not None:
        return RedirectResponse(destino_seguro(destino, "/app"), status_code=303)
    return _responder(request)  # sem build: 503 (sem laço com `/entrar`, que só redireciona para cá)


@roteador.get("/app", include_in_schema=False)
def app_react(request: Request, _ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))]) -> HTMLResponse:
    return _responder(request)


@roteador.get("/app/{caminho:path}", include_in_schema=False)
def app_react_caminho(
    request: Request, caminho: str, _ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))]
) -> HTMLResponse:
    return _responder(request)
