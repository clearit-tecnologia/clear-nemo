"""Fonte `api_ficticia` (CA003-14): lê clientes e fornecedores de um servidor HTTP em JSON.

Existe para provar que a troca de origem é só configuração. Só sobe em dev e homologação (`criar_fonte`).
Rotas: `GET /clientes_publicos`, `GET /fornecedores` (listas de objetos com os campos do contrato) e
`GET /situacao` (`atualizado_em` ISO 8601 ou nulo, `versao`). Resposta fora do formato → `FonteIndisponivel`.

Limites (auditoria de 26/11/2026): resposta de até `LIMITE_RESPOSTA_BYTES`, lida em stream; esfera ou regime
fora do domínio recusam a resposta inteira (nunca são descartados em silêncio); falha do httpx vira
`FonteIndisponivel` sem a exceção original encadeada e sem a URL (pode ter credencial ou host interno).
Mensagens nunca repetem valores dos registros.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any, ClassVar

import httpx

from painel.referencia.csv_contrato import ESFERAS, REGIMES
from painel.referencia.fontes import ClientePublico, FonteIndisponivel, Fornecedor, SituacaoFonte

LIMITE_RESPOSTA_BYTES = 5 * 1024 * 1024


class FonteApiFicticia:
    nome: ClassVar[str] = "api_ficticia"

    def __init__(self, url_base: str, *, timeout_s: float = 10.0, limite_bytes: int = LIMITE_RESPOSTA_BYTES) -> None:
        self.url_base = url_base.rstrip("/")
        self.timeout_s = timeout_s
        self.limite_bytes = limite_bytes

    def _ler_limitado(self, resposta: httpx.Response, caminho: str) -> bytes:
        excedeu = FonteIndisponivel(
            f"fonte api_ficticia: a resposta de {caminho} passa do limite de {self.limite_bytes} bytes"
        )
        declarado = resposta.headers.get("Content-Length", "")
        if declarado.isdigit() and int(declarado) > self.limite_bytes:
            raise excedeu
        corpo = bytearray()
        for bloco in resposta.iter_bytes():  # já descomprimido: o limite vale para o que é carregado na memória
            corpo += bloco
            if len(corpo) > self.limite_bytes:
                raise excedeu
        return bytes(corpo)

    def _obter(self, caminho: str) -> Any:
        try:
            with httpx.stream(
                "GET", self.url_base + caminho, timeout=self.timeout_s, follow_redirects=False
            ) as resposta:
                resposta.raise_for_status()
                corpo = self._ler_limitado(resposta, caminho)
        except httpx.HTTPError as erro:
            # sem `from erro`: a exceção do httpx traz a URL completa (e o traceback a repetiria no log)
            raise FonteIndisponivel(f"fonte api_ficticia falhou em {caminho}: {type(erro).__name__}") from None
        try:
            return json.loads(corpo)
        except ValueError:
            raise FonteIndisponivel(f"fonte api_ficticia: {caminho} não devolveu JSON válido") from None

    def _lista(self, caminho: str) -> list[dict[str, Any]]:
        dados = self._obter(caminho)
        if not isinstance(dados, list) or not all(isinstance(d, dict) for d in dados):
            raise FonteIndisponivel(f"fonte api_ficticia: {caminho} não devolveu uma lista de objetos")
        return dados

    def clientes_publicos(self, con: Any = None) -> Iterator[ClientePublico]:
        for d in self._lista("/clientes_publicos"):
            try:
                esfera = d.get("esfera") or None
                if esfera is not None and esfera not in ESFERAS:
                    raise FonteIndisponivel(
                        "fonte api_ficticia: cliente com esfera fora do domínio; permitidas: " + ", ".join(ESFERAS)
                    )
                yield ClientePublico(str(d["cnpj"]), str(d["razao_social"]), esfera, str(d["uf"]),
                                     (str(d["municipio"]) if d.get("municipio") else None))  # fmt: skip
            except KeyError as erro:
                raise FonteIndisponivel(f"fonte api_ficticia: cliente sem o campo {erro}") from erro

    def fornecedores(self, con: Any = None) -> Iterator[Fornecedor]:
        for d in self._lista("/fornecedores"):
            try:
                regime = d.get("regime") or None
                if regime is not None and regime not in REGIMES:
                    raise FonteIndisponivel(
                        "fonte api_ficticia: fornecedor com regime fora do domínio; permitidos: " + ", ".join(REGIMES)
                    )
                bruto = d.get("percentual_compras")
                pct = None if bruto in (None, "") else Decimal(str(bruto))
                yield Fornecedor(str(d["cnpj"]), str(d["razao_social"]), regime, pct)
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
