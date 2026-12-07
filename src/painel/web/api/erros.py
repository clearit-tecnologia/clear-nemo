"""Erros da API JSON (`/api/*`) em pt-BR, no lugar das páginas HTML e do redirecionamento para a entrada.

Formato: `{"erro": <código>, "mensagem": <texto>}`; sem sessão vem `entrar` (URL da entrada da SPA, `/app/entrar`,
com o destino) e validação vem `campos` (campo → mensagem). Os tratadores de `painel.web.erros` decidem pelo caminho
(`eh_api`) e chamam as funções daqui.
"""

from __future__ import annotations

from http import HTTPStatus
from typing import Any
from urllib.parse import urlencode, urlsplit

from fastapi import Request
from fastapi.responses import JSONResponse

from painel.acesso import csrf
from painel.acesso.autorizacao import MENSAGEM_CSRF

PREFIXO_API = "/api/"
PREFIXO_SPA = "/app"
ENTRAR_SPA = PREFIXO_SPA + "/entrar"  # mesmo de `painel.web.rotas.acesso.ENTRAR_SPA`
LIMITE_DESTINO = 300

MENSAGENS: dict[int, tuple[str, str]] = {
    400: ("requisicao_invalida", "Requisição inválida."),
    401: ("sem_sessao", "Entre no painel para continuar."),
    403: ("perfil", "O seu perfil não tem permissão para esta ação."),
    404: ("nao_encontrado", "Endereço ou registro inexistente."),
    405: ("metodo_nao_permitido", "Método não permitido para este endereço."),
    409: ("conflito", "O registro mudou desde que você o abriu; recarregue e tente de novo."),
    411: ("tamanho_ausente", "Informe o tamanho do envio (Content-Length)."),
    413: ("corpo_grande", "Envio grande demais."),
    422: ("validacao", "Há campos inválidos."),
    429: ("muitas_requisicoes", "Muitas requisições; aguarde um pouco."),
    500: ("interno", "Erro interno."),
    503: ("indisponivel", "Serviço indisponível no momento; tente de novo mais tarde."),
}

# Mensagens dos erros de validação do pydantic, por tipo (as originais vêm em inglês).
_VALIDACAO: dict[str, str] = {
    "missing": "Campo obrigatório.",
    "string_type": "Informe um texto.",
    "int_type": "Informe um número inteiro.",
    "int_parsing": "Informe um número inteiro.",
    "int_from_float": "Informe um número inteiro.",
    "uuid_parsing": "Identificador inválido.",
    "uuid_type": "Identificador inválido.",
    "json_invalid": "O corpo não é um JSON válido.",
    "model_attributes_type": "O corpo precisa ser um objeto JSON.",
    "dict_type": "O corpo precisa ser um objeto JSON.",
    "extra_forbidden": "Campo não esperado.",
}


class ErroValidacao(Exception):
    """Validação de negócio na API (422): `campos` = nome do campo → mensagem (`geral` para o formulário todo)."""

    def __init__(self, campos: dict[str, str]) -> None:
        super().__init__("validação")
        self.campos = dict(campos)


def eh_api(request: Request) -> bool:
    return caminho_eh_api(request.url.path)


def caminho_eh_api(caminho: str) -> bool:
    return caminho == PREFIXO_API.rstrip("/") or caminho.startswith(PREFIXO_API)


def resposta(status: int, erro: str | None = None, mensagem: str | None = None, **extra: Any) -> JSONResponse:
    codigo, padrao = MENSAGENS.get(status, ("erro", "Não foi possível atender a requisição."))
    corpo = {"erro": erro or codigo, "mensagem": mensagem or padrao, **extra}
    return JSONResponse(corpo, status_code=status)


def destino_spa(request: Request) -> str:
    """Tela da SPA para voltar depois de entrar: o caminho do `Referer` do próprio painel, se for da SPA; senão a
    raiz da SPA. Nunca usa host, esquema ou caminho de fora do `/app` (anti open-redirect)."""
    referer = request.headers.get("referer")
    if not referer or len(referer) > 2 * LIMITE_DESTINO:
        return PREFIXO_SPA
    if not csrf.conferir_origem(None, referer, request.app.state.cfg.origens_permitidas):
        return PREFIXO_SPA
    partes = urlsplit(referer)
    caminho = partes.path + (f"?{partes.query}" if partes.query else "")
    if not (partes.path == PREFIXO_SPA or partes.path.startswith(PREFIXO_SPA + "/")):
        return PREFIXO_SPA
    if len(caminho) > LIMITE_DESTINO or "//" in caminho or "\\" in caminho or any(ord(c) < 32 for c in caminho):
        return PREFIXO_SPA
    return caminho


def sem_sessao(request: Request, *, vencida: bool) -> JSONResponse:
    parametros = {"destino": destino_spa(request)}
    if vencida:
        parametros["msg"] = "sessao_expirada"
    return resposta(
        401,
        "sem_sessao",
        "Sua sessão expirou. Entre novamente para continuar." if vencida else MENSAGENS[401][1],
        entrar=f"{ENTRAR_SPA}?{urlencode(parametros, safe='/')}",
    )


def http(status: int, detalhe: Any, headers: dict[str, str] | None = None) -> JSONResponse:
    try:
        padrao = HTTPStatus(status).phrase
    except ValueError:
        padrao = None
    mensagem = detalhe if isinstance(detalhe, str) and detalhe != padrao else None
    erro = None
    if status == 403:
        erro = "csrf" if detalhe == MENSAGEM_CSRF else "perfil"
    r = resposta(status, erro, mensagem)
    if headers:
        r.headers.update(headers)
    return r


def _mensagem_validacao(e: dict[str, Any]) -> str:
    tipo = e.get("type", "")
    ctx = e.get("ctx") or {}
    if tipo == "string_too_short":
        return f"Precisa de pelo menos {ctx.get('min_length')} caracteres."
    if tipo == "string_too_long":
        return f"O limite é {ctx.get('max_length')} caracteres."
    if tipo in ("greater_than_equal", "greater_than"):
        return f"Informe um valor a partir de {ctx.get('ge', ctx.get('gt'))}."
    if tipo in ("less_than_equal", "less_than"):
        return f"Informe um valor até {ctx.get('le', ctx.get('lt'))}."
    if tipo in ("literal_error", "enum"):
        return f"Valor inválido; use um destes: {ctx.get('expected', '')}.".replace("'", "")
    return _VALIDACAO.get(tipo, "Valor inválido.")


def campos_da_validacao(erros: list[dict[str, Any]]) -> dict[str, str]:
    """`loc` do pydantic (`("body", "justificativa")`, `("query", "pagina")`) → `{"justificativa": "..."}`. O corpo
    inteiro inválido vira `geral`."""
    campos: dict[str, str] = {}
    for e in erros:
        loc = [str(p) for p in e.get("loc", ())[1:]]
        campos.setdefault(".".join(loc) or "geral", _mensagem_validacao(e))
    return campos


def validacao(campos: dict[str, str]) -> JSONResponse:
    return JSONResponse({"erro": "validacao", "mensagem": MENSAGENS[422][1], "campos": campos}, status_code=422)
