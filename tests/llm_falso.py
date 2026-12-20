"""Servidor falso do `llama-server` (stdlib `http.server` numa thread; plano 002 §10).

- `POST /v1/chat/completions`: valida que o corpo traz `response_format.json_schema` (com `name`,
  `schema` e `strict`) quando `exigir_json_schema`; responde em streaming SSE no formato OpenAI
  (chunked) ou em JSON único com `stream: false`;
- simula atraso antes do cabeçalho e entre pedaços, HTTP de erro e conta requisições simultâneas;
- registra quando o cliente fecha a conexão no meio da resposta;
- `GET /health` e `GET /v1/models`;
- 007: `POST /v1/embeddings` (formato OpenAI, dimensão configurável em `dimensao_embedding`, vetor determinístico por
  texto) e chave opcional (`chave`: sem `Authorization: Bearer <chave>` → 401 em tudo).

Conexão recusada: use `porta_livre()` sem servidor escutando.
"""

from __future__ import annotations

import json
import socket
import threading
import time
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


@dataclass
class RespostaLLM:
    texto: str = "{}"
    status: int = 200
    atraso_inicial_s: float = 0.0
    atraso_por_pedaco_s: float = 0.0
    pedacos: int = 4
    tokens_entrada: int = 120
    tokens_saida: int = 30
    # 007 (revisão de segurança): texto do corpo de erro (para provar que não vaza), erro no meio do streaming,
    # corpo de erro grande e lento, gotejamento sem `\n` e linha SSE gigante
    detalhe_erro: str = "erro simulado"
    erro_no_meio: bool = False
    erro_grande_bytes: int = 0
    gotejar_s: float = 0.0
    linha_gigante_bytes: int = 0
    retry_after: str | None = None  # cabeçalho `Retry-After` da resposta de erro (ex.: 429 do gateway)
    # linhas `data:` cruas, no lugar dos pedaços gerados de `texto` (protocolo fora do formato, resposta gigante)
    eventos_brutos: list[str] | None = None


@dataclass
class Registro:
    corpos: list[dict[str, Any]] = field(default_factory=list)
    cabecalhos: list[dict[str, str]] = field(default_factory=list)
    ativas: int = 0
    max_simultaneas: int = 0
    fechadas_pelo_cliente: int = 0
    concluidas: int = 0


def _vetor(texto: str, dimensao: int) -> list[float]:
    """Vetor determinístico: cada palavra soma 1 numa dimensão (hash). Textos com palavras em comum ficam próximos."""
    import hashlib

    v = [0.0] * dimensao
    for palavra in str(texto).lower().split():
        v[int.from_bytes(hashlib.sha256(palavra.encode()).digest()[:4], "big") % dimensao] += 1.0
    if not any(v):
        v[0] = 1.0
    return v


