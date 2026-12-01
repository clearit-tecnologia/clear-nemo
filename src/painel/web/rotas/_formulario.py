"""Apoio aos formulários das telas (POST): leitura do corpo já parseado, justificativa e redirecionamento.

O corpo do formulário é lido uma vez só: o `exige` já o leu para conferir o CSRF e o Starlette guarda o
resultado; `formulario` devolve o mesmo objeto para a rota `def` (que não pode usar `await`).
"""

from __future__ import annotations

from typing import Any
from urllib.parse import urlencode

from fastapi import Request
from fastapi.responses import RedirectResponse
from starlette.datastructures import FormData

from painel.referencia.acesso import LIMITE_JUSTIFICATIVA

LIMITE_CAMPO = 10_000  # textarea de palavras-chave/termos ou trecho: acima disso é erro de uso, não conteúdo
CAMPOS_FORA_DO_ECO = frozenset({"csrf_token"})


async def formulario(request: Request) -> FormData:
    return await request.form()


def texto(form: FormData, nome: str, erros: dict[str, str], *, maximo: int = LIMITE_CAMPO) -> str | None:
    """Campo de texto (sem espaços nas pontas) ou None se ausente/vazio. Valor que não é texto (arquivo) ou
    acima de `maximo` caracteres é anotado em `erros[nome]` (e volta None)."""
    valor = form.get(nome)
    if valor is None:
        return None
    if not isinstance(valor, str):
        erros[nome] = "Valor inválido para este campo."
        return None
    valor = valor.strip()
    if len(valor) > maximo:
        erros[nome] = f"O campo tem {len(valor)} caracteres; o limite é {maximo}."
        return None
    return valor or None


def marcado(form: FormData, nome: str) -> bool:
    return form.get(nome) in ("true", "on", "1", "sim")


def linhas(valor: str | None) -> list[str]:
    """Um item por linha; linhas vazias são ignoradas."""
    return [x.strip() for x in (valor or "").splitlines() if x.strip()]


def justificativa(form: FormData, erros: dict[str, str], *, obrigatoria: bool = True) -> str:
    """Lê a `justificativa` e anota em `erros` se faltar (quando obrigatória) ou passar do limite."""
    bruto = form.get("justificativa")
    valor = bruto.strip() if isinstance(bruto, str) else ""
    if obrigatoria and not valor:
        erros["justificativa"] = "Informe a justificativa (obrigatória)."
    elif len(valor) > LIMITE_JUSTIFICATIVA:
        erros["justificativa"] = f"A justificativa tem {len(valor)} caracteres; o limite é {LIMITE_JUSTIFICATIVA}."
    return valor


def valores_form(form: FormData) -> dict[str, Any]:
    """Valores enviados, para reexibir no formulário com erro (sem o token CSRF e sem arquivos)."""
    return {k: v for k, v in form.items() if k not in CAMPOS_FORA_DO_ECO and isinstance(v, str)}


def redirecionar(caminho: str, msg: str | None = None) -> RedirectResponse:
    """303 depois de POST bem-sucedido; `msg` é um código de `render.MENSAGENS`."""
    return RedirectResponse(caminho + (f"?{urlencode({'msg': msg})}" if msg else ""), status_code=303)


def adicionar_erro(erros: dict[str, str], chave: str, mensagem: str) -> None:
    erros[chave] = f"{erros[chave]} {mensagem}" if chave in erros else mensagem
