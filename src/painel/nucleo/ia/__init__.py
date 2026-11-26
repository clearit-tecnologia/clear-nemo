"""Serviço de IA compartilhado (plano 002 §6.4; P2, P4, P5, P6).

Ponto de entrada único das features: `ServicoIA.executar`. Ninguém chama o adaptador direto.
"""

from painel.nucleo.ia.servico import ServicoIA
from painel.nucleo.ia.tipos import (
    IAIndisponivel,
    IATimeout,
    Mensagem,
    PedidoEstruturado,
    PedidoTexto,
    PrivacidadeViolada,
    RespostaBruta,
    SaidaValidada,
    Saude,
)

__all__ = [
    "IAIndisponivel",
    "IATimeout",
    "Mensagem",
    "PedidoEstruturado",
    "PedidoTexto",
    "PrivacidadeViolada",
    "RespostaBruta",
    "SaidaValidada",
    "Saude",
    "ServicoIA",
]
