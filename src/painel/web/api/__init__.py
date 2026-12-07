"""API JSON do painel (`/api/*`) para a SPA em `/app`, convivendo com as telas Jinja.

- Contrato: `esquemas` (pydantic), exportado por `painel web exportar-contrato` para `web/contrato/openapi.json`. O
  app em produção não expõe `/docs` nem `/openapi.json`.
- Autorização: a mesma sessão e o mesmo `exige(Permissao.X)` das telas (CSRF pelo cabeçalho `X-CSRF-Token`).
- Erros em JSON pt-BR (`erros`): 401 sem sessão (com a URL de entrada), 403 `perfil`/`csrf`, 404, 409, 413, 422,
  500 e 503.
- Cada área reaproveita os serviços e consultas que as telas já usam; nada de regra duplicada aqui.
"""

from __future__ import annotations

from fastapi import APIRouter

PREFIXO = "/api"


def criar_roteador() -> APIRouter:
    from painel.web.api import dashboard, esquemas, feed, resumo, sessao

    erro = {"model": esquemas.Erro}
    roteador = APIRouter(
        prefix=PREFIXO,
        responses={
            401: erro | {"description": "Sem sessão: `entrar` traz a URL de entrada com o destino na SPA"},
            403: erro | {"description": "Perfil sem permissão (`perfil`) ou CSRF/origem inválidos (`csrf`)"},
            422: erro | {"description": "Campos inválidos (`campos`)"},
            500: erro | {"description": "Erro interno (com código para o suporte)"},
        },
    )
    for modulo in (sessao, dashboard, feed, resumo):
        roteador.include_router(modulo.roteador)
    return roteador
