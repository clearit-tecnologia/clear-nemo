"""Fila de trabalho assíncrono no PostgreSQL (plano 002 ADR-13, P6).

- `enfileirar` é idempotente pela `chave` e roda na transação de quem chama.
- `tomar` usa `FOR UPDATE SKIP LOCKED`; o trabalho fica arrendado por `timeout_s + 60 s`. Arrendamento
  vencido (processo morto) devolve o trabalho à fila e conta como tentativa.
- A tarefa roda **fora** de transação (o LLM pode levar minutos) e devolve uma função `gravar(con)`
  que o executor chama numa transação única junto com a conclusão do trabalho: resultado, próximo
  trabalho e eventos entram juntos ou não entram.
- Falha temporária → nova tentativa com espera crescente; esgotou ou falha definitiva → `falhou` e
  `ao_falhar(con, ...)` da tarefa publica o evento de domínio. Nada de `except: pass`.
- A fila `ia` roda num processo só em todo o sistema (lock consultivo por fila), com `workers` laços nesse processo
  (padrão 1 = um trabalho por vez; `PAINEL_LLM_WORKERS` com o gateway, PRESUMIDO(ti-lote-gateway-workers)).

Todo instante vem do relógio injetável (testes determinísticos).
"""

from __future__ import annotations

import logging
import socket
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Literal

import psycopg
from psycopg.types.json import Jsonb

from painel.nucleo import logs
from painel.nucleo.banco import conectar
from painel.nucleo.tempo import Relogio

log = logging.getLogger(__name__)

Fila = Literal["ia", "geral"]
PRIORIDADE_LINHA_DE_BASE = 90
ESPERAS_PADRAO = (timedelta(minutes=1), timedelta(minutes=5), timedelta(minutes=15))
FOLGA_ARRENDAMENTO = timedelta(seconds=60)
TRAVA_FILA = 727_010


class FalhaTemporaria(Exception):
    """Vale nova tentativa (timeout, saída inválida, serviço indisponível...)."""

    def __init__(self, causa: str, detalhe: str = "") -> None:
        super().__init__(f"{causa}: {detalhe}")
        self.causa = causa
        self.detalhe = detalhe


class Adiar(FalhaTemporaria):
    """Ainda não dá para executar (Perfil Fiscal ausente, LLM indisponível): volta para a fila depois de
    `segundos` **sem consumir tentativa** (revisão R8 e revisão de código de 26/11)."""

    def __init__(self, causa: str, detalhe: str = "", *, segundos: float = 900) -> None:
        super().__init__(causa, detalhe)
        self.segundos = segundos


class FalhaDefinitiva(FalhaTemporaria):
    """Não adianta tentar de novo (arquivo corrompido, configuração inválida...)."""


class OutraInstanciaFila(RuntimeError):
    pass


@dataclass(frozen=True)
class Trabalho:
    id: int
    fila: str
    tipo: str
    chave: str
    payload: dict[str, Any]
    prioridade: int
    tentativas: int
    max_tentativas: int
    timeout_s: int
    linha_de_base: bool
    evento_origem_id: int | None

    @classmethod
    def de_linha(cls, r: dict[str, Any]) -> Trabalho:
        return cls(
            r["id"],
            r["fila"],
            r["tipo"],
            r["chave"],
            dict(r["payload"]),
            r["prioridade"],
            r["tentativas"],
            r["max_tentativas"],
            r["timeout_s"],
            r["linha_de_base"],
            r["evento_origem_id"],
        )


Gravar = Callable[[psycopg.Connection], None]


@dataclass
class ContextoTrabalho:
    url_banco: str
    relogio: Relogio
    servicos: dict[str, Any] = field(default_factory=dict)  # armazenamento, ia, perfil...

    def conectar(self) -> psycopg.Connection:
        return conectar(self.url_banco)


@dataclass(frozen=True)
class Tarefa:
    tipo: str
    fila: Fila
    executar: Callable[[ContextoTrabalho, Trabalho], Gravar | None]
    ao_falhar: Callable[[psycopg.Connection, ContextoTrabalho, Trabalho, str], None] | None = None
    esperas: tuple[timedelta, ...] = ESPERAS_PADRAO


REGISTRO: dict[str, Tarefa] = {}


def tarefa(tipo: str, fila: Fila, *, esperas: tuple[timedelta, ...] = ESPERAS_PADRAO):
    """Registra a função `executar(ctx, trabalho) -> gravar | None` de um tipo de trabalho."""

    def decorar(funcao):
        REGISTRO[tipo] = Tarefa(tipo, fila, funcao, REGISTRO[tipo].ao_falhar if tipo in REGISTRO else None, esperas)
        return funcao

    return decorar


