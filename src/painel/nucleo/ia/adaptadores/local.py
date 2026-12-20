"""Adaptador `local`: servidor de LLM pela API compatível com OpenAI (ADR-15).

- `POST /v1/chat/completions` com `response_format: {type: json_schema, json_schema: {name, schema,
  strict: true}}` (o servidor converte o schema em gramática) e `max_tokens`;
- `stream: true` internamente: a resposta chega aos pedaços e, quando o `timeout_s` estoura, a
  conexão é fechada, o que libera o slot do servidor (risco R7);
- conexão recusada → `IAIndisponivel`; estouro de tempo → `IATimeout`;
- verificação de saúde: caminho configurável (`/health` do llama-server por padrão; vazio = só `/v1/models`) e
  `/v1/models` (modelo carregado = o esperado).

Servidor (`servidor`, 007): `llama` (llama-server: `cache_prompt`, o padrão) ou `openai` (gateway compatível, ex.:
LiteLLM na frente de vLLM: sem `cache_prompt`; HTTP 429 do gateway → `IAOcupada`, com o `Retry-After` em `espera_s`).
Opcionais por configuração: chave (`Authorization: Bearer`), contexto TLS com o arquivo de CA (a verificação nunca é
desligada), corpo extra (ex.: `chat_template_kwargs`) e `simultaneas` (teto de pedidos em curso deste cliente; cheio
por mais que o prazo do pedido → `IAOcupada`). Um bloco `<think>…</think>` antes da saída é descartado (modelos com
raciocínio).

Streaming cancelável (007): `gerar_estruturado_stream` devolve um `FluxoBruto`. A conexão desse fluxo é sempre nova
(cliente sem keep-alive) e o socket é capturado pelo `trace` do httpcore; `FluxoBruto.fechar()`, de outra thread,
faz `shutdown` dele: o `recv` bloqueado acorda na hora e o servidor vê a conexão fechada.

Não publica eventos: `ia.indisponivel`/`ia.normalizada` são do laço da fila.
"""

from __future__ import annotations

import json
import logging
import re
import socket
import ssl
import threading
import time
from collections.abc import Iterable, Iterator
from functools import partial
from pathlib import PurePosixPath
from typing import Any, ClassVar, Literal

import httpx
from pydantic import SecretStr

from painel.nucleo import logs
from painel.nucleo.config import ConfiguracaoInvalida
from painel.nucleo.ia.configuracao import CAMPOS_RESERVADOS_CORPO, validar_corpo_extra
from painel.nucleo.ia.tipos import (
    FluxoBruto,
    IAErro,
    IAIndisponivel,
    IAOcupada,
    IATimeout,
    PedidoEstruturado,
    PedidoTexto,
    RespostaBruta,
    Saude,
)

log = logging.getLogger(__name__)

CONEXAO_S = 5.0
_RACIOCINIO = re.compile(r"^\s*<think>.*?</think>\s*", re.DOTALL)
_ABRE, _FECHA = "<think>", "</think>"
_SEGUNDOS = re.compile(r"[0-9]{1,6}")
# Campos do pedido que o corpo extra nunca troca (a lista de permitidos `CAMPOS_CORPO_EXTRA` já os exclui).
CAMPOS_RESERVADOS = CAMPOS_RESERVADOS_CORPO
ERRO_CORPO_MAX = 1024  # bytes lidos do corpo de uma resposta de erro (o resto é descartado sem ler)
LINHA_MAX = 256 * 1024  # bytes de uma linha SSE; acima disso o servidor está fora do protocolo
RESPOSTA_MAX = 4 * 1024 * 1024  # bytes de uma resposta em streaming inteira; acima disso, `IAErro`
MODELOS_MAX = 256 * 1024  # bytes lidos de `GET /v1/models`
MODELOS_MOSTRADOS = 5  # ids de modelo mostrados quando o esperado não está na lista
ESPERA_MAX_S = 900  # teto do `Retry-After` aceito (segundos)
MENSAGEM_TLS = (
    "falha na verificação TLS do certificado do servidor (CA interna ausente ou errada? "
    "informe o arquivo da CA em {variavel})"
)


