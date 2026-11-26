"""Outbox de eventos no PostgreSQL (ADR-05).

`publicar` grava na transação de quem chamou: o evento só existe se os dados existirem.
Consumidores registram o consumo em `nucleo.evento_consumo`; a leitura por "não existe para o
consumidor" não perde evento confirmado fora de ordem.
"""

from __future__ import annotations

from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from painel.nucleo import logs
from painel.nucleo.eventos.esquemas import REGISTRO, Evento


class EventoInvalido(ValueError):
    pass


def publicar(con: psycopg.Connection, evento: Evento, *, origem: str, chave_agrupamento: str | None = None) -> int:
    if type(evento).tipo not in REGISTRO or REGISTRO[type(evento).tipo] is not type(evento):
        raise EventoInvalido(f"Tipo de evento não registrado: {type(evento).__name__}")
    payload = logs.higienizar(evento.model_dump(mode="json"))
    linha = con.execute(
        "INSERT INTO nucleo.evento (tipo, categoria, versao_esquema, chave_agrupamento, payload, origem) "
        "VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
        (evento.tipo, evento.categoria, evento.versao, chave_agrupamento, Jsonb(payload), origem),
    ).fetchone()
    return _valor(linha, "id")


def construir(tipo: str, payload: dict[str, Any]) -> Evento:
    """Valida um payload contra o esquema do tipo (campo fora do esquema é recusado)."""
    modelo = REGISTRO.get(tipo)
    if modelo is None:
        raise EventoInvalido(f"Tipo de evento desconhecido: {tipo}")
    try:
        return modelo.model_validate(payload)
    except Exception as erro:
        raise EventoInvalido(f"Payload inválido para {tipo}: {erro}") from erro


def pendentes(
    con: psycopg.Connection, consumidor: str, tipos: list[str] | None = None, limite: int = 100
) -> list[dict[str, Any]]:
    return con.execute(
        """
        SELECT e.* FROM nucleo.evento e
        WHERE NOT EXISTS (SELECT 1 FROM nucleo.evento_consumo c
                          WHERE c.consumidor = %(c)s AND c.evento_id = e.id)
          AND (%(t)s::text[] IS NULL OR e.tipo = ANY(%(t)s::text[]))
        ORDER BY e.id
        LIMIT %(l)s
        """,
        {"c": consumidor, "t": tipos, "l": limite},
    ).fetchall()


def registrar_consumo(con: psycopg.Connection, consumidor: str, evento_id: int, resultado: str) -> None:
    con.execute(
        "INSERT INTO nucleo.evento_consumo (consumidor, evento_id, resultado) VALUES (%s, %s, %s)",
        (consumidor, evento_id, resultado),
    )


def listar(
    con: psycopg.Connection, *, tipo: str | None = None, categoria: str | None = None, limite: int = 50
) -> list[dict[str, Any]]:
    return con.execute(
        """
        SELECT id, tipo, categoria, versao_esquema, chave_agrupamento, payload, origem, ocorrido_em
        FROM nucleo.evento
        WHERE (%(t)s::text IS NULL OR tipo = %(t)s) AND (%(c)s::text IS NULL OR categoria = %(c)s)
        ORDER BY id DESC LIMIT %(l)s
        """,
        {"t": tipo, "c": categoria, "l": limite},
    ).fetchall()


def _valor(linha: Any, chave: str) -> Any:
    return linha[chave] if isinstance(linha, dict) else linha[0]


def consumir(
    url_banco: str,
    consumidor: str,
    tipos: list[str],
    tratar,
    *,
    limite: int = 100,
) -> tuple[int, int]:
    """Consome eventos pendentes, um por transação: `tratar(con, evento)` e o registro em
    `evento_consumo` entram juntos. Se `tratar` falhar, o evento continua pendente (próxima varredura)
    e os demais seguem. Devolve (consumidos, falhas)."""
    import logging

    from painel.nucleo.banco import conectar

    log = logging.getLogger(__name__)
    ok = falhas = 0
    with conectar(url_banco) as con:
        # uma instância por consumidor (duas gerariam UniqueViolation em evento_consumo)
        if not con.execute("SELECT pg_try_advisory_lock(727020, hashtext(%s)) AS ok", (consumidor,)).fetchone()["ok"]:
            con.rollback()
            log.warning("consumidor já em execução em outro processo", extra={"consumidor": consumidor})
            return 0, 0
        lista = pendentes(con, consumidor, tipos, limite)
        con.commit()
        for evento in lista:
            try:
                with con.transaction():
                    resultado = tratar(con, evento) or "processado"
                    registrar_consumo(con, consumidor, evento["id"], resultado)
                ok += 1
            except Exception:
                falhas += 1
                log.exception(
                    "falha ao consumir evento",
                    extra={"consumidor": consumidor, "evento": evento["id"], "tipo": evento["tipo"]},
                )
    return ok, falhas
