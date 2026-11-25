"""Batimentos dos processos (`coletor`, `vigia`): detectam processo parado (ADR-04)."""

from __future__ import annotations

import socket
from datetime import datetime

import psycopg

import painel


def registrar(con: psycopg.Connection, processo: str, agora: datetime) -> None:
    con.execute(
        """INSERT INTO nucleo.batimento (processo, ultimo_em, versao, host) VALUES (%s, %s, %s, %s)
           ON CONFLICT (processo) DO UPDATE SET ultimo_em = excluded.ultimo_em, versao = excluded.versao,
             host = excluded.host""",
        (processo, agora, painel.__version__, socket.gethostname()),
    )


def ultimo(con: psycopg.Connection, processo: str) -> datetime | None:
    r = con.execute("SELECT ultimo_em FROM nucleo.batimento WHERE processo = %s", (processo,)).fetchone()
    return r["ultimo_em"] if r else None
