"""Conexão com o PostgreSQL (psycopg 3, SQL explícito; ADR-02). Sessões sempre em UTC."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row


def conectar(url: str, *, autocommit: bool = False) -> psycopg.Connection:
    return psycopg.connect(url, autocommit=autocommit, row_factory=dict_row, options="-c timezone=UTC")


@contextmanager
def transacao(url: str) -> Iterator[psycopg.Connection]:
    """Abre conexão, executa em transação única e fecha. Erro desfaz tudo."""
    with conectar(url) as con, con.transaction():
        yield con
