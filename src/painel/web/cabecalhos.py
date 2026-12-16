"""Cabeçalhos de segurança em toda resposta (middleware ASGI puro, sem ler o corpo)."""

from __future__ import annotations

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; form-action 'self'; "
    "frame-ancestors 'none'; base-uri 'none'"
)
HSTS = "max-age=31536000"
# Assets do build do Vite (`web/`): o nome traz o hash do conteúdo, então podem ficar em cache por um ano.
PREFIXO_ASSETS_APP = "/estatico/app/assets/"
CACHE_IMUTAVEL = "public, max-age=31536000, immutable"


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
        asset_imutavel = scope["path"].startswith(PREFIXO_ASSETS_APP)

        async def enviar(mensagem: Message) -> None:
            if mensagem["type"] == "http.response.start":
                cabecalhos = MutableHeaders(scope=mensagem)
                for nome, valor in extras.items():
                    if nome == "Content-Security-Policy" and nome in cabecalhos:
                        # A rota já pôs uma política (ex.: `sandbox` do original arquivado, 008-T07): as duas valem,
                        # o navegador aplica a interseção. Nunca afrouxa a padrão.
                        cabecalhos.append(nome, valor)
                    else:
                        cabecalhos[nome] = valor
                if asset_imutavel and mensagem["status"] in (200, 304):  # um 404 não fica um ano no cache
                    cabecalhos["Cache-Control"] = CACHE_IMUTAVEL
            await send(mensagem)

        await self.app(scope, receive, enviar)
