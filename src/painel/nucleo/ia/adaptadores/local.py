"""Adaptador `local`: `llama-server` do llama.cpp pela API compatível com OpenAI (ADR-15).

- `POST /v1/chat/completions` com `response_format: {type: json_schema, json_schema: {name, schema,
  strict: true}}` (o servidor converte o schema em gramática), `cache_prompt` e `max_tokens`;
- `stream: true` internamente: a resposta chega aos pedaços e, quando o `timeout_s` estoura, a
  conexão é fechada, o que libera o slot do servidor (risco R7);
- conexão recusada → `IAIndisponivel`; estouro de tempo → `IATimeout`;
- `/health` e `/v1/models` na verificação de saúde (modelo carregado = o esperado).

Não publica eventos: `ia.indisponivel`/`ia.normalizada` são do laço da fila.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Iterator
from pathlib import PurePosixPath
from typing import Any, ClassVar

import httpx

from painel.nucleo import logs
from painel.nucleo.ia.tipos import (
    IAErro,
    IAIndisponivel,
    IATimeout,
    PedidoEstruturado,
    PedidoTexto,
    RespostaBruta,
    Saude,
)

log = logging.getLogger(__name__)

CONEXAO_S = 5.0


class ClienteChat:
    """Cliente de `/v1/chat/completions` com streaming SSE e prazo total por pedido."""

    nome: ClassVar[str]
    extras_corpo: ClassVar[dict[str, Any]] = {}

    def __init__(
        self,
        url: str,
        *,
        modelo: str | None,
        modelo_sha256: str | None,
        cabecalhos: dict[str, str] | None = None,
        usar_proxy_do_ambiente: bool = False,
        conexao_s: float = CONEXAO_S,
    ) -> None:
        self.url = url.rstrip("/")
        self.modelo = modelo
        self.modelo_sha256 = modelo_sha256
        self.conexao_s = conexao_s
        self._cliente = httpx.Client(headers=cabecalhos or {}, follow_redirects=False, trust_env=usar_proxy_do_ambiente)

    def fechar(self) -> None:
        self._cliente.close()

    # ---- streaming ---------------------------------------------------------------------------

    def _mensagens(self, mensagens) -> list[dict[str, str]]:
        return [{"role": m.papel, "content": m.conteudo} for m in mensagens]

    def _eventos(self, corpo: dict[str, Any], timeout_s: float) -> Iterator[dict[str, Any]]:
        """Pedaços SSE já decodificados. Ao sair (erro, prazo ou fim), a conexão é fechada."""
        prazo = time.monotonic() + timeout_s
        tempo = httpx.Timeout(timeout_s, connect=min(self.conexao_s, timeout_s))
        try:
            with self._cliente.stream("POST", f"{self.url}/v1/chat/completions", json=corpo, timeout=tempo) as r:
                if r.status_code == 503:
                    raise IAIndisponivel(f"{self.nome}: serviço de LLM respondeu HTTP 503 (modelo carregando?)")
                if r.status_code >= 400:
                    trecho = r.read()[:200].decode("utf-8", "replace")
                    raise IAErro(f"{self.nome}: HTTP {r.status_code}: {logs.higienizar(trecho)}")
                for linha in r.iter_lines():
                    if time.monotonic() > prazo:
                        raise IATimeout(f"{self.nome}: geração passou de {timeout_s} s; conexão fechada")
                    if not linha.startswith("data:"):
                        continue  # linha vazia, comentário ou `event:`
                    dado = linha[5:].strip()
                    if dado == "[DONE]":
                        return
                    try:
                        pedaco = json.loads(dado)
                    except ValueError:
                        raise IAErro(f"{self.nome}: pedaço SSE não é JSON") from None
                    if isinstance(pedaco, dict) and pedaco.get("error"):
                        raise IAErro(f"{self.nome}: erro do servidor: {logs.higienizar(str(pedaco['error']))[:200]}")
                    yield pedaco
                if time.monotonic() > prazo:
                    raise IATimeout(f"{self.nome}: geração passou de {timeout_s} s")
        except (httpx.ConnectError, httpx.ConnectTimeout) as erro:
            raise IAIndisponivel(f"{self.nome}: sem conexão com o serviço de LLM ({type(erro).__name__})") from None
        except httpx.TimeoutException as erro:
            raise IATimeout(f"{self.nome}: sem resposta em {timeout_s} s ({type(erro).__name__})") from None
        except httpx.TransportError as erro:
            raise IAIndisponivel(f"{self.nome}: conexão interrompida ({type(erro).__name__})") from None

    # ---- interface ---------------------------------------------------------------------------

    def gerar_estruturado(self, p: PedidoEstruturado) -> RespostaBruta:
        corpo = {
            "model": self.modelo,
            "messages": self._mensagens(p.mensagens),
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": p.tarefa.replace(".", "_"), "schema": p.json_schema, "strict": True},
            },
            "max_tokens": p.max_tokens,
            "temperature": p.temperatura,
            "seed": p.seed,
            "stream": True,
            "stream_options": {"include_usage": True},
        } | self.extras_corpo
        t0 = time.monotonic()
        partes: list[str] = []
        modelo = None
        tokens_entrada = tokens_saida = None
        fim = None
        for pedaco in self._eventos(corpo, p.timeout_s):
            modelo = pedaco.get("model") or modelo
            for escolha in pedaco.get("choices") or []:
                conteudo = (escolha.get("delta") or {}).get("content")
                if conteudo:
                    partes.append(conteudo)
                fim = escolha.get("finish_reason") or fim
            uso = pedaco.get("usage") or {}
            tempos = pedaco.get("timings") or {}
            tokens_entrada = uso.get("prompt_tokens", tempos.get("prompt_n", tokens_entrada))
            tokens_saida = uso.get("completion_tokens", tempos.get("predicted_n", tokens_saida))
        if fim == "length":
            log.warning("saída do LLM cortada por max_tokens", extra={"tarefa": p.tarefa, "max_tokens": p.max_tokens})
        return RespostaBruta(
            texto="".join(partes),
            modelo=modelo or self.modelo or "desconhecido",
            modelo_sha256=self.modelo_sha256,
            tokens_entrada=tokens_entrada,
            tokens_saida=tokens_saida,
            duracao_ms=int((time.monotonic() - t0) * 1000),
        )

    def gerar_texto_stream(self, p: PedidoTexto) -> Iterator[str]:
        corpo = {
            "model": self.modelo,
            "messages": self._mensagens(p.mensagens),
            "max_tokens": p.max_tokens,
            "stream": True,
        } | self.extras_corpo
        for pedaco in self._eventos(corpo, p.timeout_s):
            for escolha in pedaco.get("choices") or []:
                conteudo = (escolha.get("delta") or {}).get("content")
                if conteudo:
                    yield conteudo


class AdaptadorLocal(ClienteChat):
    nome: ClassVar[str] = "local"
    extras_corpo: ClassVar[dict[str, Any]] = {"cache_prompt": True}

    def __init__(self, url: str, *, modelo: str | None = None, modelo_sha256: str | None = None, **kw) -> None:
        super().__init__(url, modelo=modelo, modelo_sha256=modelo_sha256, **kw)

    def saude(self) -> Saude:
        try:
            r = self._cliente.get(f"{self.url}/health", timeout=self.conexao_s)
            if r.status_code == 503:
                return Saude(False, "modelo carregando (HTTP 503)")
            if r.status_code != 200:
                return Saude(False, f"/health respondeu HTTP {r.status_code}")
            if self.modelo is None:
                return Saude(True)
            m = self._cliente.get(f"{self.url}/v1/models", timeout=self.conexao_s)
            if m.status_code != 200:
                return Saude(False, f"/v1/models respondeu HTTP {m.status_code}")
            ids = [str(d.get("id")) for d in (m.json().get("data") or []) if isinstance(d, dict)]
        except (httpx.ConnectError, httpx.ConnectTimeout):
            return Saude(False, "conexão recusada")
        except httpx.HTTPError as erro:
            return Saude(False, f"falha de comunicação ({type(erro).__name__})")
        except ValueError:
            return Saude(False, "/v1/models não devolveu JSON")
        if not any(i == self.modelo or PurePosixPath(i).name == self.modelo for i in ids):
            return Saude(False, f"modelo carregado {ids} difere do esperado {self.modelo!r}")
        return Saude(True)
