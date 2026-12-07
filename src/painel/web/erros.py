"""Páginas de erro em pt-BR (403, 404 e 500) e redirecionamento de quem está sem sessão.

Em `/api/*` as respostas são JSON (`painel.web.api.erros`): sem sessão é 401 com a URL de entrada, e não 303.

Os tratadores rodam depois que a conexão da requisição já foi fechada; para mostrar o menu e a última
atualização a quem tem sessão, abrem uma conexão própria, curta.
"""

from __future__ import annotations

import logging
import uuid
from http import HTTPStatus
from urllib.parse import urlencode

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import PlainTextResponse, RedirectResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException

from painel.acesso import sessao
from painel.acesso.autorizacao import SemSessao, ip_de, nome_cookie_sessao
from painel.nucleo import banco
from painel.web.api import erros as erros_api
from painel.web.cabecalhos import cabecalhos_seguranca
from painel.web.render import _renderizar

log = logging.getLogger(__name__)

TEXTOS_SIMPLES = {
    400: "Requisição inválida.",
    405: "Método não permitido para este endereço.",
    413: "Conteúdo grande demais.",
    429: "Muitas requisições; aguarde um pouco.",
}


def _pagina(request: Request, status: int, mensagem: str | None, **extra) -> Response:
    """Renderiza `erros/<status>.html` com uma conexão própria (menu e última atualização de quem tem sessão)."""
    cfg = request.app.state.cfg
    token = request.cookies.get(nome_cookie_sessao(cfg.https))
    if not token and not getattr(request.state, "ctx", None):
        request.state.ctx = None
        return _renderizar(
            request, f"erros/{status}.html", {"mensagem": mensagem, **extra}, status=status, consultar_banco=False
        )
    with banco.conectar(cfg.banco_url.get_secret_value(), autocommit=True) as con:
        request.state.con = con
        try:
            if not getattr(request.state, "ctx", None):
                request.state.ctx = sessao.carregar(
                    con,
                    token,
                    ip=ip_de(request),
                    relogio=request.app.state.relogio,
                    inatividade=request.app.state.inatividade,
                )
            return _renderizar(request, f"erros/{status}.html", {"mensagem": mensagem, **extra}, status=status)
        finally:
            request.state.con = None


def _sem_sessao(request: Request, exc: SemSessao) -> Response:
    if erros_api.eh_api(request):
        resposta = erros_api.sem_sessao(request, vencida=getattr(request.state, "sessao_vencida", False))
        if getattr(request.state, "sessao_vencida", False):
            cfg = request.app.state.cfg
            resposta.delete_cookie(
                nome_cookie_sessao(cfg.https), path="/", secure=cfg.https, httponly=True, samesite="lax"
            )
        return resposta
    parametros: dict[str, str] = {}
    if exc.destino:
        parametros["destino"] = exc.destino
    if getattr(request.state, "sessao_vencida", False):
        parametros["msg"] = "sessao_expirada"
    url = "/entrar" + (f"?{urlencode(parametros)}" if parametros else "")
    resposta = RedirectResponse(url, status_code=303)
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
        return _pagina(request, exc.status_code, mensagem)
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
    try:
        resposta = _renderizar(
            request, "erros/500.html", {"id_requisicao": id_requisicao}, status=500, consultar_banco=False
        )
    except Exception:
        log.exception("falha ao renderizar a página de erro 500", extra={"id_requisicao": id_requisicao})
        resposta = PlainTextResponse(f"Erro interno. Código para o suporte: {id_requisicao}", status_code=500)
    resposta.headers.update(cabecalhos_seguranca(https=cfg.https, estatico=False))
    return resposta


def instalar(app: FastAPI) -> None:
    app.add_exception_handler(SemSessao, _sem_sessao)  # type: ignore[arg-type]
    app.add_exception_handler(StarletteHTTPException, _http)  # type: ignore[arg-type]
    app.add_exception_handler(RequestValidationError, _validacao)  # type: ignore[arg-type]
    app.add_exception_handler(erros_api.ErroValidacao, _validacao_api)  # type: ignore[arg-type]
    app.add_exception_handler(Exception, _interno)
