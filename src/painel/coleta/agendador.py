"""Agendador em processo dirigido pelo banco (ADR-03).

A cada tique (30 s): grava o batimento, confere o batimento do `vigia`, escolhe as fontes ativas
vencidas e as executa uma por vez, da mais atrasada para a menos.

- Fonte com `intervalo`: vence com a última tentativa + intervalo.
- Fonte com `diaria_apos`: vence quando não houve tentativa no dia (São Paulo) e a hora já passou.
- Depois de uma falha: nova tentativa em `REINTENTO_APOS_FALHA` (1 h), ou no intervalo, se menor.
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from datetime import datetime, time, timedelta

import psycopg

from painel.coleta import executor, vigilancia
from painel.nucleo import batimento, tempo
from painel.nucleo.banco import conectar

log = logging.getLogger(__name__)
TIQUE_S = 30
REINTENTO_APOS_FALHA = timedelta(hours=1)
TENTATIVA_MINIMA = timedelta(hours=6)  # D001-16: toda fonte é tentada pelo menos a cada 6 h
TRAVA_AGENDADOR = 727_003


class OutraInstancia(RuntimeError):
    pass


@dataclass(frozen=True)
class Agenda:
    codigo: str
    intervalo: timedelta | None
    diaria_apos: time | None
    ultima_tentativa: datetime | None
    ultima_falhou: bool
    retry_after: timedelta | None = None  # D001-17: 429 reduz a frequência (nunca acelera)


def vence_em(a: Agenda, agora: datetime) -> datetime | None:
    """Momento em que a fonte vence (None = não vence hoje / ainda não)."""
    if a.ultima_tentativa is None:
        if a.intervalo is not None:
            return datetime.min.replace(tzinfo=agora.tzinfo)
    if a.intervalo is not None:
        espera = min(a.intervalo, TENTATIVA_MINIMA)
        if a.retry_after is not None:
            return a.ultima_tentativa + max(espera, a.retry_after)
        if a.ultima_falhou:
            espera = min(espera, REINTENTO_APOS_FALHA)
        return a.ultima_tentativa + espera
    assert a.diaria_apos is not None
    hoje = tempo.hoje_local_de(agora)
    abertura = tempo.local_para_utc(hoje, a.diaria_apos)
    candidatos = []
    if agora >= abertura and (a.ultima_tentativa is None or a.ultima_tentativa < abertura):
        candidatos.append(abertura)
    if a.ultima_tentativa is not None:
        if a.retry_after is not None:
            return a.ultima_tentativa + max(TENTATIVA_MINIMA, a.retry_after)
        candidatos.append(a.ultima_tentativa + (REINTENTO_APOS_FALHA if a.ultima_falhou else TENTATIVA_MINIMA))
    return min(candidatos) if candidatos else None


def vencidas(con: psycopg.Connection, agora: datetime) -> list[str]:
    linhas = con.execute(
        """SELECT f.fonte_codigo, f.intervalo, f.diaria_apos, u.capturada_em, u.resultado, u.tipo_falha, u.metadados
           FROM coleta.fonte_vigente f
           LEFT JOIN LATERAL (SELECT capturada_em, resultado, tipo_falha, metadados FROM coleta.captura c
                              WHERE c.fonte_codigo = f.fonte_codigo AND c.disparo <> 'refiltragem'
                              ORDER BY id DESC LIMIT 1) u ON true
           WHERE f.ativa
             AND NOT EXISTS (SELECT 1 FROM coleta.suspensao_aberta s WHERE s.fonte_codigo = f.fonte_codigo)"""
    ).fetchall()
    fila = []
    for r in linhas:
        retry = None
        if r["tipo_falha"] == "limite_taxa":
            # 429: espera ao menos o intervalo normal, ou o Retry-After pedido, se maior
            retry = timedelta(seconds=float((r["metadados"] or {}).get("retry_after_s") or 0))
        a = Agenda(
            r["fonte_codigo"], r["intervalo"], r["diaria_apos"], r["capturada_em"], r["resultado"] == "falha", retry
        )
        venc = vence_em(a, agora)
        if venc is not None and venc <= agora:
            fila.append((venc, a.codigo))
    fila.sort()
    return [codigo for _, codigo in fila]


def tique(amb: executor.Ambiente) -> list[executor.ResultadoExecucao]:
    agora = amb.relogio.agora()
    with conectar(amb.url_banco) as con:
        with con.transaction():
            batimento.registrar(con, "coletor", agora)
            vigilancia.conferir_batimento(con, "vigia", agora, origem="coletor")
        codigos = vencidas(con, agora)
    if codigos:
        log.info("fontes vencidas", extra={"fontes": codigos})
    return executor.executar_varias(amb, codigos, disparo="agendado")


def executar_laco(amb: executor.Ambiente, parar: threading.Event | None = None, tique_s: float = TIQUE_S) -> None:
    parar = parar or threading.Event()
    with conectar(amb.url_banco, autocommit=True) as trava:
        if not trava.execute("SELECT pg_try_advisory_lock(%s) AS ok", (TRAVA_AGENDADOR,)).fetchone()["ok"]:
            raise OutraInstancia("Já existe um agendador em execução; esta instância vai encerrar.")
        log.info("agendador iniciado", extra={"tique_s": tique_s})
        while not parar.is_set():
            try:
                tique(amb)
            except Exception:
                log.exception("tique do agendador falhou")
            parar.wait(tique_s)
