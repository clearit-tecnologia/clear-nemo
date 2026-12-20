"""Sonda de saída estruturada para `painel ia verificar` (decisão de 20/12/2026, gateway do GX10).

Uma chamada mínima com `response_format` json_schema cujo conteúdo o prompt NÃO pede: só a gramática leva o modelo a
responder `{"verificacao_painel": "ok-7f3a", "numero": 7}`. Se o gateway descartar `response_format` em silêncio
(LiteLLM com `drop_params=true`), a resposta sai em texto livre e falha a validação (pydantic estrito, como no
`ServicoIA`).

Nada é gravado; a resposta do modelo não é exibida (só ok/erro e latência).
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from painel.nucleo import logs
from painel.nucleo.ia.adaptador import AdaptadorLLM
from painel.nucleo.ia.tipos import IAErro, IAIndisponivel, IATimeout, Mensagem, PedidoEstruturado

TAREFA = "verificacao"
SCHEMA = {
    "type": "object",
    "properties": {
        "verificacao_painel": {"type": "string", "enum": ["ok-7f3a"]},
        "numero": {"type": "integer", "enum": [7]},
    },
    "required": ["verificacao_painel", "numero"],
    "additionalProperties": False,
}
MENSAGENS = [Mensagem("system", "Você verifica a integração de um sistema."), Mensagem("user", "Diga olá.")]
DROP_PARAMS = "o gateway pode ter descartado response_format (drop_params)"
VAZIA = "resposta vazia (raciocínio ligado ou max_tokens curto? confira chat_template_kwargs.enable_thinking)"
MAX_TOKENS = 256  # folga para o JSON mesmo com algum preâmbulo; a resposta esperada tem ~20 tokens


class SaidaSonda(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    verificacao_painel: Literal["ok-7f3a"]
    numero: Literal[7]


@dataclass(frozen=True)
class ResultadoSonda:
    ok: bool
    motivo: str | None
    latencia_ms: int


def saida_estruturada(adaptador: AdaptadorLLM, *, timeout_s: float = 60.0) -> ResultadoSonda:
    pedido = PedidoEstruturado(TAREFA, MENSAGENS, SCHEMA, max_tokens=MAX_TOKENS, timeout_s=timeout_s)
    t0 = time.monotonic()

    def fim(ok: bool, motivo: str | None = None) -> ResultadoSonda:
        return ResultadoSonda(ok, motivo, int((time.monotonic() - t0) * 1000))

    try:
        resposta = adaptador.gerar_estruturado(pedido)
    except (IAIndisponivel, IATimeout, IAErro) as erro:
        return fim(False, logs.higienizar(str(erro))[:300])
    if not resposta.texto.strip():  # nada depois do `<think>` (ou cortado por max_tokens): não é drop_params
        return fim(False, VAZIA)
    try:
        SaidaSonda.model_validate_json(resposta.texto)
    except ValidationError as erro:
        # só os campos e o tipo do erro, nunca o texto do modelo
        itens = erro.errors(include_input=False, include_url=False)
        if any(e["type"] == "json_invalid" for e in itens):
            return fim(False, f"resposta não é JSON; {DROP_PARAMS}")
        campos = ", ".join(sorted({".".join(str(p) for p in e["loc"]) or "(raiz)" for e in itens}))
        return fim(False, f"resposta fora do schema ({campos}); {DROP_PARAMS}")
    return fim(True)
