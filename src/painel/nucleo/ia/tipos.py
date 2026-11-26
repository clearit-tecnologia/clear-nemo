"""Tipos do serviço de IA (plano 002 §6.4)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, TypeVar

from pydantic import BaseModel

M = TypeVar("M", bound=BaseModel)  # usado nas assinaturas de `ServicoIA.executar`


@dataclass(frozen=True)
class Mensagem:
    papel: Literal["system", "user", "assistant"]
    conteudo: str


@dataclass(frozen=True)
class PedidoEstruturado:
    tarefa: str
    mensagens: list[Mensagem]
    json_schema: dict
    max_tokens: int
    timeout_s: float
    temperatura: float = 0.0
    seed: int = 42


@dataclass(frozen=True)
class PedidoTexto:
    tarefa: str
    mensagens: list[Mensagem]
    max_tokens: int
    timeout_s: float


@dataclass(frozen=True)
class RespostaBruta:
    texto: str
    modelo: str
    modelo_sha256: str | None
    tokens_entrada: int | None
    tokens_saida: int | None
    duracao_ms: int


@dataclass(frozen=True)
class Saude:
    ok: bool
    motivo: str | None = None


class IAIndisponivel(Exception):
    """Serviço de LLM fora do ar (conexão recusada, modelo carregando)."""


class IATimeout(Exception):
    """A geração passou do `timeout_s`; a conexão já foi fechada."""


class IAErro(Exception):
    """Resposta inesperada do serviço de LLM (HTTP de erro, protocolo inválido)."""


class PrivacidadeViolada(Exception):
    """O contexto da ClearIT trazia CNPJ ou CPF; nada foi enviado ao LLM (P4)."""


@dataclass(frozen=True)
class SaidaValidada[T: BaseModel]:
    dados: T
    ia_chamada_id: int
    adaptador: str
    modelo: str
    prompt_versao: int
    schema_versao: int
    texto_enviado: dict[str, str]  # texto de norma já mascarado (base do `contem_trecho`)