def ao_falhar(tipo: str):
    def decorar(funcao):
        atual = REGISTRO[tipo]
        REGISTRO[tipo] = Tarefa(atual.tipo, atual.fila, atual.executar, funcao, atual.esperas)
        return funcao

    return decorar


# ---- operações -------------------------------------------------------------------------------


def enfileirar(
    con: psycopg.Connection,
    *,
    fila: Fila,
    tipo: str,
    chave: str,
    payload: dict[str, Any],
    prioridade: int,
    agora: datetime,
    linha_de_base: bool = False,
    disponivel_em: datetime | None = None,
    max_tentativas: int = 3,
    timeout_s: int = 300,
    evento_origem_id: int | None = None,
) -> int | None:
    """Devolve o id criado, ou None se já existia trabalho com a mesma chave (idempotente)."""
    if linha_de_base and fila == "ia":
        prioridade = max(prioridade, PRIORIDADE_LINHA_DE_BASE)
    linha = con.execute(
        """INSERT INTO nucleo.trabalho (fila, tipo, chave, payload, prioridade, max_tentativas, timeout_s,
             disponivel_em, evento_origem_id, linha_de_base, criado_em, atualizado_em)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
           ON CONFLICT (chave) DO NOTHING RETURNING id""",
        (
            fila,
            tipo,
            chave,
            Jsonb(payload),
            prioridade,
            max_tentativas,
            timeout_s,
            disponivel_em or agora,
            evento_origem_id,
            linha_de_base,
            agora,
            agora,
        ),
    ).fetchone()
    return linha["id"] if linha else None


def recuperar_arrendamentos(
    con: psycopg.Connection,
    fila: str,
    agora: datetime,
    *,
    ctx: ContextoTrabalho | None = None,
    registro: dict[str, Tarefa] | None = None,
) -> int:
    vencidos = con.execute(
        """SELECT * FROM nucleo.trabalho WHERE fila = %s AND estado = 'em_execucao' AND arrendado_ate < %s
           FOR UPDATE SKIP LOCKED""",
        (fila, agora),
    ).fetchall()
    for r in vencidos:
        t = Trabalho.de_linha(r)
        _registrar_tentativa(con, t, "arrendamento_vencido", "processo parou durante o trabalho", agora, agora)
        esgotou = t.tentativas >= t.max_tentativas
        con.execute(
            """UPDATE nucleo.trabalho SET estado = %s, arrendado_ate = NULL, disponivel_em = %s,
                 ultima_causa = 'arrendamento_vencido', atualizado_em = %s WHERE id = %s""",
            ("falhou" if esgotou else "pendente", agora, agora, t.id),
        )
        tarefa_ = (REGISTRO if registro is None else registro).get(t.tipo)
        if esgotou and ctx is not None and tarefa_ is not None:
            _chamar_ao_falhar(con, ctx, tarefa_, t, "arrendamento_vencido")
        log.warning("arrendamento vencido", extra={"trabalho": t.id, "tipo": t.tipo, "esgotou": esgotou})
    return len(vencidos)


def tomar(con: psycopg.Connection, fila: str, agora: datetime) -> Trabalho | None:
    linha = con.execute(
        """UPDATE nucleo.trabalho t
              SET estado = 'em_execucao', tentativas = t.tentativas + 1,
                  arrendado_ate = %(agora)s + make_interval(secs => t.timeout_s + %(folga)s),
                  atualizado_em = %(agora)s
            WHERE t.id = (SELECT id FROM nucleo.trabalho
                           WHERE fila = %(fila)s AND estado = 'pendente' AND disponivel_em <= %(agora)s
                           ORDER BY prioridade, disponivel_em, id
                           FOR UPDATE SKIP LOCKED LIMIT 1)
        RETURNING t.*""",
        {"fila": fila, "agora": agora, "folga": FOLGA_ARRENDAMENTO.total_seconds()},
    ).fetchone()
    return Trabalho.de_linha(linha) if linha else None


