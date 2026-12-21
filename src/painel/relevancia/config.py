"""Configuração do filtro de relevância (`config/relevancia.yaml`, plano 004 §7.6).

`regras_versao` = versão do arquivo + SHA-256 + versão da normalização de texto, gravada em cada avaliação.
Arquivo ausente ou fora do formato → `ConfiguracaoInvalida` (o processo não sobe, Princípio 5).
"""

from __future__ import annotations

import hashlib
from functools import cached_property
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from painel.coleta.termos import Termos
from painel.nucleo import texto as ntexto
from painel.nucleo.config import ConfiguracaoInvalida

CONFIG_RELEVANCIA = Path("config/relevancia.yaml")
PRESUMIDO_365 = "fis-d004-12"


class _Modelo(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class LimitesDias(_Modelo):
    vigencia_proxima: int = Field(ge=0)
    alteracao_estrutural: int = Field(ge=0)
    vigencia_365: int = Field(ge=0)

    @model_validator(mode="after")
    def _ordem(self) -> LimitesDias:
        if not self.vigencia_proxima <= self.alteracao_estrutural <= self.vigencia_365:
            raise ValueError("limites_dias: use vigencia_proxima ≤ alteracao_estrutural ≤ vigencia_365")
        return self


class Reavaliacao(_Modelo):
    hora_local: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")


class Feed(_Modelo):
    itens_por_pagina: int = Field(ge=1, le=200)
    baixa_maximo: int = Field(ge=1, le=500)
    descartados_por_pagina: int = Field(ge=1, le=200)


class ConfigManchete(_Modelo):
    """Texto enviado ao trabalho `relevancia_manchete` (D004-20, adendo de 21/12/2026). O teto efetivo também respeita
    `max_tokens_entrada` da tarefa em `config/ia.yaml` (`painel.relevancia.manchete.limite_texto`)."""

    max_caracteres: int = Field(6000, ge=500, le=20000)


class AvaliacaoConjunto(_Modelo):
    cobertura_minima_alta: float = Field(ge=0, le=1)
    precisao_minima_relevante: float = Field(ge=0, le=1)


class ConfigRelevancia(_Modelo):
    model_config = ConfigDict(extra="forbid", frozen=True, ignored_types=(cached_property,))

    versao: int = Field(ge=1)
    termos_reforma: list[str] = Field(min_length=1)
    termos_reforma_sensiveis_a_caixa: list[str] = []
    termos_zf_condicionais: list[str] = []
    termos_zf_territoriais: list[str] = Field(min_length=1)
    termos_institucionais_trilha: list[str] = []  # PRESUMIDO(fis-d004-trilha-com-termo)
    fontes_lei_da_reforma: list[str] = []
    tema_principal_caracteres: int = Field(ge=100)
    camada2_caracteres_texto: int = Field(ge=100)
    manchete: ConfigManchete = ConfigManchete()
    limites_dias: LimitesDias
    exigir_estrutural_365: bool
    descartados_inclui_baixa: bool = False
    reavaliacao: Reavaliacao
    feed: Feed
    avaliacao_conjunto: AvaliacaoConjunto
    presumidos: dict[str, str] = {}
    sha256: str = Field(default="0" * 64, pattern=r"^[0-9a-f]{64}$")

    @property
    def regras_versao(self) -> str:
        return f"relevancia-{self.versao}/{self.sha256[:12]}/{ntexto.VERSAO}"

    def regra(self, nome: str) -> str:
        """Nome da regra + versão, gravado em `relevancia.motivo.regra`."""
        return f"{nome}@relevancia-{self.versao}"

    @cached_property
    def t_reforma(self) -> Termos:
        return Termos(self.termos_reforma)

    @cached_property
    def t_zf_condicionais(self) -> Termos:
        return Termos(self.termos_zf_condicionais)

    @cached_property
    def t_zf_territoriais(self) -> Termos:
        return Termos(self.termos_zf_territoriais)

    @cached_property
    def t_institucionais_trilha(self) -> Termos:
        return Termos(self.termos_institucionais_trilha)

    def presumidos_da_faixa(self, dias: int | None) -> tuple[str, ...]:
        """Selo "Presumido" quando a regra presumida da D004-12 decide a faixa do item (91 a 365 dias)."""
        if (
            self.exigir_estrutural_365
            and PRESUMIDO_365 in self.presumidos
            and dias is not None
            and self.limites_dias.alteracao_estrutural < dias <= self.limites_dias.vigencia_365
        ):
            return (PRESUMIDO_365,)
        return ()


def carregar(caminho: Path = CONFIG_RELEVANCIA) -> ConfigRelevancia:
    caminho = Path(caminho)
    try:
        bruto = caminho.read_bytes()
    except OSError as erro:
        raise ConfiguracaoInvalida(f"configuração do filtro de relevância ausente: {caminho} ({erro})") from None
    try:
        dados = yaml.safe_load(bruto)
        if not isinstance(dados, dict):
            raise ValueError("o arquivo precisa ser um mapa YAML")
        return ConfigRelevancia.model_validate(dados | {"sha256": hashlib.sha256(bruto).hexdigest()})
    except (ValidationError, ValueError, yaml.YAMLError) as erro:
        raise ConfiguracaoInvalida(f"configuração do filtro de relevância inválida ({caminho}): {erro}") from None
