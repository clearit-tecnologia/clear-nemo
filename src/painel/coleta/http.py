"""Cliente HTTP educado (spec 001 §6.2, plano ADR-09).

- User-agent fixo `PainelTributarioClearIT/<versão> (+<contato>)` em toda requisição.
- robots.txt (protego, RFC 9309) com cache de 24 h por host: 4xx = liberado; 5xx ou rede =
  falha `robots_indisponivel`; caminho proibido = falha `robots` (nenhuma requisição é feita).
- Reserva de vez por domínio no banco: no máximo 1 requisição a cada 2 s por host, entre fontes,
  anexos, robots, novas tentativas e execuções paralelas.
- 1 tentativa + 3 novas (espera de 2 s, 4 s e 8 s) só em rede, timeout, 5xx e 429.
- Limite de tamanho por resposta; redirecionamentos seguidos um a um, cada salto pelo mesmo caminho.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpx
from protego import Protego

import painel
from painel.coleta.contrato import FalhaColeta
from painel.nucleo.banco import conectar

log = logging.getLogger(__name__)

ESPERAS_S = (2.0, 4.0, 8.0)
CACHE_ROBOTS_S = 24 * 3600
MAX_REDIRECIONAMENTOS = 5
TOKEN_UA = "PainelTributarioClearIT"  # noqa: S105 (token do robots.txt, não é segredo)

_RESERVA_SQL = """
INSERT INTO coleta.dominio_ritmo AS r (dominio, proxima_liberacao)
VALUES (%(d)s, clock_timestamp() + make_interval(secs => %(i)s))
ON CONFLICT (dominio) DO UPDATE
  SET proxima_liberacao = greatest(r.proxima_liberacao, clock_timestamp()) + make_interval(secs => %(i)s)
RETURNING greatest(0, extract(epoch FROM r.proxima_liberacao - make_interval(secs => %(i)s)
                                         - clock_timestamp()))::float8 AS esperar_s
