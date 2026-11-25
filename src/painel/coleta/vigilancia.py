"""Checagem cruzada de batimentos, usada pelo `coletor` e pelo `vigia` (ADR-04).

Não importa coletores: só lê o banco e publica eventos.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta

import psycopg

from painel.nucleo import batimento, eventos
from painel.nucleo.eventos import esquemas

LIMITE_BATIMENTO = timedelta(minutes=10)


def conferir_batimento(con: psycopg.Connection, processo: str, agora: datetime, *, origem: str) -> bool:
    """Publica `coleta.processo_parado` uma vez por episódio. Devolve True se publicou."""
    ultimo = batimento.ultimo(con, processo)
    if ultimo is not None and agora - ultimo <= LIMITE_BATIMENTO:
        return False
    evento = esquemas.ProcessoParado(processo=processo, ultimo_batimento_em=ultimo)
    marca = json.dumps(evento.model_dump(mode="json")["ultimo_batimento_em"])
    ja = con.execute(
        """SELECT 1 FROM nucleo.evento WHERE tipo = 'coleta.processo_parado' AND payload->>'processo' = %s
             AND payload->'ultimo_batimento_em' = %s::jsonb LIMIT 1""",
        (processo, marca),
    ).fetchone()
    if ja:
        return False
    eventos.publicar(con, evento, origem=origem, chave_agrupamento=f"processo:{processo}")
    return True
