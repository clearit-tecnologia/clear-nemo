"""Páginas de erro em pt-BR (403, 404 e 500) e redirecionamento de quem está sem sessão.

Sem sessão, os endereços do servidor redirecionam para a entrada da SPA (`/app/entrar?destino=...`). Em `/api/*` as
respostas são JSON (`painel.web.api.erros`): sem sessão é 401 com a URL de entrada, e não 303.

Fora de `/api`, 403, 404 e 500 respondem uma página HTML mínima, gerada aqui (sem template: as telas Jinja2 saíram do
servidor em 20/12/2026, ADR-100), com o status correto, o texto escapado e um link para o Nemo (`/app`). Ela não
consulta o banco nem mostra dado da sessão; os outros status respondem texto simples.
"""

from __future__ import annotations

import html
import logging
import uuid
from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException

from painel.acesso.autorizacao import SemSessao, nome_cookie_sessao
from painel.web.api import erros as erros_api
from painel.web.cabecalhos import cabecalhos_seguranca
from painel.web.rotas import acesso

log = logging.getLogger(__name__)

TEXTOS_SIMPLES = {
    400: "Requisição inválida.",
    405: "Método não permitido para este endereço.",
    413: "Conteúdo grande demais.",
    429: "Muitas requisições; aguarde um pouco.",
}


TITULOS_PAGINA = {
    403: ("Acesso negado", "O seu perfil não tem permissão para ver esta página."),
    404: ("Página não encontrada", "O endereço não existe ou o conteúdo não está mais disponível."),
    500: ("Erro interno", "Não foi possível concluir a requisição."),
}

_MODELO_PAGINA = """<!doctype html>
<html lang="pt-BR">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{titulo} · Nemo</title></head>
<body>
<main>
<h1>{titulo}</h1>
<p>{mensagem}</p>{extra}
<p><a href="/app">Voltar ao Nemo</a></p>
</main>
</body>
</html>
"""


def pagina_erro(status: int, mensagem: str | None = None, *, id_requisicao: str | None = None) -> HTMLResponse:
    """Página HTML mínima e estática (sem template, sem banco); todo texto variável é escapado."""
    titulo, padrao = TITULOS_PAGINA[status]
    extra = f"\n<p>Código para o suporte: <code>{html.escape(id_requisicao)}</code></p>" if id_requisicao else ""
    corpo = _MODELO_PAGINA.format(titulo=html.escape(titulo), mensagem=html.escape(mensagem or padrao), extra=extra)
    return HTMLResponse(corpo, status_code=status)


def _sem_sessao(request: Request, exc: SemSessao) -> Response:
    if erros_api.eh_api(request):
        resposta = erros_api.sem_sessao(request, vencida=getattr(request.state, "sessao_vencida", False))
        if getattr(request.state, "sessao_vencida", False):
            cfg = request.app.state.cfg
            resposta.delete_cookie(
                nome_cookie_sessao(cfg.https), path="/", secure=cfg.https, httponly=True, samesite="lax"
            )
        return resposta
    msg = "sessao_expirada" if getattr(request.state, "sessao_vencida", False) else None
    resposta = RedirectResponse(acesso.url_entrar(exc.destino, msg), status_code=303)
    if getattr(request.state, "sessao_vencida", False):
        cfg = request.app.state.cfg
        resposta.delete_cookie(nome_cookie_sessao(cfg.https), path="/", secure=cfg.https, httponly=True, samesite="lax")
    return resposta


def _http(request: Request, exc: StarletteHTTPException) -> Response:
    if erros_api.eh_api(request):
        return erros_api.http(exc.status_code, exc.detail, getattr(exc, "headers", None))
    if exc.status_code in (403, 404):
        padrao = HTTPStatus(exc.status_code).phrase
        mensagem = exc.detail if isinstance(exc.detail, str) and exc.detail != padrao else None
        return pagina_erro(exc.status_code, mensagem)
    texto = TEXTOS_SIMPLES.get(exc.status_code, "Não foi possível atender a requisição.")
    return PlainTextResponse(texto, status_code=exc.status_code, headers=getattr(exc, "headers", None))


def _validacao(request: Request, exc: RequestValidationError) -> Response:
    campos = sorted({".".join(str(p) for p in e.get("loc", ())[1:]) for e in exc.errors()})
    log.info("requisição inválida", extra={"rota": request.url.path, "campos": campos})
    if erros_api.eh_api(request):
        return erros_api.validacao(erros_api.campos_da_validacao(exc.errors()))
    return PlainTextResponse(TEXTOS_SIMPLES[400], status_code=400)


def _validacao_api(request: Request, exc: erros_api.ErroValidacao) -> Response:
    log.info("requisição inválida", extra={"rota": request.url.path, "campos": sorted(exc.campos)})
    return erros_api.validacao(exc.campos)


def _interno(request: Request, exc: Exception) -> Response:
    """Fora do middleware de cabeçalhos (o Starlette trata o 500 por fora): os cabeçalhos vão aqui."""
    id_requisicao = uuid.uuid4().hex[:12]
    log.error("erro interno na web", exc_info=exc, extra={"id_requisicao": id_requisicao, "rota": request.url.path})
    cfg = request.app.state.cfg
    if getattr(request.state, "con", None) is not None:
        request.state.con = None
    if erros_api.eh_api(request):
        resposta = erros_api.resposta(
            500, mensagem=f"Erro interno. Código para o suporte: {id_requisicao}", id_requisicao=id_requisicao
        )
        resposta.headers.update(cabecalhos_seguranca(https=cfg.https, estatico=False))
        return resposta
    resposta = pagina_erro(500, id_requisicao=id_requisicao)
    resposta.headers.update(cabecalhos_seguranca(https=cfg.https, estatico=False))
    return resposta


def instalar(app: FastAPI) -> None:
    app.add_exception_handler(SemSessao, _sem_sessao)  # type: ignore[arg-type]
    app.add_exception_handler(StarletteHTTPException, _http)  # type: ignore[arg-type]
    app.add_exception_handler(RequestValidationError, _validacao)  # type: ignore[arg-type]
    app.add_exception_handler(erros_api.ErroValidacao, _validacao_api)  # type: ignore[arg-type]
    app.add_exception_handler(Exception, _interno)
