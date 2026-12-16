"""Interface única dos canais de entrega (C5): o entregador não conhece o transporte."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Protocol

ResultadoCanal = Literal["sucesso", "aceito", "falha_temporaria", "falha_definitiva"]


@dataclass(frozen=True)
class Mensagem:
    alerta_id: str
    lista: str
    assunto: str
    texto: str
    html: str
    destinatarios: tuple[str, ...]
    criado_em: datetime
    id_mensagem: str  # Message-ID estável do alerta (`<uuid@dominio>`)
    em_resposta_a: str | None = None  # Message-ID do alerta pai (continuação, C3)


@dataclass(frozen=True)
class Envio:
    resultado: ResultadoCanal
    destino: str | None = None  # o que identifica a entrega (caminho relativo, nome lógico); nunca segredo
    codigo: str | None = None
    detalhe: str | None = None
    id_mensagem: str | None = None


class Canal(Protocol):
    nome: str

    def enviar(self, mensagem: Mensagem, responder_a: str | None = None) -> Envio: ...