def porta_livre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class LlmFalso:
    def __init__(self, modelo: str = "modelo-teste.gguf", *, exigir_json_schema: bool = True) -> None:
        self.modelo = modelo
        self.exigir_json_schema = exigir_json_schema
        self.respostas: list[RespostaLLM] = []
        self.saude_status = 200
        self.dimensao_embedding = 1024
        self.embeddings_status = 200
        self.chave: str | None = None
        self.modelos_corpo: bytes | None = None  # corpo cru de `GET /v1/models` (None = lista com `modelo`)
        self.reg = Registro()
        self._trava = threading.Lock()
        falso = self

        class Manipulador(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):  # silencioso
                pass

            def _json(self, status: int, dados: Any, cabecalhos: dict[str, str] | None = None) -> None:
                corpo = json.dumps(dados).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                for nome, valor in (cabecalhos or {}).items():
                    self.send_header(nome, valor)
                self.send_header("Content-Length", str(len(corpo)))
                self.end_headers()
                self.wfile.write(corpo)

            def _autorizado(self) -> bool:
                if falso.chave is None or self.headers.get("Authorization") == f"Bearer {falso.chave}":
                    return True
                self._json(401, {"error": {"message": "chave inválida"}})
                return False

            def do_GET(self):
                with falso._trava:
                    falso.reg.cabecalhos.append(dict(self.headers.items()))
                if not self._autorizado():
                    return
                if self.path == "/health":
                    ok = falso.saude_status == 200
                    self._json(falso.saude_status, {"status": "ok" if ok else "loading model"})
                elif self.path == "/v1/models" and falso.modelos_corpo is not None:
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(falso.modelos_corpo)))
                    self.end_headers()
                    self.wfile.write(falso.modelos_corpo)
                elif self.path == "/v1/models":
                    self._json(200, {"object": "list", "data": [{"id": f"/modelos/{falso.modelo}"}]})
                else:
                    self._json(404, {"error": "nao encontrado"})

            def do_POST(self):
                tamanho = int(self.headers.get("Content-Length") or 0)
                bruto = self.rfile.read(tamanho)
                try:
                    corpo = json.loads(bruto)
                except ValueError:
                    self._json(400, {"error": {"message": "corpo não é JSON"}})
                    return
                if not self._autorizado():
                    return
                if self.path == "/v1/embeddings":
                    with falso._trava:
                        falso.reg.corpos.append(corpo)
                    self._embeddings(corpo)
                    return
                with falso._trava:
                    falso.reg.corpos.append(corpo)
                    falso.reg.cabecalhos.append(dict(self.headers.items()))
                    falso.reg.ativas += 1
                    falso.reg.max_simultaneas = max(falso.reg.max_simultaneas, falso.reg.ativas)
                    resp = falso.respostas.pop(0) if len(falso.respostas) > 1 else (falso.respostas or [None])[0]
                self._ativa = True
                try:
                    self._completar(corpo, resp or RespostaLLM())
                except (BrokenPipeError, ConnectionResetError):
                    with falso._trava:
                        falso.reg.fechadas_pelo_cliente += 1
                    self.close_connection = True
                finally:
                    self._encerrar()

            def _embeddings(self, corpo: dict[str, Any]) -> None:
                if falso.embeddings_status != 200:
                    self._json(falso.embeddings_status, {"error": {"message": "erro simulado"}})
                    return
                entradas = corpo.get("input")
                entradas = [entradas] if isinstance(entradas, str) else list(entradas or [])
                dados = [
                    {"object": "embedding", "index": i, "embedding": _vetor(texto, falso.dimensao_embedding)}
                    for i, texto in reversed(list(enumerate(entradas)))  # fora de ordem: o cliente ordena por index
                ]
                self._json(200, {"object": "list", "model": corpo.get("model"), "data": dados})

            def _fim_chunked(self) -> None:
                self.wfile.write(b"0\r\n\r\n")
                self.wfile.flush()

            def _erro_grande(self, resp: RespostaLLM) -> None:
                """Corpo de erro enorme: 2 KB na hora e o resto devagar (quem lê tudo fica preso)."""
                self.send_response(resp.status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(resp.erro_grande_bytes))
                self.end_headers()
                enviado = 0
                primeiro = (resp.detalhe_erro.encode() * 2048)[:2048]
                self.wfile.write(primeiro)
                self.wfile.flush()
                enviado += len(primeiro)
                while enviado < resp.erro_grande_bytes:
                    time.sleep(0.2)
                    self.wfile.write(b"x" * 1024)
                    self.wfile.flush()
                    enviado += 1024

            def _sem_quebra(self, resp: RespostaLLM) -> None:
                """Linha SSE sem `\n`: gigante de uma vez ou gotejando um byte por vez (até o cliente fechar)."""
                if resp.linha_gigante_bytes:
                    self._pedaco(b"data: " + b"a" * resp.linha_gigante_bytes)
                    time.sleep(5)
                    return
                self._pedaco(b"data: ")
                fim = time.monotonic() + 30
                while time.monotonic() < fim:
                    time.sleep(resp.gotejar_s)
                    self._pedaco(b"a")

            def _encerrar(self, concluida: bool = False) -> None:
                # Chamado antes do `[DONE]`: o cliente pode mandar o próximo pedido logo em seguida.
                with falso._trava:
                    if self._ativa:
                        self._ativa = False
                        falso.reg.ativas -= 1
                        falso.reg.concluidas += concluida

            def _completar(self, corpo: dict[str, Any], resp: RespostaLLM) -> None:
                if self.path != "/v1/chat/completions":
                    self._json(404, {"error": "nao encontrado"})
                    return
                if falso.exigir_json_schema:
                    rf = corpo.get("response_format") or {}
                    js = rf.get("json_schema") or {}
                    if rf.get("type") != "json_schema" or not isinstance(js.get("schema"), dict) or not js.get("name"):
                        self._json(400, {"error": {"message": "response_format.json_schema ausente"}})
                        return
                if resp.atraso_inicial_s:
                    time.sleep(resp.atraso_inicial_s)
                if resp.status != 200:
                    if resp.erro_grande_bytes:
                        self._erro_grande(resp)
                        return
                    extra = {"Retry-After": resp.retry_after} if resp.retry_after else None
                    self._json(resp.status, {"error": {"code": resp.status, "message": resp.detalhe_erro}}, extra)
                    return
                if not corpo.get("stream"):
                    self._json(
                        200,
                        {
                            "model": falso.modelo,
                            "choices": [{"index": 0, "message": {"role": "assistant", "content": resp.texto}}],
                            "usage": {"prompt_tokens": resp.tokens_entrada, "completion_tokens": resp.tokens_saida},
                        },
                    )
                    return
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Transfer-Encoding", "chunked")
                self.end_headers()
                if resp.gotejar_s or resp.linha_gigante_bytes:
                    self._sem_quebra(resp)
                    return
                if resp.eventos_brutos is not None:
                    for dado in resp.eventos_brutos:
                        self._pedaco(b"data: " + dado.encode() + b"\n\n")
                    self._encerrar(concluida=True)
                    self._pedaco(b"data: [DONE]\n\n")
                    self._pedaco(b"")
                    return
                n = max(1, resp.pedacos)
                passo = max(1, -(-len(resp.texto) // n))
                partes = [resp.texto[i : i + passo] for i in range(0, len(resp.texto), passo)] or [""]
                for i, parte in enumerate(partes):
                    if resp.atraso_por_pedaco_s:
                        time.sleep(resp.atraso_por_pedaco_s)
                    if resp.erro_no_meio and i == 1:
                        self._evento({"error": {"message": resp.detalhe_erro, "type": "internal_error"}})
                        self._fim_chunked()
                        return
                    self._evento(
                        {
                            "object": "chat.completion.chunk",
                            "model": falso.modelo,
                            "choices": [{"index": 0, "delta": {"content": parte}, "finish_reason": None}],
                        }
                    )
                self._evento(
                    {
                        "object": "chat.completion.chunk",
                        "model": falso.modelo,
                        "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
                    }
                )
                self._evento(
                    {
                        "object": "chat.completion.chunk",
                        "model": falso.modelo,
                        "choices": [],
                        "usage": {"prompt_tokens": resp.tokens_entrada, "completion_tokens": resp.tokens_saida},
                    }
                )
                self._encerrar(concluida=True)
                self._pedaco(b"data: [DONE]\n\n")
                self._pedaco(b"")

            def _evento(self, dados: dict[str, Any]) -> None:
                self._pedaco(b"data: " + json.dumps(dados, ensure_ascii=False).encode() + b"\n\n")

            def _pedaco(self, dados: bytes) -> None:
                self.wfile.write(f"{len(dados):x}\r\n".encode() + dados + b"\r\n")
                self.wfile.flush()

        self._servidor = ThreadingHTTPServer(("127.0.0.1", 0), Manipulador)
        self._servidor.daemon_threads = True
        self.url = f"http://127.0.0.1:{self._servidor.server_address[1]}"
        self._thread = threading.Thread(target=self._servidor.serve_forever, daemon=True)
        self._thread.start()

    def responder(self, *respostas: RespostaLLM) -> None:
        """Fila de respostas; a última se repete."""
        with self._trava:
            self.respostas = list(respostas)

    def esperar(self, condicao, limite_s: float = 3.0) -> bool:
        fim = time.monotonic() + limite_s
        while time.monotonic() < fim:
            with self._trava:
                if condicao(self.reg):
                    return True
            time.sleep(0.02)
        return False

    def parar(self) -> None:
        self._servidor.shutdown()
        self._servidor.server_close()
