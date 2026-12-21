"""Saídas estruturadas da IA no filtro de relevância (plano 004 §7.2, ADR-17).

- `SaidaRelevancia` (schema `relevancia` v1): camada 2 até 20/12/2026 (mantido para as chamadas já registradas).
- `SaidaRelevanciaV2` (schema `relevancia` v2, 20/12/2026): camada 2 com `manchete` e `impacto`
  (PRESUMIDO(fis-d004-manchete-ia)); a ordem dos campos faz o modelo citar os trechos e escrever o fato antes de
  decidir o nível (a gramática impõe a ordem).
- `SaidaManchete` (schema `relevancia_manchete` v1): manchete e impacto dos itens decididos pela camada 1, sem
  mudar a relevância.
- `SaidaSugestao` (schema `relevancia_sugestao` v1): Sugestão da IA (D004-13), só recomendação.

Os JSON Schemas em `recursos_ia/schemas/<nome>/v<N>.json` são gerados destes modelos; um teste de contrato garante
que são iguais. Nenhum campo de valor monetário nem de data: prazo e elevação são decididos por código (P2). Os
números da manchete e do impacto são conferidos por código contra o título e os trechos citados (`manchete.py`).
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

TrechoIA = Annotated[str, Field(max_length=300)]
# A manchete tem até 110 caracteres (conferido por código, `manchete.MAX_MANCHETE`); o schema dá folga para que uma
# manchete um pouco longa seja descartada sozinha, sem derrubar a avaliação inteira.
MancheteIA = Annotated[str | None, Field(max_length=160)]
ImpactoIA = Annotated[str | None, Field(max_length=400)]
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


class SaidaRelevanciaV2(_Base):
    trechos: list[TrechoIA] = Field(min_length=1, max_length=4)
    justificativa: str = Field(min_length=10, max_length=600)
    relevancia: Literal["alta", "media", "baixa", "nao_se_aplica"]
    manchete: MancheteIA
    impacto: ImpactoIA
    temas: list[TemaRelevanciaIA]
    alteracoes: list[AlteracaoIA]


class SaidaManchete(_Base):
    trechos: list[TrechoIA] = Field(min_length=1, max_length=3)
    manchete: MancheteIA
    impacto: ImpactoIA


class SaidaSugestao(_Base):
    atencao: Literal["prioritaria", "normal"]
    justificativa: str = Field(min_length=10, max_length=600)
    trechos: list[TrechoIA] = Field(min_length=1, max_length=3)
