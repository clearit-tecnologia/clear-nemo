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

import ipaddress
import logging
import re
import socket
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
CACHE_ROBOTS_RESERVA_S = 3600
MAX_REDIRECIONAMENTOS = 5
DOMINIOS_PROIBIDOS = frozenset({"in.gov.br", "www.in.gov.br"})  # bloqueia robôs; o DOU vem pelo INLABS
RETRY_AFTER_MAX_S = 60  # 429 com Retry-After maior: não espera; vira falha `limite_taxa` (D001-17)
ROBOTS_BLOQUEIO_APOS = "24 hours"  # robots.txt falhando (5xx/rede) por mais tempo vira bloqueio (D001-17)
TOKEN_UA = "PainelTributarioClearIT"  # noqa: S105 (token do robots.txt, não é segredo)

_RESERVA_SQL = """
INSERT INTO coleta.dominio_ritmo AS r (dominio, proxima_liberacao)
VALUES (%(d)s, clock_timestamp() + make_interval(secs => %(i)s))
ON CONFLICT (dominio) DO UPDATE
  SET proxima_liberacao = greatest(r.proxima_liberacao, clock_timestamp()) + make_interval(secs => %(i)s)
RETURNING greatest(0, extract(epoch FROM r.proxima_liberacao - make_interval(secs => %(i)s)
                                         - clock_timestamp()))::float8 AS esperar_s
"""


# Segmento exato de caminho (revisão: "/acesso-a-informacao", "/cas/" e "/noticias/entrar-em-vigor" não são login)
_LOGIN = re.compile(r"(?i)/(login|logon|signin|sign-in|entrar|autenticacao|auth|sso)(/|\.php|\.aspx?|$)")
# Marcadores fortes de página de desafio (revisão: "captcha"/"g-recaptcha" aparecem em formulários do gov.br)
_DESAFIO = re.compile(
    rb"(?i)(cf-challenge|challenge-platform|cf-turnstile|h-captcha|hcaptcha\.com/1/api|"
    rb"acesso negado|access denied|request blocked|just a moment|verifique se voc\xc3\xaa \xc3\xa9 humano|"
    rb"are you a robot|n\xc3\xa3o sou um rob\xc3\xb4|attention required)"
)
DESAFIO_MAX_TEXTO = 5000  # página de desafio é curta; página real com o seletor quebrado, não


def _texto_visivel(conteudo: bytes, max_bytes: int) -> str:
    texto = conteudo[:max_bytes].decode("utf-8", errors="replace")
    texto = re.sub(r"<script.*?</script>|<style.*?</style>", " ", texto, flags=re.S | re.I)
    texto = re.sub(r"<[^>]+>", " ", texto)
    return " ".join(texto.split())


def trecho_de(conteudo: bytes, limite: int = 300) -> str:
    """Pedaço curto e legível de uma resposta (para o evento de bloqueio)."""
    return _texto_visivel(conteudo, 4000)[:limite]


def parece_desafio(conteudo: bytes) -> bool:
    """Página de desafio, captcha ou "acesso negado" servida com HTTP 200 (bloqueio disfarçado)."""
    if not _DESAFIO.search(conteudo[:200_000]):
        return False
    return len(_texto_visivel(conteudo, 200_000)) <= DESAFIO_MAX_TEXTO


def falha_desafio(url: str, conteudo: bytes) -> FalhaColeta:
    return FalhaColeta(
        "bloqueio_desafio",
        f"página de desafio/captcha em {url}",
        dominio=_host(url),
        bloqueio=True,
        status=200,
        trecho=trecho_de(conteudo),
        url=url,
    )


FORMATOS_UA = ("padrao", "navegador_compativel")


