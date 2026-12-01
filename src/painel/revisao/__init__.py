"""Feature 006 — revisão do pré-diagnóstico e plano de ação (spec 006, plano 006 + adendo de 30/11/2026).

- `decisao`: aprovar, ajustar (nova versão humana) e descartar; uma decisão definitiva por diagnóstico.
- `geracao`: linhas pré-preenchidas e criação das ações (RN16 e RN19 obrigatórias, D006-09).
- `acoes` / `evidencias`: novas versões de status e anexos (conclusão só com evidência, RN24).
- `ordem` / `prazos`: funções puras (ordem-v2 e situação do prazo); `sugestao`: Sugestão da IA (recomendação).
- `consultas`: leitura para as telas, para a 008 e para a 009 (`acoes_para_alertas`).

Este módulo guarda o que é comum: a configuração (`config/revisao.yaml`), o autor da operação e os erros.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal
from uuid import UUID

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from painel.nucleo.config import ConfiguracaoInvalida

CONFIG_REVISAO = Path("config/revisao.yaml")

PRESUMIDO_ACOMPANHANTE = "fis-d006-01"
PRESUMIDO_APROVACAO = "fis-d006-02"
PRESUMIDO_EVIDENCIA = "fis-d006-05"
PRESUMIDO_ORDEM = "fis-d006-13"
PRESUMIDO_ANTIVIRUS = "ti-antivirus"

Esforco = Literal["baixo", "medio", "alto"]
ESFORCOS: tuple[str, ...] = ("baixo", "medio", "alto")
STATUS: tuple[str, ...] = ("a_fazer", "em_andamento", "concluida", "cancelada")
TERMINAIS = frozenset({"concluida", "cancelada"})
AREAS: tuple[str, ...] = ("fiscal", "fornecedor_sistema", "juridico", "contratos_e_precos", "comercial", "ti", "outra")


class ErroValidacao(ValueError):
    """Entrada recusada pelas regras (tela: 422 com a lista de mensagens em pt-BR)."""

    def __init__(self, mensagens: list[str] | str) -> None:
        self.mensagens = [mensagens] if isinstance(mensagens, str) else list(mensagens)
        super().__init__("; ".join(self.mensagens))


class Conflito(RuntimeError):
    """Outra pessoa já decidiu/alterou (corrida) ou o estado não permite a operação (tela: 409)."""


class NaoEncontrado(LookupError):
    """Diagnóstico, ação ou evidência inexistente (tela: 404)."""


@dataclass(frozen=True)
class Autor:
    """Quem age. Na web vem da sessão (`ContextoAcesso`); na semente da demo, o ator `semente-demo`."""

    ator: str
    tipo: Literal["pessoa", "sistema"] = "pessoa"
    origem: str = "web"
    ator_id: str | None = None
    perfil: str | None = None
    ip: str | None = None
    sessao_id: UUID | str | None = None


# ---- configuração ------------------------------------------------------------------------------------------
class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ConfigOrdem(_Base):
    regra_versao: str = Field(min_length=1)
    vence_em_breve_dias: int = Field(ge=0, le=30)
    faixas_urgencia_dias: tuple[int, int]

    @model_validator(mode="after")
    def _faixas(self) -> ConfigOrdem:
        a, b = self.faixas_urgencia_dias
        if not 0 < a < b:
            raise ValueError("faixas_urgencia_dias: use 0 < primeira < segunda")
        return self


class ConfigPrazos(_Base):
    lembrete_dias: int = Field(ge=1, le=30)
    escalar_apos_dias_uteis: int = Field(ge=0, le=30)


class ConfigJuridico(_Base):
    prazo_dias_uteis: int = Field(ge=1, le=60)
    antes_da_vigencia_dias_uteis: int = Field(ge=0, le=30)
    esforco_padrao: Esforco


class ConfigJustificativa(_Base):
    minimo_caracteres: int = Field(ge=1, le=200)


class ConfigEvidencia(_Base):
    extensoes: tuple[str, ...] = Field(min_length=1)
    max_mb: int = Field(ge=1, le=100)
    guarda_anos: int = Field(ge=1)

    @property
    def max_bytes(self) -> int:
        return self.max_mb * 1024 * 1024


class ConfigRevisao(_Base):
    versao_formato: Literal[1]
    ordem: ConfigOrdem
    prazos: ConfigPrazos
    juridico: ConfigJuridico
    justificativa: ConfigJustificativa
    evidencia: ConfigEvidencia
    sha256: str = ""


def carregar(caminho: Path = CONFIG_REVISAO) -> ConfigRevisao:
    try:
        bruto = caminho.read_bytes()
        dados = yaml.safe_load(bruto)
        if not isinstance(dados, dict):
            raise ConfiguracaoInvalida(f"{caminho}: esperado um mapeamento YAML")
        return ConfigRevisao(**dados, sha256=hashlib.sha256(bruto).hexdigest())
    except FileNotFoundError:
        raise ConfiguracaoInvalida(f"{caminho} não encontrado (rode a partir da raiz do projeto)") from None
    except (yaml.YAMLError, ValidationError, TypeError) as erro:
        raise ConfiguracaoInvalida(f"{caminho} inválido: {erro}") from erro


@lru_cache(maxsize=1)
def config() -> ConfigRevisao:
    """Configuração carregada uma vez por processo."""
    return carregar()


def exigir_justificativa(valor: str | None, *, rotulo: str = "A justificativa") -> str:
    """Justificativa com o mínimo configurado (D006-04, D006-08). Devolve o texto sem espaços nas pontas."""
    texto = (valor or "").strip()
    minimo = config().justificativa.minimo_caracteres
    if len(texto) < minimo:
        raise ErroValidacao(f"{rotulo} é obrigatória, com pelo menos {minimo} caracteres.")
    if len(texto) > 1000:
        raise ErroValidacao(f"{rotulo} tem {len(texto)} caracteres; o limite é 1000.")
    return texto
