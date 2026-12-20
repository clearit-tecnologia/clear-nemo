"""Tipos do serviço de IA (plano 002 §6.4)."""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterator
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
    # Acréscimos da 007 (opcionais; None = não vai no corpo, comportamento anterior):
    top_p: float | None = None
    prioridade: int | None = None  # `priority` do servidor (vLLM), só quando configurado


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


class IAOcupada(IAIndisponivel):
    """O gateway recusou por limite de requisições (HTTP 429) ou o teto local de chamadas simultâneas está cheio:
    serviço ocupado. No chat, sem nova tentativa automática; no lote, o trabalho é adiado sem consumir tentativa.
    `espera_s`: espera sugerida pelo servidor (`Retry-After`, em segundos), se houver. `origem`: `http_429` (gateway)
    ou `teto_local` (`PAINEL_LLM_SIMULTANEAS` cheio)."""

    def __init__(
        self, *args: object, espera_s: float | None = None, origem: Literal["teto_local", "http_429"] = "http_429"
    ) -> None:
        super().__init__(*args)
        self.espera_s = espera_s
        self.origem = origem


class IACancelada(Exception):
    """A geração foi interrompida por `FluxoBruto.fechar()` (cancelamento da usuária, desconexão ou encerramento)."""


class IAErro(Exception):
    """Resposta inesperada do serviço de LLM (HTTP de erro, protocolo inválido). `status`: HTTP do erro, se houver
    (007; None = erro de protocolo ou erro dentro do streaming)."""

    def __init__(self, *args: object, status: int | None = None) -> None:
        super().__init__(*args)
        self.status = status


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


class FluxoBruto:
    """Geração em streaming (spec 007): itera os pedaços de texto do LLM na thread que consome; `fechar()` pode ser
    chamado de OUTRA thread e interrompe a leitura na hora (o adaptador registra em `ao_fechar` como cortar a conexão,
    ex.: `shutdown` do socket, que acorda o `recv` bloqueado e avisa o servidor).

    Depois de esgotado, `resposta` traz o texto completo e os metadados. Interrompido, a iteração levanta
    `IACancelada`. Uma iteração só.
    """

    def __init__(self, gerar: Callable[[FluxoBruto], Iterator[str]]) -> None:
        self._gerar = gerar
        self._fechado = threading.Event()
        self._trava = threading.Lock()
        self._interruptores: list[Callable[[], None]] = []
        self.resposta: RespostaBruta | None = None

    @property
    def fechado(self) -> bool:
        return self._fechado.is_set()

    def esperar_fechamento(self, segundos: float) -> bool:
        """Espera até `segundos` (ou até `fechar()`); True se foi fechado. Para atrasos simulados interrompíveis."""
        return self._fechado.wait(segundos)

    def ao_fechar(self, interromper: Callable[[], None]) -> None:
        """Registra como interromper a leitura em curso; já fechado → chama na hora."""
        with self._trava:
            if not self._fechado.is_set():
                self._interruptores.append(interromper)
                return
        interromper()

    def fechar(self) -> None:
        with self._trava:
            if self._fechado.is_set():
                return
            self._fechado.set()
            interruptores, self._interruptores = self._interruptores, []
        for interromper in interruptores:
            try:
                interromper()
            except OSError:
                pass  # conexão já fechada pelo outro lado

    def __iter__(self) -> Iterator[str]:
        if self.fechado:
            raise IACancelada("geração cancelada antes de começar")
        try:
            for pedaco in self._gerar(self):
                if self.fechado:
                    raise IACancelada("geração cancelada")
                yield pedaco
        except IACancelada:
            raise
        except Exception:
            if self.fechado:  # a conexão cortada por `fechar()` aparece como erro de transporte
                raise IACancelada("geração cancelada") from None
            raise
        if self.fechado:
            raise IACancelada("geração cancelada")