def sem_raciocinio(texto: str) -> str:
    """Tira um bloco `<think>…</think>` do começo da saída (Qwen3 com raciocínio ligado)."""
    return _RACIOCINIO.sub("", texto, count=1)


def filtrar_raciocinio(pedacos: Iterable[str]) -> Iterator[str]:
    """Versão em streaming de `sem_raciocinio`: segura o começo enquanto ele pode ser `<think>`."""
    buf = ""
    decidido = False
    for pedaco in pedacos:
        if decidido:
            yield pedaco
            continue
        buf += pedaco
        inicio = buf.lstrip()
        if not inicio:
            continue
        if inicio.startswith(_ABRE):
            fim = inicio.find(_FECHA)
            if fim < 0:
                continue
            decidido = True
            resto = inicio[fim + len(_FECHA) :].lstrip()
            if resto:
                yield resto
        elif _ABRE.startswith(inicio):
            continue  # ainda pode ser o começo da tag
        else:
            decidido = True
            yield buf
    if not decidido and buf.strip() and not buf.lstrip().startswith(_ABRE):
        yield buf


def falha_tls(erro: BaseException) -> bool:
    """O erro de conexão veio da verificação do certificado (CA ausente/errada)?"""
    atual: BaseException | None = erro
    vistos = 0
    while atual is not None and vistos < 10:
        if isinstance(atual, ssl.SSLError):
            return True
        atual = atual.__cause__ or atual.__context__
        vistos += 1
    return False


def espera_sugerida(valor: str | None) -> float | None:
    """`Retry-After` em segundos (a forma com data HTTP é ignorada), limitado a 1..`ESPERA_MAX_S`. Só dígitos ASCII,
    no máximo 6 (nada de "²", sinal, expoente ou número gigante)."""
    if not valor or not _SEGUNDOS.fullmatch(valor.strip()):
        return None
    return float(min(max(int(valor.strip()), 1), ESPERA_MAX_S))


def _normalizar(pedaco: dict[str, Any]) -> dict[str, Any]:
    """Pedaço SSE só com o que o cliente usa, nos tipos esperados (escolha, delta, uso fora do formato: ignorados)."""
    escolhas = pedaco.get("choices")
    limpas = []
    for e in escolhas if isinstance(escolhas, list) else []:
        if not isinstance(e, dict):
            continue
        delta = e.get("delta") if isinstance(e.get("delta"), dict) else {}
        conteudo = delta.get("content")
        fim = e.get("finish_reason")
        limpas.append({"delta": {"content": conteudo if isinstance(conteudo, str) else None},
                       "finish_reason": fim if isinstance(fim, str) else None})  # fmt: skip
    modelo, uso, tempos = pedaco.get("model"), pedaco.get("usage"), pedaco.get("timings")
    return {
        "model": modelo if isinstance(modelo, str) else None,
        "choices": limpas,
        "usage": uso if isinstance(uso, dict) else {},
        "timings": tempos if isinstance(tempos, dict) else {},
    }


def _cortar(sock: socket.socket) -> None:
    # `socket.socket.shutdown` direto no descritor (também num SSLSocket): acorda o `recv` de outra thread.
    socket.socket.shutdown(sock, socket.SHUT_RDWR)


def _linhas(r: httpx.Response, prazo: float, timeout_s: float, nome: str, fluxo: FluxoBruto | None) -> Iterator[str]:
    """Linhas do corpo SSE, com o prazo total conferido a cada pedaço recebido (um servidor que goteja sem `\n` não
    segura a geração além de `timeout_s`), teto de `LINHA_MAX` bytes por linha e de `RESPOSTA_MAX` no total."""
    resto = b""
    total = 0
    for bloco in r.iter_bytes():
        total += len(bloco)
        if total > RESPOSTA_MAX:
            raise IAErro(f"{nome}: resposta passou de {RESPOSTA_MAX} bytes")
        if fluxo is not None and fluxo.fechado:
            return
        if time.monotonic() > prazo:
            raise IATimeout(f"{nome}: geração passou de {timeout_s} s; conexão fechada")
        resto += bloco
        *completas, resto = resto.split(b"\n")
        for linha in completas:
            yield linha.rstrip(b"\r").decode("utf-8", "replace")
        if len(resto) > LINHA_MAX:
            raise IAErro(f"{nome}: linha SSE passou de {LINHA_MAX} bytes")
    if resto:
        yield resto.rstrip(b"\r").decode("utf-8", "replace")