"""


def user_agent(contato: str) -> str:
    return f"{TOKEN_UA}/{painel.__version__} (+{contato})"


@dataclass(frozen=True)
class Resposta:
    url: str
    status: int
    cabecalhos: httpx.Headers
    conteudo: bytes
    tentativas: int

    @property
    def texto(self) -> str:
        return self.conteudo.decode(self.cabecalhos.get_charset() or "utf-8", errors="strict")

    @property
    def tipo_mime(self) -> str | None:
        ct = self.cabecalhos.get("content-type")
        return ct.split(";")[0].strip().lower() if ct else None


class _CacheRobots:
    """Cache de robots.txt por host, compartilhado entre clientes do mesmo processo."""

    def __init__(self) -> None:
        self._dados: dict[str, tuple[float, Protego | None]] = {}
        self._trava = threading.Lock()

    def obter(self, chave: str) -> Protego | bool | None:
        with self._trava:
            item = self._dados.get(chave)
        if item is None or time.monotonic() - item[0] > CACHE_ROBOTS_S:
            return False
        return item[1]

    def guardar(self, chave: str, regras: Protego | None) -> None:
        with self._trava:
            self._dados[chave] = (time.monotonic(), regras)

    def limpar(self) -> None:
        with self._trava:
            self._dados.clear()


CACHE_ROBOTS = _CacheRobots()


class ClienteEducado:
    def __init__(
        self,
        *,
        url_banco: str,
        contato: str,
        intervalo_dominio_s: float = 2.0,
        dormir: Callable[[float], None] = time.sleep,
        esperas_s: tuple[float, ...] = ESPERAS_S,
        transporte: httpx.BaseTransport | None = None,
        timeout_s: float = 30.0,
        tamanho_max_mb: float = 100.0,
        cache_robots: _CacheRobots = CACHE_ROBOTS,
    ) -> None:
        self.ua = user_agent(contato)
        self._url_banco = url_banco
        self._intervalo = intervalo_dominio_s
        self._dormir = dormir
        self._esperas = esperas_s
        self._timeout = timeout_s
        self._tamanho_max = int(tamanho_max_mb * 1024 * 1024)
        self._robots = cache_robots
        self._con = None
        self._cliente = httpx.Client(
            headers={"User-Agent": self.ua},
            follow_redirects=False,
            transport=transporte,
            timeout=httpx.Timeout(timeout_s, connect=min(10.0, timeout_s)),
            trust_env=True,  # HTTPS_PROXY / NO_PROXY / SSL_CERT_FILE (D001-11)
        )
        self.tentativas_max_observadas = 0

    # ---- ciclo de vida ----------------------------------------------------------------------

    def __enter__(self) -> ClienteEducado:
        return self

    def __exit__(self, *_: Any) -> None:
        self.fechar()

    def fechar(self) -> None:
        self._cliente.close()
        if self._con is not None:
            self._con.close()
            self._con = None

    # ---- API --------------------------------------------------------------------------------

    def get(
        self,
        url: str,
        *,
        cabecalhos: dict[str, str] | None = None,
        aceitar: tuple[int, ...] = (200,),
        tamanho_max_mb: float | None = None,
    ) -> Resposta:
        return self._requisitar(
            "GET", url, cabecalhos=cabecalhos, aceitar=aceitar, tamanho_max_mb=tamanho_max_mb
        )

    def post(self, url: str, *, dados: dict[str, str], aceitar: tuple[int, ...] = (200,)) -> Resposta:
        """POST (login do INLABS). Não é repetido: repetir login recusado pode bloquear a conta."""
        return self._requisitar("POST", url, dados=dados, aceitar=aceitar, repetir=False)

    @property
    def cookies(self) -> httpx.Cookies:
        return self._cliente.cookies

    # ---- internos ---------------------------------------------------------------------------

    def _requisitar(
        self,
        metodo: str,
        url: str,
        *,
        cabecalhos: dict[str, str] | None = None,
        dados: dict[str, str] | None = None,
        aceitar: tuple[int, ...] = (200,),
        repetir: bool = True,
        tamanho_max_mb: float | None = None,
    ) -> Resposta:
        atual = url
        for _ in range(MAX_REDIRECIONAMENTOS + 1):
            self._conferir_robots(atual)
            resp = self._com_tentativas(metodo, atual, cabecalhos, dados, repetir, tamanho_max_mb)
            if resp.status in (301, 302, 303, 307, 308) and "location" in resp.cabecalhos:
                destino = urljoin(atual, resp.cabecalhos["location"])
                if metodo == "POST" and resp.status in (301, 302, 303):
                    metodo, dados = "GET", None
                atual = destino
                continue
            if resp.status in aceitar:
                return resp
            raise self._falha_status(resp)
        raise FalhaColeta(
            "http", f"mais de {MAX_REDIRECIONAMENTOS} redirecionamentos a partir de {url}", dominio=_host(url)
        )

    def _falha_status(self, resp: Resposta) -> FalhaColeta:
        host = _host(resp.url)
        if resp.status in (401, 403, 429):
            return FalhaColeta(
                "acesso_negado", f"HTTP {resp.status} em {resp.url}", tentativas=resp.tentativas, dominio=host
            )
        return FalhaColeta(
            "http", f"HTTP {resp.status} em {resp.url}", tentativas=resp.tentativas, dominio=host
        )

    def _com_tentativas(
        self,
        metodo: str,
        url: str,
        cabecalhos: dict[str, str] | None,
        dados: dict[str, str] | None,
        repetir: bool,
        tamanho_max_mb: float | None,
    ) -> Resposta:
        total = 1 + (len(self._esperas) if repetir else 0)
        ultima_falha: FalhaColeta | None = None
        for tentativa in range(1, total + 1):
            self.tentativas_max_observadas = max(self.tentativas_max_observadas, tentativa)
            try:
                resp = self._uma(metodo, url, cabecalhos, dados, tentativa, tamanho_max_mb)
            except FalhaColeta as falha:
                if falha.tipo not in ("rede", "timeout"):
                    raise
                ultima_falha = falha
            else:
                if not (resp.status >= 500 or resp.status == 429):
                    return resp
                ultima_falha = self._falha_status(resp)
                if tentativa == total:
                    return resp
            if tentativa < total:
                espera = self._esperas[tentativa - 1]
                log.warning(
                    "nova tentativa",
                    extra={
                        "url": url,
                        "tentativa": tentativa + 1,
                        "espera_s": espera,
                        "motivo": ultima_falha.tipo if ultima_falha else None,
                    },
                )
                self._dormir(espera)
        assert ultima_falha is not None
        ultima_falha.tentativas = total
        raise ultima_falha

    def _uma(
        self,
        metodo: str,
        url: str,
        cabecalhos: dict[str, str] | None,
        dados: dict[str, str] | None,
        tentativa: int,
        tamanho_max_mb: float | None,
    ) -> Resposta:
        host = _host(url)
        self._aguardar_vez(host)
        limite = int(tamanho_max_mb * 1024 * 1024) if tamanho_max_mb else self._tamanho_max
        try:
            with self._cliente.stream(metodo, url, headers=cabecalhos, data=dados) as r:
                partes, total = [], 0
                for bloco in r.iter_bytes():
                    total += len(bloco)
                    if total > limite:
                        raise FalhaColeta(
                            "tamanho_excedido",
                            f"resposta de {url} passou de {limite} bytes",
                            tentativas=tentativa,
                            dominio=host,
                        )
                    partes.append(bloco)
                return Resposta(str(r.url), r.status_code, r.headers, b"".join(partes), tentativa)
        except httpx.TimeoutException:
            raise FalhaColeta(
                "timeout", f"tempo esgotado em {url}", tentativas=tentativa, dominio=host
            ) from None
        except httpx.TransportError as erro:
            raise FalhaColeta(
                "rede", f"erro de rede em {url}: {type(erro).__name__}", tentativas=tentativa, dominio=host
            ) from None

    def _aguardar_vez(self, host: str) -> None:
        if self._intervalo <= 0:
            return
        if self._con is None:
            self._con = conectar(self._url_banco, autocommit=True)
        esperar = self._con.execute(_RESERVA_SQL, {"d": host, "i": self._intervalo}).fetchone()["esperar_s"]
        if esperar > 0:
            self._dormir(esperar)

    def _conferir_robots(self, url: str) -> None:
        partes = urlsplit(url)
        chave = f"{partes.scheme}://{partes.netloc}"
        regras = self._robots.obter(chave)
        if regras is False:
            regras = self._baixar_robots(chave)
            self._robots.guardar(chave, regras)
        if regras is not None and not regras.can_fetch(url, TOKEN_UA):
            raise FalhaColeta(
                "robots",
                f"robots.txt de {partes.hostname} proíbe {partes.path or '/'}",
                dominio=partes.hostname,
            )

    def _baixar_robots(self, base: str) -> Protego | None:
        url = f"{base}/robots.txt"
        host = _host(url)
        for _ in range(MAX_REDIRECIONAMENTOS + 1):
            try:
                resp = self._com_tentativas("GET", url, None, None, True, 1)
            except FalhaColeta as falha:
                raise FalhaColeta(
                    "robots_indisponivel",
                    f"robots.txt de {host} inacessível ({falha.tipo})",
                    tentativas=falha.tentativas,
                    dominio=host,
                ) from None
            if resp.status in (301, 302, 303, 307, 308) and "location" in resp.cabecalhos:
                url = urljoin(url, resp.cabecalhos["location"])  # RFC 9309: seguir até 5 saltos
                continue
            if resp.status >= 500 or resp.status == 429:
                raise FalhaColeta(
                    "robots_indisponivel",
                    f"robots.txt de {host} respondeu HTTP {resp.status}",
                    tentativas=resp.tentativas,
                    dominio=host,
                )
            if 400 <= resp.status < 500:
                return None  # RFC 9309: robots.txt ausente = liberado
            return Protego.parse(resp.conteudo.decode("utf-8", errors="replace"))
        raise FalhaColeta(
            "robots_indisponivel", f"robots.txt de {host} com redirecionamentos demais", dominio=host
        )


def _host(url: str) -> str:
    return (urlsplit(url).hostname or "").lower()
