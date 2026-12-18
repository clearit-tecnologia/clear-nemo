"""Interface do adaptador de LLM (plano 002 §6.4)."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator
from typing import Any, ClassVar, Protocol

from painel.nucleo.ia.tipos import FluxoBruto, Mensagem, PedidoEstruturado, PedidoTexto, RespostaBruta, Saude


class AdaptadorLLM(Protocol):
    nome: ClassVar[str]  # "local" | "externo" | "fixo"

    def gerar_estruturado(self, p: PedidoEstruturado) -> RespostaBruta: ...

    # 007: mesma geração estruturada, pedaço a pedaço, cancelável de outra thread (`FluxoBruto.fechar`).
    def gerar_estruturado_stream(self, p: PedidoEstruturado) -> FluxoBruto: ...

    def gerar_texto_stream(self, p: PedidoTexto) -> Iterator[str]: ...

    def saude(self) -> Saude: ...


def json_canonico(valor: Any) -> bytes:
    return json.dumps(valor, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def entrada_canonica(mensagens: list[Mensagem], json_schema: dict | None) -> bytes:
    """Entrada renderizada + schema especializado em JSON canônico.

    É o conteúdo gravado em `nucleo.arquivo` (`ia_chamada.entrada_sha256`) e o SHA-256 dela é a
    chave das respostas gravadas do adaptador `fixo`: a saída de qualquer chamada registrada pode
    ser reproduzida a partir da entrada (ADR-18).
    """
    return json_canonico(
        {
            "mensagens": [{"papel": m.papel, "conteudo": m.conteudo} for m in mensagens],
            "json_schema": json_schema,
        }
    )


def chave_entrada(mensagens: list[Mensagem], json_schema: dict | None) -> str:
    return hashlib.sha256(entrada_canonica(mensagens, json_schema)).hexdigest()
