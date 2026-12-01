"""Cabeçalhos de segurança em toda resposta (middleware ASGI puro, sem ler o corpo)."""

from __future__ import annotations

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; form-action 'self'; "
    "frame-ancestors 'none'; base-uri 'none'"
)
HSTS = "max-age=31536000"


def cabecalhos_seguranca(*, https: bool, estatico: bool) -> dict[str, str]:
    cabecalhos = {
        "Content-Security-Policy": CSP,
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "same-origin",
    }
    if not estatico:
        # Páginas com dado do painel nunca ficam no cache do navegador nem de proxy.
        cabecalhos["Cache-Control"] = "no-store"
    if https:
        cabecalhos["Strict-Transport-Security"] = HSTS
    return cabecalhos


class CabecalhosSeguranca:
    def __init__(self, app: ASGIApp, *, https: bool, prefixo_estatico: str = "/estatico/") -> None:
        self.app = app
        self.https = https
        self.prefixo_estatico = prefixo_estatico

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        extras = cabecalhos_seguranca(https=self.https, estatico=scope["path"].startswith(self.prefixo_estatico))

        async def enviar(mensagem: Message) -> None:
            if mensagem["type"] == "http.response.start":
                cabecalhos = MutableHeaders(scope=mensagem)
                for nome, valor in extras.items():
                    cabecalhos[nome] = valor
            await send(mensagem)

        await self.app(scope, receive, enviar)
