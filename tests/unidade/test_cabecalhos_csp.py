"""Middleware de segurança (010) com a CSP da rota (008-T07): a política da rota soma-se à padrão, nunca a troca."""

from __future__ import annotations

import asyncio

from painel.web.cabecalhos import CSP, CabecalhosSeguranca


def _rodar(cabecalhos_da_rota: list[tuple[bytes, bytes]]) -> list[tuple[bytes, bytes]]:
    enviados = []

    async def app(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": list(cabecalhos_da_rota)})
        await send({"type": "http.response.body", "body": b""})

    async def receive():
        return {"type": "http.request"}

    async def send(mensagem):
        enviados.append(mensagem)

    scope = {"type": "http", "path": "/itens/x/versoes/1/original", "headers": []}
    asyncio.run(CabecalhosSeguranca(app, https=False)(scope, receive, send))
    return enviados[0]["headers"]


def _csp(headers) -> list[str]:
    return [v.decode() for k, v in headers if k.lower() == b"content-security-policy"]


def test_sem_csp_da_rota_vale_so_a_padrao():
    assert _csp(_rodar([])) == [CSP]


def test_csp_da_rota_soma_se_a_padrao():
    politicas = _csp(_rodar([(b"content-security-policy", b"sandbox; default-src 'none'")]))
    assert politicas == ["sandbox; default-src 'none'", CSP]


def test_nosniff_e_no_store_sempre():
    headers = dict((k.lower(), v) for k, v in _rodar([]))
    assert headers[b"x-content-type-options"] == b"nosniff" and headers[b"cache-control"] == b"no-store"
