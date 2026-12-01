"""Conexão por requisição (sem pool; plano 010 §1).

Autocommit: cada comando confirma sozinho, e quem precisa de atomicidade abre `con.transaction()`. Os serviços
da 003 (`exigir_administradora`) exigem conexão parada, fora de transação.
"""

from __future__ import annotations

from collections.abc import Iterator

import psycopg
from fastapi import Request

from painel.nucleo import banco


def conexao(request: Request) -> Iterator[psycopg.Connection]:
    cfg = request.app.state.cfg
    con = banco.conectar(cfg.banco_url.get_secret_value(), autocommit=True)
    request.state.con = con  # o `render` lê a última atualização por esta mesma conexão
    try:
        yield con
    finally:
        request.state.con = None
        con.close()
