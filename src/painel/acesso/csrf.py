"""Proteção contra CSRF (plano 010 §1): token ligado à sessão + conferência de `Origin`/`Referer`.

Os tokens são derivados (SHA-256 com rótulo) do token do cookie, que é HttpOnly: o servidor recalcula a cada
requisição e não precisa guardar nada. Antes do login, o cookie de pré-sessão faz o mesmo papel.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
from collections.abc import Iterable
from urllib.parse import urlsplit

CAMPO_FORMULARIO = "csrf_token"
CABECALHO = "x-csrf-token"


def _derivar(rotulo: bytes, token: str) -> str:
    resumo = hashlib.sha256(rotulo + b"\x00" + token.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(resumo).rstrip(b"=").decode()


def token_de_sessao(token_sessao: str) -> str:
    return _derivar(b"painel-csrf-sessao", token_sessao)


def token_de_pre_sessao(token_pre_sessao: str) -> str:
    return _derivar(b"painel-csrf-login", token_pre_sessao)


def conferir_token(enviado: str | None, esperado: str | None) -> bool:
    if not enviado or not esperado:
        return False
    return hmac.compare_digest(enviado.encode("utf-8"), esperado.encode("utf-8"))


def _origem_de(url: str) -> str | None:
    try:
        partes = urlsplit(url)
    except ValueError:
        return None
    if partes.scheme not in ("http", "https") or not partes.netloc:
        return None
    return f"{partes.scheme}://{partes.netloc}".lower()


def conferir_origem(origin: str | None, referer: str | None, permitidas: Iterable[str]) -> bool:
    """`Origin` presente decide; sem ele, vale a origem do `Referer`. Sem nenhum dos dois: recusa (falha
    fechada; os navegadores atuais mandam `Origin` em todo POST)."""
    permitidas = frozenset(permitidas)
    if origin and origin != "null":
        return origin.lower() in permitidas
    if referer:
        return _origem_de(referer) in permitidas
    return False
