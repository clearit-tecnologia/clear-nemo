"""Configuração das regras do diagnóstico (`config/diagnostico.yaml`, plano 005 §7.6).

`regras_versao` = `diagnostico-<versao>/<SHA-256 do arquivo, 12 primeiros>`, gravado em cada versão do diagnóstico
(Princípio 7). Arquivo ausente ou inválido é `ConfiguracaoInvalida` (o processo não sobe).
"""

from __future__ import annotations

import hashlib
from datetime import date
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from painel.nucleo.config import ConfiguracaoInvalida

CONFIG_DIAGNOSTICO = Path("config/diagnostico.yaml")

Nivel = Literal["alta", "media", "baixa"]
Esforco = Literal["baixo", "medio", "alto"]
NIVEIS: tuple[str, ...] = ("alta", "media", "baixa")
ESFORCOS: tuple[str, ...] = ("baixo", "medio", "alto")
AREAS: tuple[str, ...] = ("fiscal", "fornecedor_sistema", "juridico", "contratos_e_precos", "comercial", "ti", "outra")
CATEGORIAS_JURIDICO: tuple[str, ...] = (
    "aditivo_contratual",
    "revisao_preco_contrato_publico",
    "estrutura_societaria",
    "litigio",
)


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ConfigRN19(_Base):
    dias_antes: int = Field(default=15, ge=0, le=365)
    esforco: Esforco = "medio"


class UrgenciaDias(_Base):
    alta: int = Field(ge=0)
    media: int = Field(ge=0)

    @model_validator(mode="after")
    def _ordem(self) -> UrgenciaDias:
        if self.media < self.alta:
            raise ValueError("urgencia_dias.media precisa ser maior ou igual a urgencia_dias.alta")
        return self


class DestinoJuridico(_Base):
    tipo: Literal["interno", "escritorio", "a_definir"]
    nome: str = Field(min_length=1)
    contato: str | None = None


class HistoricoTermos(_Base):
    versao: int = Field(ge=1)
    pedido_por: str = Field(min_length=1)
    aplicado_por: str = Field(min_length=1)
    em: date
    motivo: str = Field(min_length=1)


class TermosJuridico(_Base):
    versao: int = Field(ge=1)
    historico: list[HistoricoTermos] = Field(min_length=1)
    termos: dict[str, list[str]]

    @model_validator(mode="after")
    def _coerente(self) -> TermosJuridico:
        desconhecidas = set(self.termos) - set(CATEGORIAS_JURIDICO)
        if desconhecidas:
            raise ValueError(f"categorias de jurídico desconhecidas: {sorted(desconhecidas)}")
        if max(h.versao for h in self.historico) != self.versao:
            raise ValueError("juridico_termos.versao precisa ter uma entrada correspondente no histórico")
        if any(not t.strip() for lista in self.termos.values() for t in lista):
            raise ValueError("termo do jurídico vazio")
        return self


class Relacionados(_Base):
    modo: Literal["deterministico", "semantico"] = "deterministico"
    max: int = Field(default=3, ge=0, le=3)


class ConfigDiagnostico(_Base):
    versao: int = Field(ge=1)
    sla_min: int = Field(default=60, ge=1)
    limiar_baixa_confianca: float = Field(default=0.6, ge=0, le=1)
    max_tentativas: int = Field(default=3, ge=1, le=10)
    rn19: ConfigRN19 = ConfigRN19()
    urgencia_dias: UrgenciaDias
    matriz: dict[Nivel, dict[Esforco, Nivel]]
    juridico_destino: DestinoJuridico
    juridico_termos: TermosJuridico
    areas: list[str]
    relacionados: Relacionados = Relacionados()
    sha256: str = Field(default="", exclude=True)

    @model_validator(mode="after")
    def _matriz_completa(self) -> ConfigDiagnostico:
        for u in NIVEIS:
            for e in ESFORCOS:
                if e not in self.matriz.get(u, {}):  # type: ignore[call-overload]
                    raise ValueError(f"matriz sem a célula urgência {u} × esforço {e}")
        if set(self.areas) != set(AREAS):
            raise ValueError(f"areas precisa ser exatamente {list(AREAS)} (D005-12)")
        return self

    @property
    def regras_versao(self) -> str:
        return f"diagnostico-{self.versao}/{self.sha256[:12]}" if self.sha256 else f"diagnostico-{self.versao}"


def carregar(caminho: Path = CONFIG_DIAGNOSTICO) -> ConfigDiagnostico:
    caminho = Path(caminho)
    if not caminho.is_file():
        raise ConfiguracaoInvalida(f"configuração do diagnóstico ausente: {caminho}")
    bruto = caminho.read_bytes()
    try:
        dados = yaml.safe_load(bruto.decode("utf-8"))
        return ConfigDiagnostico.model_validate({**dados, "sha256": hashlib.sha256(bruto).hexdigest()})
    except (ValidationError, ValueError, AttributeError, TypeError) as erro:
        raise ConfiguracaoInvalida(f"configuração do diagnóstico inválida ({caminho}): {erro}") from None