class ClienteChat:
    """Cliente de `/v1/chat/completions` com streaming SSE e prazo total por pedido."""

    nome: ClassVar[str]
    extras_corpo: ClassVar[dict[str, Any]] = {}
    variavel_ca: ClassVar[str] = "PAINEL_LLM_CA_ARQUIVO"

    def __init__(
        self,
        url: str,
        *,
        modelo: str | None,
        modelo_sha256: str | None,
        cabecalhos: dict[str, str] | None = None,
        usar_proxy_do_ambiente: bool = False,
        conexao_s: float = CONEXAO_S,
        tls: ssl.SSLContext | None = None,
        corpo_extra: dict[str, Any] | None = None,
        revisao: str | None = None,
        detalhar_erros: bool = True,
        variavel_ca: str | None = None,
        simultaneas: int | None = None,
    ) -> None:
        try:
            validar_corpo_extra(dict(corpo_extra or {}), "corpo extra do LLM")
        except ValueError as erro:
            raise ConfiguracaoInvalida(str(erro)) from None
        self.url = url.rstrip("/")
        # False (chatbot, 007): o corpo de erro do servidor nunca vai para mensagem, log ou banco (só status e tipo)
        self.detalhar_erros = detalhar_erros
        if variavel_ca:
            self.variavel_ca = variavel_ca  # type: ignore[misc]  # atributo de instância sobrepõe o da classe
        self.modelo = modelo
        self.modelo_sha256 = modelo_sha256
        self.revisao = revisao or None
        self.conexao_s = conexao_s
        self.corpo_extra = dict(corpo_extra or {})
        self._status_ocupado: frozenset[int] = frozenset()
        # Teto de pedidos em curso deste cliente (lote: chave do gateway com limite de simultâneas); None = sem teto
        self.simultaneas = simultaneas
        self._vagas = threading.BoundedSemaphore(simultaneas) if simultaneas else None
        # `tls`: contexto com a CA configurada; None = verificação padrão do sistema. Nunca `verify=False`.
        verificar: ssl.SSLContext | bool = tls if tls is not None else True
        comuns: dict[str, Any] = {"headers": cabecalhos or {}, "follow_redirects": False,
                                  "trust_env": usar_proxy_do_ambiente, "verify": verificar}  # fmt: skip
        self._cliente = httpx.Client(**comuns)
        # Fluxos canceláveis: conexão nova a cada pedido (o socket é capturado no `connect`; sem reaproveitar).
        self._cliente_fluxo = httpx.Client(**comuns, limits=httpx.Limits(max_keepalive_connections=0))

    def fechar(self) -> None:
        self._cliente.close()
        self._cliente_fluxo.close()

    # ---- streaming ---------------------------------------------------------------------------

    def _mensagens(self, mensagens) -> list[dict[str, str]]:
        return [{"role": m.papel, "content": m.conteudo} for m in mensagens]

    def _eventos(
        self, corpo: dict[str, Any], timeout_s: float, fluxo: FluxoBruto | None = None
    ) -> Iterator[dict[str, Any]]:
        """Pedaços SSE já decodificados, com no máximo `simultaneas` pedidos em curso (a vaga é devolvida ao sair)."""
        if self._vagas is None:
            yield from self._eventos_conexao(corpo, timeout_s, fluxo)
            return
        # Espera curta pela vaga (no máximo `conexao_s`), descontada do prazo da geração: quem não consegue vaga
        # é adiado (`IAOcupada`) sem segurar o trabalho pelo prazo inteiro.
        t0 = time.monotonic()
        if not self._vagas.acquire(timeout=min(self.conexao_s, timeout_s)):
            raise IAOcupada(f"{self.nome}: {self.simultaneas} chamada(s) simultânea(s) ao serviço de LLM em curso",
                            origem="teto_local")  # fmt: skip
        try:
            restante = timeout_s - (time.monotonic() - t0)
            if restante <= 0:
                raise IATimeout(f"{self.nome}: prazo de {timeout_s} s esgotado esperando vaga")
            yield from self._eventos_conexao(corpo, restante, fluxo)
        finally:
            self._vagas.release()

    def _eventos_conexao(
        self, corpo: dict[str, Any], timeout_s: float, fluxo: FluxoBruto | None = None
    ) -> Iterator[dict[str, Any]]:
        """Pedaços SSE já decodificados. Ao sair (erro, prazo, fim ou fluxo fechado), a conexão é fechada."""
        prazo = time.monotonic() + timeout_s
        tempo = httpx.Timeout(timeout_s, connect=min(self.conexao_s, timeout_s))
        cliente = self._cliente if fluxo is None else self._cliente_fluxo
        extensoes: dict[str, Any] = {}
        if fluxo is not None:

            def rastrear(evento: str, info: dict[str, Any]) -> None:
                if evento.endswith((".connect_tcp.complete", ".start_tls.complete")):
                    rede = info.get("return_value")
                    sock = rede.get_extra_info("socket") if rede is not None else None
                    if sock is not None:
                        fluxo.ao_fechar(partial(_cortar, sock))

            extensoes["trace"] = rastrear
        try:
            with cliente.stream(
                "POST", f"{self.url}/v1/chat/completions", json=corpo, timeout=tempo, extensions=extensoes
            ) as r:
                if r.status_code == 503:
                    raise IAIndisponivel(f"{self.nome}: serviço de LLM respondeu HTTP 503 (modelo carregando?)")
                if r.status_code in self._status_ocupado:
                    log.warning("serviço de LLM ocupado (limite de requisições)", extra={"status": r.status_code})
                    raise IAOcupada(
                        f"{self.nome}: serviço de LLM ocupado (HTTP {r.status_code}); tente em instantes",
                        espera_s=espera_sugerida(r.headers.get("retry-after")),
                        origem="http_429",
                    )
                if r.status_code >= 400:
                    raise self._erro_http(r)
                for linha in _linhas(r, prazo, timeout_s, self.nome, fluxo):
                    if fluxo is not None and fluxo.fechado:
                        return  # o `FluxoBruto` transforma em `IACancelada`
                    if not linha.startswith("data:"):
                        continue  # linha vazia, comentário ou `event:`
                    dado = linha[5:].strip()
                    if dado == "[DONE]":
                        return
                    try:
                        pedaco = json.loads(dado)
                    except ValueError:
                        raise IAErro(f"{self.nome}: pedaço SSE não é JSON") from None
                    if not isinstance(pedaco, dict):
                        raise IAErro(f"{self.nome}: pedaço SSE não é um objeto JSON")
                    if pedaco.get("error"):
                        if not self.detalhar_erros:
                            raise IAErro(f"{self.nome}: erro do servidor no meio da resposta")
                        raise IAErro(f"{self.nome}: erro do servidor: {logs.higienizar(str(pedaco['error']))[:200]}")
                    yield _normalizar(pedaco)
                if time.monotonic() > prazo:
                    raise IATimeout(f"{self.nome}: geração passou de {timeout_s} s")
        except (httpx.ConnectError, httpx.ConnectTimeout) as erro:
            if falha_tls(erro):
                raise IAIndisponivel(f"{self.nome}: " + MENSAGEM_TLS.format(variavel=self.variavel_ca)) from None
            raise IAIndisponivel(f"{self.nome}: sem conexão com o serviço de LLM ({type(erro).__name__})") from None
        except httpx.TimeoutException as erro:
            raise IATimeout(f"{self.nome}: sem resposta em {timeout_s} s ({type(erro).__name__})") from None
        except httpx.TransportError as erro:
            raise IAIndisponivel(f"{self.nome}: conexão interrompida ({type(erro).__name__})") from None

    def _erro_http(self, r: httpx.Response) -> IAErro:
        """HTTP de erro → `IAErro(status=...)`. Lê no máximo `ERRO_CORPO_MAX` bytes do corpo; sem `detalhar_erros`,
        nada do corpo entra na mensagem."""
        if not self.detalhar_erros:
            return IAErro(f"{self.nome}: serviço de LLM respondeu HTTP {r.status_code}", status=r.status_code)
        lido = bytearray()
        for bloco in r.iter_bytes():
            lido += bloco
            if len(lido) >= ERRO_CORPO_MAX:
                break
        trecho = bytes(lido[:200]).decode("utf-8", "replace")
        return IAErro(f"{self.nome}: HTTP {r.status_code}: {logs.higienizar(trecho)}", status=r.status_code)

    # ---- interface ---------------------------------------------------------------------------

    def _corpo_estruturado(self, p: PedidoEstruturado) -> dict[str, Any]:
        corpo: dict[str, Any] = {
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
        }
        if p.top_p is not None:
            corpo["top_p"] = p.top_p
        if p.prioridade is not None:
            corpo["priority"] = p.prioridade
        return corpo | self.extras_corpo | self.corpo_extra

    def gerar_estruturado(self, p: PedidoEstruturado) -> RespostaBruta:
        corpo = self._corpo_estruturado(p)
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
            texto=sem_raciocinio("".join(partes)),
            modelo=modelo or self.modelo or "desconhecido",
            modelo_sha256=self.modelo_sha256,
            tokens_entrada=tokens_entrada,
            tokens_saida=tokens_saida,
            duracao_ms=int((time.monotonic() - t0) * 1000),
        )

    def gerar_estruturado_stream(self, p: PedidoEstruturado) -> FluxoBruto:
        corpo = self._corpo_estruturado(p)

        def gerar(fluxo: FluxoBruto) -> Iterator[str]:
            t0 = time.monotonic()
            meta: dict[str, Any] = {"modelo": None, "entrada": None, "saida": None, "fim": None}

            def brutos() -> Iterator[str]:
                for pedaco in self._eventos(corpo, p.timeout_s, fluxo):
                    meta["modelo"] = pedaco.get("model") or meta["modelo"]
                    for escolha in pedaco.get("choices") or []:
                        meta["fim"] = escolha.get("finish_reason") or meta["fim"]
                        conteudo = (escolha.get("delta") or {}).get("content")
                        if conteudo:
                            yield conteudo
                    uso = pedaco.get("usage") or {}
                    tempos = pedaco.get("timings") or {}
                    meta["entrada"] = uso.get("prompt_tokens", tempos.get("prompt_n", meta["entrada"]))
                    meta["saida"] = uso.get("completion_tokens", tempos.get("predicted_n", meta["saida"]))

            partes: list[str] = []
            for parte in filtrar_raciocinio(brutos()):
                partes.append(parte)
                yield parte
            if meta["fim"] == "length":
                extra = {"tarefa": p.tarefa, "max_tokens": p.max_tokens}
                log.warning("saída do LLM cortada por max_tokens", extra=extra)
            fluxo.resposta = RespostaBruta(
                texto="".join(partes),
                modelo=meta["modelo"] or self.modelo or "desconhecido",
                modelo_sha256=self.modelo_sha256,
                tokens_entrada=meta["entrada"],
                tokens_saida=meta["saida"],
                duracao_ms=int((time.monotonic() - t0) * 1000),
            )

        return FluxoBruto(gerar)

    def gerar_texto_stream(self, p: PedidoTexto) -> Iterator[str]:
        corpo = (
            {
                "model": self.modelo,
                "messages": self._mensagens(p.mensagens),
                "max_tokens": p.max_tokens,
                "stream": True,
            }
            | self.extras_corpo
            | self.corpo_extra
        )
        for pedaco in self._eventos(corpo, p.timeout_s):
            for escolha in pedaco.get("choices") or []:
                conteudo = (escolha.get("delta") or {}).get("content")
                if conteudo:
                    yield conteudo


