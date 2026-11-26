"""Fonte `api_ficticia` (CA003-14): lê clientes e fornecedores de um servidor HTTP em JSON.

Existe para provar que a troca de origem é só configuração. Não sobe em produção (`criar_fonte`).
Rotas: `GET /clientes_publicos`, `GET /fornecedores` (listas de objetos com os campos do contrato) e
`GET /situacao` (`atualizado_em` ISO 8601 ou nulo, `versao`). Resposta fora do formato → `FonteIndisponivel`.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any, ClassVar

import httpx

from painel.referencia.fontes import ClientePublico, FonteIndisponivel, Fornecedor, SituacaoFonte


class FonteApiFicticia:
    nome: ClassVar[str] = "api_ficticia"

    def __init__(self, url_base: str, *, timeout_s: float = 10.0) -> None:
        self.url_base = url_base.rstrip("/")
        self.timeout_s = timeout_s

    def _obter(self, caminho: str) -> Any:
        try:
            resposta = httpx.get(self.url_base + caminho, timeout=self.timeout_s, follow_redirects=False)
            resposta.raise_for_status()
            return resposta.json()
        except (httpx.HTTPError, ValueError) as erro:
            raise FonteIndisponivel(f"fonte api_ficticia falhou em {caminho}: {type(erro).__name__}") from erro

    def _lista(self, caminho: str) -> list[dict[str, Any]]:
        dados = self._obter(caminho)
        if not isinstance(dados, list) or not all(isinstance(d, dict) for d in dados):
            raise FonteIndisponivel(f"fonte api_ficticia: {caminho} não devolveu uma lista de objetos")
        return dados

    def clientes_publicos(self, con: Any = None) -> Iterator[ClientePublico]:
        for d in self._lista("/clientes_publicos"):
            try:
                yield ClientePublico(str(d["cnpj"]), str(d["razao_social"]), d.get("esfera") or None,
                                     str(d["uf"]), str(d["municipio"]))  # fmt: skip
            except KeyError as erro:
                raise FonteIndisponivel(f"fonte api_ficticia: cliente sem o campo {erro}") from erro

    def fornecedores(self, con: Any = None) -> Iterator[Fornecedor]:
        for d in self._lista("/fornecedores"):
            try:
                bruto = d.get("percentual_compras")
                pct = None if bruto in (None, "") else Decimal(str(bruto))
                yield Fornecedor(str(d["cnpj"]), str(d["razao_social"]), d.get("regime") or None, pct)
            except (KeyError, InvalidOperation) as erro:
                raise FonteIndisponivel(f"fonte api_ficticia: fornecedor fora do formato ({type(erro).__name__})") from erro

    def situacao(self, con: Any = None) -> SituacaoFonte:
        dados = self._obter("/situacao")
        if not isinstance(dados, dict):
            raise FonteIndisponivel("fonte api_ficticia: /situacao não devolveu um objeto")
        try:
            atualizado = datetime.fromisoformat(dados["atualizado_em"]) if dados.get("atualizado_em") else None
        except (TypeError, ValueError) as erro:
            raise FonteIndisponivel("fonte api_ficticia: atualizado_em fora do formato ISO 8601") from erro
        return SituacaoFonte(self.nome, atualizado, dados.get("versao"))
