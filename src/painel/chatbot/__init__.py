"""Chatbot RAG sobre a base oficial (spec 007; versão da demo de 01/12/2026).

Fluxo de uma pergunta (`resposta.responder`):
1. máscara de CPF/CNPJ (D007-08) antes de buscar, gravar e montar o prompt;
2. intenções por código: tabelas do SVRS (D007-06) e pedido de cálculo (CA007-06);
3. busca híbrida (tsvector + vetor, RRF) só em trechos de itens oficiais (`chatbot.trecho_buscavel`); nada acima do
   critério → "não sei", sem chamar a IA (CA007-02);
4. resposta pelo `ServicoIA` (`chat_resposta`), registrada em `nucleo.ia_chamada` e validada pelo pydantic. Na demo,
   o "modelo" é o gerador extrativo (frases tiradas dos próprios trechos) entregue ao `AdaptadorFixo`;
5. validação pós-resposta por código (citação em 1..k, sem "R$", números presentes no trecho citado);
6. sinais de mercado (D007-02) num bloco à parte, nunca como citação.

`config/chatbot.yaml` é lido aqui (`carregar`); arquivo ausente ou inválido levanta `ConfiguracaoInvalida`.
"""

from __future__ import annotations

import hashlib
import re
from functools import cached_property
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from painel.nucleo.config import ConfiguracaoInvalida

CONFIG_CHATBOT = Path("config/chatbot.yaml")
CONFIG_TEXTO = "chatbot.painel_pt"


class _Modelo(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Fatiador(_Modelo):
    versao: int = Field(ge=1)
    alvo_tokens: int = Field(ge=16)
    maximo_tokens: int = Field(ge=16)
    sobreposicao_tokens: int = Field(ge=0)
    cortes: list[str]

    @field_validator("cortes")
    @classmethod
    def _regex(cls, v: list[str]) -> list[str]:
        for p in v:
            re.compile(p)
        return v


class Busca(_Modelo):
    k_prompt: int = Field(ge=1, le=12)
    max_por_documento: int = Field(ge=1)
    candidatos: int = Field(ge=1, le=200)
    rrf_k: int = Field(ge=1)
    cobertura_minima: float = Field(gt=0, le=1)
    ignorar_lexemas: frozenset[str] = frozenset()


class Pergunta(_Modelo):
    max_caracteres: int = Field(ge=1, le=1000)


class TabelasSvrs(_Modelo):
    padrao: str
    link: str = Field(pattern=r"^https://")
    presumido: str | None = None


class Sinais(_Modelo):
    maximo: int = Field(ge=0, le=3)


class Mensagens(_Modelo):
    sem_base: str
    sem_base_oficial: str
    calculo: str
    calculo_sem_regras: str
    tabelas_svrs: str
    privacidade: str
    independente: str
    erro: str


class ConfigChatbot(_Modelo):
    versao_formato: int = Field(ge=1, le=1)
    fatiador: Fatiador
    busca: Busca
    pergunta: Pergunta
    pedido_calculo: list[str] = Field(min_length=1)
    tabelas_svrs: TabelasSvrs
    sinais: Sinais
    mensagens: Mensagens
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")

    @field_validator("pedido_calculo")
    @classmethod
    def _padroes(cls, v: list[str]) -> list[str]:
        for p in v:
            re.compile(p)
        return v

    @cached_property
    def re_calculo(self) -> tuple[re.Pattern[str], ...]:
        return tuple(re.compile(p) for p in self.pedido_calculo)

    @cached_property
    def re_svrs(self) -> re.Pattern[str]:
        return re.compile(self.tabelas_svrs.padrao)


def carregar(caminho: Path = CONFIG_CHATBOT) -> ConfigChatbot:
    caminho = Path(caminho)
    try:
        bruto = caminho.read_bytes()
    except OSError as erro:
        raise ConfiguracaoInvalida(f"configuração do chatbot ausente: {caminho} ({erro})") from None
    try:
        dados = yaml.safe_load(bruto)
        if not isinstance(dados, dict):
            raise ValueError("o arquivo precisa ser um mapa YAML")
        return ConfigChatbot.model_validate(dados | {"sha256": hashlib.sha256(bruto).hexdigest()})
    except (ValidationError, ValueError, re.error, yaml.YAMLError) as erro:
        raise ConfiguracaoInvalida(f"configuração do chatbot inválida ({caminho}): {erro}") from None
