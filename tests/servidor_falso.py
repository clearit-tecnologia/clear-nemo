"""Servidor HTTP falso (stdlib) para os testes: nenhum teste acessa portal real.

Registra horário, método, caminho e cabeçalhos de cada requisição e permite trocar a resposta
entre chamadas (lista de respostas por caminho; a última se repete).
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit


@dataclass
class RespostaFalsa:
    status: int = 200
    corpo: bytes | str = b""
    cabecalhos: dict[str, str] = field(default_factory=dict)
    atraso_s: float = 0.0

    def bytes(self) -> bytes:
        return self.corpo.encode("utf-8") if isinstance(self.corpo, str) else self.corpo


@dataclass(frozen=True)
class Requisicao:
    momento: float
    metodo: str
    caminho: str
    cabecalhos: dict[str, str]
    corpo: bytes


class ServidorFalso:
    def __init__(self, host: str = "127.0.0.1") -> None:
        self.host = host
        self.rotas: dict[str, list[RespostaFalsa]] = {}
        self.requisicoes: list[Requisicao] = []
        self._trava = threading.Lock()
        servidor = self

        class Manipulador(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):  # silencioso
                pass

            def _responder(self):
                tamanho = int(self.headers.get("Content-Length") or 0)
                corpo = self.rfile.read(tamanho) if tamanho else b""
                caminho_completo = self.path
                with servidor._trava:
                    servidor.requisicoes.append(
                        Requisicao(
                            time.monotonic(),
                            self.command,
                            caminho_completo,
                            dict(self.headers.items()),
                            corpo,
                        )
                    )
                    caminho = urlsplit(caminho_completo).path
                    fila = servidor.rotas.get(caminho_completo) or servidor.rotas.get(caminho)
                    if fila is None:
                        resp = RespostaFalsa(404, b"nao encontrado")
                    elif len(fila) > 1:
                        resp = fila.pop(0)
                    else:
                        resp = fila[0]
                if resp.atraso_s:
                    time.sleep(resp.atraso_s)
                dados = resp.bytes()
                self.send_response(resp.status)
                cab = {"Content-Type": "text/html; charset=utf-8"} | resp.cabecalhos
                for k, v in cab.items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(dados)))
                self.end_headers()
                self.wfile.write(dados)

            do_GET = _responder
            do_POST = _responder

        self._http = ThreadingHTTPServer((host, 0), Manipulador)
        self.porta = self._http.server_address[1]
        self._thread = threading.Thread(target=self._http.serve_forever, daemon=True)
        self._thread.start()

    @property
    def base(self) -> str:
        return f"http://{self.host}:{self.porta}"

    def url(self, caminho: str) -> str:
        return self.base + caminho

    def definir(self, caminho: str, *respostas: RespostaFalsa | str | bytes) -> None:
        convertidas = [r if isinstance(r, RespostaFalsa) else RespostaFalsa(200, r) for r in respostas]
        with self._trava:
            self.rotas[caminho] = convertidas

    def caminhos(self) -> list[str]:
        with self._trava:
            return [r.caminho for r in self.requisicoes]

    def parar(self) -> None:
        self._http.shutdown()
        self._http.server_close()
