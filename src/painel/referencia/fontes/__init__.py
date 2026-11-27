"""Porta `FonteReferencia` (plano 003 §6, ADR-28; CA003-14).

Resumo agregado, pendências e telas leem clientes públicos e fornecedores **só** por esta porta. A
implementação padrão (`tabelas`) lê as visões vigentes do banco; a `api_ficticia` lê um servidor HTTP
(só em dev e homologação, e com `https://` fora de dev). O ERP futuro entra como mais um adaptador.

As implementações são importadas só dentro de `criar_fonte`: quem depende da porta não carrega o
adaptador de banco nem o serviço de carga (verificado por teste de importação).
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any, ClassVar, Protocol, runtime_checkable

from painel.nucleo.config import AMBIENTES, ConfiguracaoInvalida

FONTES = ("tabelas", "api_ficticia")
_AMBIENTES_API_FICTICIA = ("dev", "homologacao")


class FonteIndisponivel(RuntimeError):
    """A fonte não respondeu ou respondeu fora do formato (Princípio 5: falha alta, nunca lista vazia)."""


@dataclass(frozen=True)
class ClientePublico:
    cnpj: str
    razao_social: str
    esfera: str | None
    uf: str
    municipio: str | None  # opcional desde 27/11/2026


@dataclass(frozen=True)
class Fornecedor:
    cnpj: str
    razao_social: str
    regime: str | None
    percentual_compras: Decimal | None


@dataclass(frozen=True)
class SituacaoFonte:
    origem: str
    atualizado_em: datetime | None
    versao: str | None


@runtime_checkable
class FonteReferencia(Protocol):
    nome: ClassVar[str]

    def clientes_publicos(self, con: Any) -> Iterator[ClientePublico]: ...

    def fornecedores(self, con: Any) -> Iterator[Fornecedor]: ...

    def situacao(self, con: Any) -> SituacaoFonte: ...


def criar_fonte(nome: str | None = None, *, ambiente: str) -> FonteReferencia:
    """Fonte configurada em `PAINEL_REFERENCIA_FONTE` (`tabelas`, padrão, ou `api_ficticia`).

    `ambiente` é obrigatório e vem de `config.carregar_ambiente()` (sem padrão: na dúvida, não se presume dev)."""
    if ambiente not in AMBIENTES:
        raise ConfiguracaoInvalida(f"PAINEL_AMBIENTE inválido; use um de: {', '.join(AMBIENTES)}")
    escolhida = (nome or os.environ.get("PAINEL_REFERENCIA_FONTE") or "tabelas").strip()
    if escolhida == "tabelas":
        from painel.referencia.fontes.tabelas import FonteTabelas

        return FonteTabelas()
    if escolhida == "api_ficticia":
        if ambiente not in _AMBIENTES_API_FICTICIA:
            raise ConfiguracaoInvalida(
                "PAINEL_REFERENCIA_FONTE=api_ficticia só é permitida em dev e homologação; use `tabelas`"
            )
        url = os.environ.get("PAINEL_REFERENCIA_API_URL", "").strip()
        if not url:
            raise ConfiguracaoInvalida("PAINEL_REFERENCIA_API_URL é obrigatória com PAINEL_REFERENCIA_FONTE=api_ficticia")
        if ambiente != "dev" and not url.startswith("https://"):
            raise ConfiguracaoInvalida("PAINEL_REFERENCIA_API_URL precisa começar com https:// fora de dev")
        from painel.referencia.fontes.api_ficticia import FonteApiFicticia

        return FonteApiFicticia(url)
    raise ConfiguracaoInvalida(f"PAINEL_REFERENCIA_FONTE inválida: {escolhida!r}. Use uma de: {', '.join(FONTES)}")
