"""API JSON do painel (`/api/*`) para a SPA em `/app` (a única interface desde 20/12/2026, ADR-100).

- Contrato: `esquemas` (pydantic), exportado por `painel web exportar-contrato` para `web/contrato/openapi.json`. O
  app em produção não expõe `/docs` nem `/openapi.json`.
- Autorização: a sessão e o `exige(Permissao.X)` de todo o servidor (CSRF pelo cabeçalho `X-CSRF-Token`).
  Exceção: a entrada (`GET /api/sessao/entrada` e `POST /api/sessao`), pública, com CSRF de pré-sessão.
- Erros em JSON pt-BR (`erros`): 401 sem sessão (com a URL de entrada), 403 `perfil`/`csrf`, 404, 409, 413, 422,
  500 e 503.
- Cada área reaproveita os serviços e consultas do domínio; nada de regra duplicada aqui.
- F2: revisão (006), plano de ação (006), alertas (009) e chatbot (007). Os `href` devolvidos apontam para os endereços
  do servidor (`/revisao/...`, `/acoes/...`, `/alertas/...`), que redirecionam ao React; a SPA os mapeia para
  `/app/...` (`web/src/util/rotas.ts`).
"""

from __future__ import annotations

from fastapi import APIRouter

PREFIXO = "/api"


def criar_roteador() -> APIRouter:
    from painel.web.api import acoes, alertas, chat, dashboard, esquemas, feed, resumo, revisao, sessao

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
    for modulo in (sessao, dashboard, feed, resumo, revisao, acoes, alertas, chat):
        roteador.include_router(modulo.roteador)
    roteador.include_router(__import__("painel.web.api.referencias", fromlist=["roteador"]).roteador)  # 003
    roteador.include_router(__import__("painel.web.api.perfil", fromlist=["roteador"]).roteador)  # 003, perfil
    roteador.include_router(__import__("painel.web.api.mapa", fromlist=["roteador"]).roteador)  # 003, mapa
    return roteador
