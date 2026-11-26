"""Saída estruturada da classificação por LLM (schema `classificacao` v1, plano 002 §7.2, ADR-17).

O JSON Schema em `recursos_ia/schemas/classificacao/v1.json` é gerado deste modelo; um teste de contrato
garante que os dois são iguais. Nenhum campo de valor monetário: a IA não calcula (Princípio 2).
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

TipoNorma = Literal[
    "lei",
    "decreto",
    "resolucao",
    "ato_conjunto",
    "ato_tecnico",
    "nota_tecnica",
    "release",
    "noticia",
    "tabela",
    "proposicao",
    "outro",
]


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class TributoIA(_Base):
    codigo: Literal["CBS", "IBS", "IS", "transicao"]
    trecho: str = Field(max_length=300)


class TemaIA(_Base):
    codigo: str = Field(max_length=60)  # enum do perfil vigente, aplicado na especialização do schema
    trecho: str = Field(max_length=300)


class DataIA(_Base):
    tipo: Literal["vigencia", "homologacao", "producao", "prazo"]
    data: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    expressao_relativa: str | None = Field(default=None, max_length=200)
    trecho: str = Field(max_length=400)


class SaidaClassificacao(_Base):
    tipo: TipoNorma | None
    tipo_trecho: str | None = Field(default=None, max_length=300)
    tributos: list[TributoIA]
    temas: list[TemaIA]
    datas: list[DataIA]
