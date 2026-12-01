"""Saídas estruturadas da IA no filtro de relevância (plano 004 §7.2, ADR-17).

- `SaidaRelevancia` (schema `relevancia` v1): camada 2.
- `SaidaSugestao` (schema `relevancia_sugestao` v1): Sugestão da IA (D004-13), só recomendação.

Os JSON Schemas em `recursos_ia/schemas/<nome>/v1.json` são gerados destes modelos; um teste de contrato garante
que são iguais. Nenhum campo de valor monetário nem de data: prazo e elevação são decididos por código (P2).
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

TrechoIA = Annotated[str, Field(max_length=300)]
TipoAlteracao = Literal["aliquota", "base", "credito", "leiaute", "prazo"]


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class TemaRelevanciaIA(_Base):
    codigo: str = Field(max_length=60)  # enum do perfil vigente, aplicado na especialização do schema
    trecho: TrechoIA


class AlteracaoIA(_Base):
    tipo: TipoAlteracao  # `leiaute` sai do enum quando o diff da 002 já resolveu (CA004-14)
    trecho: TrechoIA


class SaidaRelevancia(_Base):
    relevancia: Literal["alta", "media", "baixa", "nao_se_aplica"]
    justificativa: str = Field(min_length=10, max_length=600)
    trechos: list[TrechoIA] = Field(min_length=1, max_length=4)
    temas: list[TemaRelevanciaIA]
    alteracoes: list[AlteracaoIA]


class SaidaSugestao(_Base):
    atencao: Literal["prioritaria", "normal"]
    justificativa: str = Field(min_length=10, max_length=600)
    trechos: list[TrechoIA] = Field(min_length=1, max_length=3)
