"""Interface nova (SPA React em `web/`): `GET /app` e `GET /app/{caminho}` devolvem o `index.html` do build.

- O build do Vite sai em `estatico/app/` (`base` `/estatico/app/`); os assets com hash são servidos pela montagem
  `/estatico` e o roteador do React usa o `basename` `/app`, por isso todo caminho abaixo de `/app` cai aqui.
- Exige sessão (`Permissao.VER`): sem sessão, o tratador de `SemSessao` redireciona para `/entrar?destino=/app/...`.
- O diretório do build vem de `app.state.dir_app_react` (os testes injetam um diretório temporário).
- Sem build, responde 503 com uma página simples (o build é gerado à parte, com `npm run build` em `web/`).
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse

from painel.acesso.autorizacao import exige
from painel.acesso.contexto import ContextoAcesso
from painel.acesso.perfis import Permissao

roteador = APIRouter()

PAGINA_SEM_BUILD = """<!doctype html>
<html lang="pt-BR">
<head><meta charset="utf-8"><title>Interface nova indisponível · Painel Tributário</title></head>
<body>
<h1>Interface nova indisponível</h1>
<p>Interface nova ainda não gerada: rode <code>npm run build</code> em web/.</p>
<p><a href="/">Voltar ao painel</a></p>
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


@roteador.get("/app", include_in_schema=False)
def app_react(request: Request, _ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))]) -> HTMLResponse:
    return _responder(request)


@roteador.get("/app/{caminho:path}", include_in_schema=False)
def app_react_caminho(
    request: Request, caminho: str, _ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))]
) -> HTMLResponse:
    return _responder(request)