Servidor = Literal["llama", "openai"]


class AdaptadorLocal(ClienteChat):
    nome: ClassVar[str] = "local"
    extras_corpo: ClassVar[dict[str, Any]] = {"cache_prompt": True}

    def __init__(
        self,
        url: str,
        *,
        modelo: str | None = None,
        modelo_sha256: str | None = None,
        servidor: Servidor = "llama",
        chave: SecretStr | None = None,
        saude_caminho: str = "/health",
        **kw,
    ) -> None:
        cabecalhos = dict(kw.pop("cabecalhos", None) or {})
        if chave is not None and chave.get_secret_value():
            segredo = chave.get_secret_value()
            logs.registrar_segredo(segredo)
            cabecalhos["Authorization"] = f"Bearer {segredo}"
        super().__init__(url, modelo=modelo, modelo_sha256=modelo_sha256, cabecalhos=cabecalhos, **kw)
        self.servidor = servidor
        self.saude_caminho = saude_caminho
        if servidor == "openai":
            # PRESUMIDO(ti-d007-24-servidor): gateway compatível com OpenAI (LiteLLM + vLLM): sem `cache_prompt`
            # (campo do llama-server) e 429 = limite de requisições do gateway.
            self.extras_corpo = {}  # type: ignore[misc]  # atributo de instância sobrepõe o da classe
            self._status_ocupado = frozenset({429})

    def _get_limitado(self, caminho: str) -> tuple[int, bytes]:
        """GET com leitura de no máximo `MODELOS_MAX` bytes do corpo (o resto é descartado sem ler)."""
        with self._cliente.stream("GET", f"{self.url}{caminho}", timeout=self.conexao_s) as r:
            lido = bytearray()
            if r.status_code == 200:
                for bloco in r.iter_bytes():
                    lido += bloco
                    if len(lido) > MODELOS_MAX:
                        raise ValueError(f"{caminho} passou de {MODELOS_MAX} bytes")
            return r.status_code, bytes(lido)

    def saude(self) -> Saude:
        try:
            if self.saude_caminho:
                status, _ = self._get_limitado(self.saude_caminho)
                if status == 503:
                    return Saude(False, "modelo carregando (HTTP 503)")
                if status in (401, 403):
                    return Saude(False, f"credencial recusada (HTTP {status})")
                if status != 200:
                    return Saude(False, f"{self.saude_caminho} respondeu HTTP {status}")
                if self.modelo is None:
                    return Saude(True)
            status, corpo = self._get_limitado("/v1/models")
            if status in (401, 403):
                return Saude(False, f"credencial recusada (HTTP {status})")
            if status != 200:
                return Saude(False, f"/v1/models respondeu HTTP {status}")
            if self.modelo is None:
                return Saude(True)
            dados = json.loads(corpo)
            lista = dados.get("data") if isinstance(dados, dict) else None
            if not isinstance(lista, list):
                return Saude(False, "/v1/models fora do formato OpenAI")
            ids = [str(d.get("id"))[:100] for d in lista if isinstance(d, dict)]
        except (httpx.ConnectError, httpx.ConnectTimeout) as erro:
            if falha_tls(erro):
                return Saude(False, MENSAGEM_TLS.format(variavel=self.variavel_ca))
            return Saude(False, "conexão recusada")
        except httpx.HTTPError as erro:
            return Saude(False, f"falha de comunicação ({type(erro).__name__})")
        except ValueError as erro:
            if "passou de" in str(erro):
                return Saude(False, str(erro))
            return Saude(False, "/v1/models não devolveu JSON")
        if not any(i == self.modelo or PurePosixPath(i).name == self.modelo for i in ids):
            mostrados = ids[:MODELOS_MOSTRADOS] + (
                [f"+{len(ids) - MODELOS_MOSTRADOS}"] if len(ids) > MODELOS_MOSTRADOS else []
            )
            motivo = f"modelo esperado {self.modelo!r} difere dos carregados ({len(ids)} modelo(s): {mostrados})"
            return Saude(False, motivo)
        return Saude(True)