def user_agent(contato: str, formato: str = "padrao") -> str:
    """User-agent identificado (D001-10). `navegador_compativel` só muda o FORMATO para o padrão
    `Mozilla/5.0 (compatible; <robô>; +<contato>)` usado por robôs identificados, para portais cujo firewall recusa
    qualquer cliente fora desse formato (ex.: Planalto, 20/12/2026). A identificação e o contato continuam no
    cabeçalho, o robots.txt continua consultado pelo mesmo token; não há troca de IP, proxy nem navegador."""
    if formato == "navegador_compativel":
        return f"Mozilla/5.0 (compatible; {TOKEN_UA}/{painel.__version__}; +{contato})"
    if formato != "padrao":
        raise ValueError(f"formato de user-agent desconhecido: {formato}")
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
        self._dados: dict[str, tuple[float, Protego | None]] = {}  # chave → (expira_em, regras)
        self._trava = threading.Lock()

    def obter(self, chave: str) -> Protego | bool | None:
        with self._trava:
            item = self._dados.get(chave)
        if item is None or time.monotonic() > item[0]:
            return False
        return item[1]

    def guardar(self, chave: str, regras: Protego | None, ttl_s: float = CACHE_ROBOTS_S) -> None:
        with self._trava:
            self._dados[chave] = (time.monotonic() + ttl_s, regras)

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
        permitir_rede_local: bool = False,
        dominios_proibidos: frozenset[str] = DOMINIOS_PROIBIDOS,
        formato_ua: str = "padrao",
    ) -> None:
        self.ua = user_agent(contato, formato_ua)
        self._rede_local = permitir_rede_local  # só nos testes (servidor falso em 127.0.0.1)
        self._proibidos = frozenset(d.lower() for d in dominios_proibidos)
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
        return self._requisitar("GET", url, cabecalhos=cabecalhos, aceitar=aceitar, tamanho_max_mb=tamanho_max_mb)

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
            self._conferir_destino(atual)
            self._conferir_robots(atual)
            resp = self._com_tentativas(metodo, atual, cabecalhos, dados, repetir, tamanho_max_mb)
            if resp.status in (301, 302, 303, 307, 308) and "location" in resp.cabecalhos:
                destino = urljoin(atual, resp.cabecalhos["location"])
                if (
                    metodo != "POST"
                    and _LOGIN.search(urlsplit(destino).path or "/")
                    and not _LOGIN.search(urlsplit(atual).path or "/")
                ):
                    raise FalhaColeta(
                        "login_exigido",
                        f"{atual} redireciona para página de login",
                        dominio=_host(atual),
                        bloqueio=True,
                        status=resp.status,
                        url=atual,
                    )
                if metodo == "POST" and resp.status in (301, 302, 303):
                    metodo, dados = "GET", None
                elif metodo == "POST" and _origem(destino) != _origem(atual):
                    # 307/308 reenviariam o corpo (ex.: e-mail e senha do INLABS) para outro destino
                    raise FalhaColeta(
                        "http",
                        f"POST em {atual} redirecionado para outra origem; recusado",
                        dominio=_host(atual),
                        status=resp.status,
                        url=atual,
                    )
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
        msg = f"HTTP {resp.status} em {resp.url}"
        if resp.status in (401, 403, 451):
            return FalhaColeta(
                "acesso_negado",
                msg,
                tentativas=resp.tentativas,
                dominio=host,
                bloqueio=True,
                status=resp.status,
                trecho=trecho_de(resp.conteudo),
                url=resp.url,
            )
        if resp.status == 429:
            return FalhaColeta(
                "limite_taxa",
                msg,
                tentativas=resp.tentativas,
                dominio=host,
                status=429,
                trecho=trecho_de(resp.conteudo),
                url=resp.url,
            )
        return FalhaColeta("http", msg, tentativas=resp.tentativas, dominio=host, status=resp.status, url=resp.url)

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
        resp: Resposta | None = None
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
                if ultima_falha is not None and ultima_falha.tipo == "limite_taxa" and resp is not None:
                    pedido = _retry_after(resp.cabecalhos.get("retry-after"))
                    ultima_falha.retry_after_s = pedido
                    if pedido is not None and pedido > RETRY_AFTER_MAX_S:
                        ultima_falha.tentativas = tentativa
                        raise ultima_falha
                    espera = max(espera, pedido or 0)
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
            raise FalhaColeta("timeout", f"tempo esgotado em {url}", tentativas=tentativa, dominio=host) from None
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

    def _conferir_destino(self, url: str) -> None:
        """Todo destino (inicial e cada redirecionamento): só http(s), nunca domínio proibido (in.gov.br,
        usar o INLABS) e nunca rede interna (SSRF: loopback, privada, link-local, metadados de nuvem)."""
        partes = urlsplit(url)
        host = (partes.hostname or "").lower()
        if partes.scheme not in ("http", "https") or not host:
            raise FalhaColeta("http", f"destino inválido: {url}", dominio=host)
        if host in self._proibidos:
            raise FalhaColeta("http", f"domínio proibido {host} (usar o INLABS)", dominio=host, url=url)
        if self._rede_local:
            return
        try:
            enderecos = {i[4][0] for i in socket.getaddrinfo(host, partes.port or 443, proto=socket.IPPROTO_TCP)}
        except socket.gaierror:
            raise FalhaColeta("rede", f"não foi possível resolver {host}", dominio=host) from None
        for endereco in enderecos:
            ip = ipaddress.ip_address(endereco.split("%")[0])
            if not ip.is_global:
                raise FalhaColeta(
                    "http", f"{host} aponta para endereço interno ({ip}); recusado", dominio=host, url=url
                )

    def _banco(self):
        if self._con is None:
            self._con = conectar(self._url_banco, autocommit=True)
        return self._con

    def _conferir_robots(self, url: str) -> None:
        partes = urlsplit(url)
        chave = f"{partes.scheme}://{partes.netloc}"
        regras = self._robots.obter(chave)
        if regras is False:
            regras, de_reserva = self._obter_robots(chave)
            # cópia de reserva fica pouco no cache: o site é reconsultado e o prazo de 24 h é medido de perto
            self._robots.guardar(chave, regras, ttl_s=CACHE_ROBOTS_RESERVA_S if de_reserva else CACHE_ROBOTS_S)
        if regras is not None and not regras.can_fetch(url, TOKEN_UA):
            raise FalhaColeta(
                "robots",
                f"robots.txt de {partes.hostname} proíbe {partes.path or '/'}",
                dominio=partes.hostname,
                bloqueio=True,
                url=url,
            )

    def _obter_robots(self, origem: str) -> tuple[Protego | None, bool]:
        """Baixa o robots.txt; se o site falhar (5xx/rede), usa a última cópia **válida** (D001-17).
        Devolve (regras, veio_da_cópia_de_reserva)."""
        host = _host(origem)
        try:
            conteudo = self._baixar_robots(origem)
        except FalhaColeta as falha:
            if not self._url_banco:
                raise
            copia = (
                self._banco()
                .execute(
                    """INSERT INTO coleta.robots_copia AS r (origem, conteudo, obtido_em, falha_desde, copia_valida)
                   VALUES (%s, NULL, now(), now(), false)
                   ON CONFLICT (origem) DO UPDATE SET falha_desde = coalesce(r.falha_desde, now())
                   RETURNING copia_valida AS existia, conteudo, falha_desde,
                             now() - falha_desde > %s::interval AS vencida""",
                    (origem, ROBOTS_BLOQUEIO_APOS),
                )
                .fetchone()
            )
            if copia["vencida"]:
                raise FalhaColeta(
                    "robots_indisponivel",
                    f"robots.txt de {host} inacessível há mais de 24 h",
                    tentativas=falha.tentativas,
                    dominio=host,
                    bloqueio=True,
                    status=falha.status,
                    url=f"{origem}/robots.txt",
                ) from None
            if copia["existia"]:
                log.warning("robots.txt inacessível; usando a última cópia válida", extra={"origem": origem})
                return (Protego.parse(copia["conteudo"]) if copia["conteudo"] is not None else None), True
            raise FalhaColeta(
                "robots_indisponivel",
                f"robots.txt de {host} inacessível ({falha.tipo}) e sem cópia",
                tentativas=falha.tentativas,
                dominio=host,
                status=falha.status,
            ) from None
        if self._url_banco:
            self._banco().execute(
                """INSERT INTO coleta.robots_copia AS r (origem, conteudo, obtido_em, falha_desde, copia_valida)
                   VALUES (%s, %s, now(), NULL, true)
                   ON CONFLICT (origem) DO UPDATE SET conteudo = excluded.conteudo, obtido_em = now(),
                     falha_desde = NULL, copia_valida = true""",
                (origem, conteudo),
            )
        return (Protego.parse(conteudo) if conteudo is not None else None), False

    def _baixar_robots(self, base: str) -> str | None:
        """Texto do robots.txt; None = ausente (4xx, tudo liberado). Falha em 5xx, 429 e rede."""
        url = f"{base}/robots.txt"
        host = _host(url)
        for _ in range(MAX_REDIRECIONAMENTOS + 1):
            resp = self._com_tentativas("GET", url, None, None, True, 1)
            if resp.status in (301, 302, 303, 307, 308) and "location" in resp.cabecalhos:
                url = urljoin(url, resp.cabecalhos["location"])  # RFC 9309: seguir até 5 saltos
                continue
            if resp.status >= 500 or resp.status == 429:
                raise FalhaColeta(
                    "robots_indisponivel",
                    f"robots.txt de {host} respondeu HTTP {resp.status}",
                    tentativas=resp.tentativas,
                    dominio=host,
                    status=resp.status,
                )
            if 400 <= resp.status < 500:
                return None  # RFC 9309: robots.txt ausente = liberado
            return resp.conteudo.decode("utf-8", errors="replace")
        raise FalhaColeta("robots_indisponivel", f"robots.txt de {host} com redirecionamentos demais", dominio=host)


def _origem(url: str) -> tuple[str, str, int | None]:
    p = urlsplit(url)
    return (p.scheme, (p.hostname or "").lower(), p.port)


def _retry_after(valor: str | None) -> float | None:
    if not valor:
        return None
    try:
        return max(0.0, float(valor))
    except ValueError:
        from datetime import UTC, datetime
        from email.utils import parsedate_to_datetime

        try:
            return max(0.0, (parsedate_to_datetime(valor) - datetime.now(UTC)).total_seconds())
        except (TypeError, ValueError):
            return None


def _host(url: str) -> str:
    return (urlsplit(url).hostname or "").lower()