def _registrar_tentativa(
    con,
    t: Trabalho,
    resultado: str,
    detalhe: str | None,
    inicio: datetime,
    fim: datetime,
    ia_chamada_id: int | None = None,
    duracao_ms: int | None = None,
) -> None:
    con.execute(
        """INSERT INTO nucleo.trabalho_tentativa (trabalho_id, numero, iniciada_em, terminada_em, resultado, detalhe,
             duracao_ms, ia_chamada_id, host)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
        (
            t.id,
            con.execute(
                "SELECT count(*) + 1 AS n FROM nucleo.trabalho_tentativa WHERE trabalho_id = %s", (t.id,)
            ).fetchone()["n"],
            inicio,
            max(fim, inicio),
            resultado,
            logs.higienizar(detalhe),
            max(0, duracao_ms or 0),
            ia_chamada_id,
            socket.gethostname(),
        ),
    )


def _ainda_meu(con, t: Trabalho) -> bool:
    r = con.execute("SELECT estado, tentativas FROM nucleo.trabalho WHERE id = %s FOR UPDATE", (t.id,)).fetchone()
    return r is not None and r["estado"] == "em_execucao" and r["tentativas"] == t.tentativas


def executar_um(ctx: ContextoTrabalho, fila: str, *, registro: dict[str, Tarefa] | None = None) -> Trabalho | None:
    """Toma e executa um trabalho da fila. Devolve o trabalho (ou None se a fila estava vazia)."""
    registro = REGISTRO if registro is None else registro
    with ctx.conectar() as con:
        with con.transaction():
            recuperar_arrendamentos(con, fila, ctx.relogio.agora(), ctx=ctx, registro=registro)
            t = tomar(con, fila, ctx.relogio.agora())
        if t is None:
            return None
        inicio = ctx.relogio.agora()
        t0 = time.monotonic()
        tarefa_ = registro.get(t.tipo)
        gravar: Gravar | None = None
        falha: FalhaTemporaria | None = None
        try:
            if tarefa_ is None:
                raise FalhaDefinitiva("erro_interno", f"tipo de trabalho sem tarefa registrada: {t.tipo}")
            gravar = tarefa_.executar(ctx, t)
            if time.monotonic() - t0 > t.timeout_s:
                raise FalhaTemporaria("timeout", f"trabalho passou de {t.timeout_s} s; resultado descartado")
        except FalhaTemporaria as f:
            falha = f
        except Exception as erro:
            log.exception("erro interno no trabalho", extra={"trabalho": t.id, "tipo": t.tipo})
            falha = FalhaTemporaria("erro_interno", f"erro interno ({type(erro).__name__})")
        fim = ctx.relogio.agora()
        duracao = int((time.monotonic() - t0) * 1000)

        if falha is None:
            try:
                with con.transaction():
                    if not _ainda_meu(con, t):
                        log.warning(
                            "trabalho não é mais deste executor; resultado descartado", extra={"trabalho": t.id}
                        )
                        return t
                    if gravar is not None:
                        gravar(con)
                    _registrar_tentativa(con, t, "sucesso", None, inicio, fim, duracao_ms=duracao)
                    con.execute(
                        """UPDATE nucleo.trabalho SET estado = 'concluido', arrendado_ate = NULL, ultima_causa = NULL,
                             atualizado_em = %s WHERE id = %s""",
                        (fim, t.id),
                    )
                return t
            except FalhaTemporaria as f:
                falha = f
            except Exception as erro:
                log.exception("erro ao gravar o resultado do trabalho", extra={"trabalho": t.id, "tipo": t.tipo})
                falha = FalhaTemporaria("erro_interno", f"erro ao gravar ({type(erro).__name__})")

        with con.transaction():
            if not _ainda_meu(con, t):
                return t
            if isinstance(falha, Adiar) or falha.causa == "indisponivel":
                segundos = falha.segundos if isinstance(falha, Adiar) else 300
                _registrar_tentativa(
                    con, t, "indisponivel", f"{falha.causa}: {falha.detalhe}", inicio, fim, duracao_ms=duracao,
                    ia_chamada_id=getattr(falha, "ia_chamada_id", None),
                )  # fmt: skip
                con.execute(
                    """UPDATE nucleo.trabalho SET estado = 'pendente', tentativas = greatest(tentativas - 1, 0),
                         arrendado_ate = NULL, disponivel_em = %s, ultima_causa = %s, atualizado_em = %s
                       WHERE id = %s""",
                    (fim + timedelta(seconds=segundos), falha.causa, fim, t.id),
                )
                log.warning(
                    "trabalho adiado sem consumir tentativa",
                    extra={"trabalho": t.id, "tipo": t.tipo, "causa": falha.causa, "segundos": segundos},
                )
                return t
            definitiva = isinstance(falha, FalhaDefinitiva) or t.tentativas >= t.max_tentativas
            resultado = "falha_definitiva" if isinstance(falha, FalhaDefinitiva) else falha.causa
            if resultado not in ("timeout", "saida_invalida", "indisponivel", "erro_interno", "falha_definitiva"):
                resultado = "erro_interno"
            _registrar_tentativa(con, t, resultado, f"{falha.causa}: {falha.detalhe}", inicio, fim, duracao_ms=duracao,
                                 ia_chamada_id=getattr(falha, "ia_chamada_id", None))  # fmt: skip
            esperas = tarefa_.esperas if tarefa_ else ESPERAS_PADRAO
            espera = esperas[min(t.tentativas, len(esperas)) - 1]
            con.execute(
                """UPDATE nucleo.trabalho SET estado = %s, arrendado_ate = NULL, disponivel_em = %s, ultima_causa = %s,
                     atualizado_em = %s WHERE id = %s""",
                ("falhou" if definitiva else "pendente", fim + espera, falha.causa, fim, t.id),
            )
            if definitiva and tarefa_ is not None:
                _chamar_ao_falhar(con, ctx, tarefa_, t, falha.causa)
        nivel = logging.ERROR if definitiva else logging.WARNING
        log.log(
            nivel,
            "trabalho falhou" + (" de vez" if definitiva else "; nova tentativa"),
            extra={"trabalho": t.id, "tipo": t.tipo, "causa": falha.causa, "tentativa": t.tentativas},
        )
        return t


def _chamar_ao_falhar(con, ctx: ContextoTrabalho, tarefa_: Tarefa, t: Trabalho, causa: str) -> None:
    """`ao_falhar` num savepoint: se ele quebrar, o trabalho fica `falhou` mesmo assim e a fila segue."""
    if tarefa_.ao_falhar is None:
        return
    try:
        with con.transaction():
            tarefa_.ao_falhar(con, ctx, t, causa)
    except Exception:
        log.exception(
            "ao_falhar levantou exceção; o trabalho fica como falhou", extra={"trabalho": t.id, "tipo": t.tipo}
        )


def executar_laco(
    ctx: ContextoTrabalho,
    fila: str,
    parar: threading.Event,
    *,
    ocioso_s: float = 2.0,
    batimento: Callable[[], None] | None = None,
    workers: int = 1,
) -> None:
    """Laço de uma fila, com `workers` threads tomando trabalhos (`tomar` usa SKIP LOCKED). A fila `ia` exige o lock
    exclusivo: uma segunda instância falha alto."""
    from painel.nucleo.banco import conectar as _conectar

    if workers < 1:
        raise ValueError("workers começa em 1")
    trava = _conectar(ctx.url_banco, autocommit=True)
    try:
        if (
            fila == "ia"
            and not trava.execute(
                "SELECT pg_try_advisory_lock(%s, hashtext(%s)) AS ok", (TRAVA_FILA, f"fila:{fila}")
            ).fetchone()["ok"]
        ):
            raise OutraInstanciaFila("Já existe um laço da fila 'ia' em execução; esta instância vai encerrar.")
        extras = [
            threading.Thread(
                target=_laco_worker, args=(ctx, fila, parar, ocioso_s, batimento), name=f"fila-{fila}-{n}", daemon=True
            )
            for n in range(2, workers + 1)
        ]
        for t in extras:
            t.start()
        if extras:
            log.info("laço da fila com vários workers", extra={"fila": fila, "workers": workers})
        _laco_worker(ctx, fila, parar, ocioso_s, batimento)
        if extras:
            # Parada: espera os outros workers terminarem o trabalho em curso (até o maior timeout dos trabalhos em
            # execução + folga) antes de soltar a trava; só então outra instância pode assumir a fila.
            prazo = time.monotonic() + espera_parada_s(trava, fila)
            for t in extras:
                t.join(timeout=max(prazo - time.monotonic(), 0.0))
            vivos = [t.name for t in extras if t.is_alive()]
            if vivos:
                log.error("workers da fila não pararam no prazo", extra={"fila": fila, "workers": vivos})
    finally:
        trava.close()


def espera_parada_s(con: psycopg.Connection, fila: str) -> float:
    """Maior `timeout_s` dos trabalhos em execução nesta fila + `FOLGA_ARRENDAMENTO` (sem nenhum: só a folga)."""
    linha = con.execute(
        "SELECT coalesce(max(timeout_s), 0) AS s FROM nucleo.trabalho WHERE fila = %s AND estado = 'em_execucao'",
        (fila,),
    ).fetchone()
    return float(linha["s"]) + FOLGA_ARRENDAMENTO.total_seconds()


def _laco_worker(
    ctx: ContextoTrabalho, fila: str, parar: threading.Event, ocioso_s: float, batimento: Callable[[], None] | None
) -> None:
    while not parar.is_set():
        try:
            if batimento:
                batimento()  # dentro do try: banco fora por 1 s não pode matar o laço
            t = executar_um(ctx, fila)
        except Exception:
            log.exception("laço da fila falhou", extra={"fila": fila})
            t = None
        if t is None:
            parar.wait(ocioso_s)
