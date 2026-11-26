"""Adaptador `externo`: provedor com API compatível com OpenAI, por httpx direto (sem SDK).

Desligado por padrão (P4): só a fábrica o cria, e só com `PAINEL_LLM_EXTERNO_HABILITADO=true`,
`PAINEL_LLM_EXTERNO_RETENCAO_ZERO=true` e a chave presente. Não há troca automática de `local`
para `externo` (D005-01). A chave é `SecretStr`, entra no filtro de log e só sai no cabeçalho.
"""

from __future__ import annotations

from typing import ClassVar
from urllib.parse import urlsplit

import httpx
from pydantic import SecretStr

from painel.nucleo import logs
from painel.nucleo.config import ConfiguracaoInvalida
from painel.nucleo.ia.adaptadores.local import ClienteChat
from painel.nucleo.ia.tipos import Saude

_LOCAIS = {"localhost", "127.0.0.1", "::1"}


class AdaptadorExterno(ClienteChat):
    nome: ClassVar[str] = "externo"

    def __init__(self, url: str, *, chave: SecretStr, modelo: str, **kw) -> None:
        segredo = chave.get_secret_value()
        if not segredo:
            raise ConfiguracaoInvalida("adaptador externo sem chave (PAINEL_LLM_EXTERNO_CHAVE)")
        logs.registrar_segredo(segredo)
        partes = urlsplit(url)
        if partes.scheme != "https" and not (partes.scheme == "http" and partes.hostname in _LOCAIS):
            raise ConfiguracaoInvalida("PAINEL_LLM_EXTERNO_URL precisa ser https")
        super().__init__(
            url,
            modelo=modelo,
            modelo_sha256=None,
            cabecalhos={"Authorization": f"Bearer {segredo}"},
            usar_proxy_do_ambiente=True,
            **kw,
        )

    def saude(self) -> Saude:
        try:
            r = self._cliente.get(f"{self.url}/v1/models", timeout=self.conexao_s)
        except (httpx.ConnectError, httpx.ConnectTimeout):
            return Saude(False, "conexão recusada")
        except httpx.HTTPError as erro:
            return Saude(False, f"falha de comunicação ({type(erro).__name__})")
        if r.status_code in (401, 403):
            return Saude(False, f"credencial recusada (HTTP {r.status_code})")
        if r.status_code != 200:
            return Saude(False, f"/v1/models respondeu HTTP {r.status_code}")
        return Saude(True)
