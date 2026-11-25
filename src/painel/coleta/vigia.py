"""Vigia: regra das 24 h por fonte e batimento do `coletor`, em processo separado (ADR-04, RNF02).

Independente dos coletores: só lê o banco e publica eventos (não importa `painel.coleta.coletores`),
para detectar também o agendador parado. Limite por fonte = max(24 h, frequência) + 1 h (suposição
D001-16, em `coleta.limiar_vigilancia`). Um evento por episódio (fonte + último sucesso).
"""

from __future__ import annotations

import json
import logging
import threading
from datetime import datetime

import psycopg

from painel.coleta import vigilancia
from painel.nucleo import batimento, eventos
from painel.nucleo.banco import conectar
from painel.nucleo.eventos import esquemas
from painel.nucleo.tempo import Relogio

log = logging.getLogger(__name__)
LACO_S = 300


def verificar_fontes(con: psycopg.Connection, agora: datetime) -> list[str]:
    publicadas = []
    for s in con.execute("SELECT * FROM coleta.saude_em(%s) WHERE ativa AND limiar_estourado", (agora,)).fetchall():
        evento = esquemas.SemSucesso24h(
            fonte_codigo=s["codigo"],
            fonte_nome=s["nome"],
            ultimo_sucesso_em=s["ultimo_sucesso_em"],
            limiar_horas=s["limiar_vigilancia"].total_seconds() / 3600,
        )
        marca = json.dumps(evento.model_dump(mode="json")["ultimo_sucesso_em"])
        ja = con.execute(
            """SELECT 1 FROM nucleo.evento WHERE tipo = 'coleta.sem_sucesso_24h'
                 AND payload->>'fonte_codigo' = %s AND payload->'ultimo_sucesso_em' = %s::jsonb LIMIT 1""",
            (s["codigo"], marca),
        ).fetchone()
        if ja:
            continue
        eventos.publicar(con, evento, origem="vigia", chave_agrupamento=f"falha:{s['codigo']}")
        log.error(
            "fonte sem coleta bem-sucedida além do limite",
            extra={
                "fonte": s["codigo"],
                "ultimo_sucesso_em": s["ultimo_sucesso_em"],
                "limiar_horas": evento.limiar_horas,
            },
        )
        publicadas.append(s["codigo"])
    return publicadas


def passada(url_banco: str, relogio: Relogio) -> list[str]:
    agora = relogio.agora()
    with conectar(url_banco) as con, con.transaction():
        batimento.registrar(con, "vigia", agora)
        vigilancia.conferir_batimento(con, "coletor", agora, origem="vigia")
        return verificar_fontes(con, agora)


def executar_laco(
    url_banco: str, relogio: Relogio, parar: threading.Event | None = None, laco_s: float = LACO_S
) -> None:
    parar = parar or threading.Event()
    log.info("vigia iniciado", extra={"laco_s": laco_s})
    while not parar.is_set():
        try:
            passada(url_banco, relogio)
        except Exception:
            log.exception("passada do vigia falhou")
        parar.wait(laco_s)
