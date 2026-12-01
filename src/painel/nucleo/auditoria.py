"""Trilha de auditoria (ADR-06), já no formato da 010 §5.3. Imutável no banco."""

from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from painel.nucleo import logs


class AuditoriaInvalida(ValueError):
    pass


def registrar(
    con: psycopg.Connection,
    *,
    ator: str,
    tipo_ator: Literal["pessoa", "sistema"],
    entidade: str,
    entidade_id: str,
    operacao: str,
    antes: dict[str, Any] | None,
    depois: dict[str, Any] | None,
    justificativa: str | None,
    origem: str,
    ator_id: str | None = None,
    perfil: str | None = None,
    ip: str | None = None,
    sessao_id: UUID | str | None = None,
    item_id: UUID | str | None = None,
) -> int:
    """Grava um registro (imutável) na trilha. Os campos `ator_id`, `perfil`, `ip`, `sessao_id` e `item_id` vêm
    da web (spec 010 §5.3) e ficam NULL nos registros do sistema e da CLI."""
    if not ator or not ator.strip():
        raise AuditoriaInvalida("Toda alteração auditada precisa de um autor")
    if tipo_ator == "pessoa" and not (justificativa and justificativa.strip()):
        raise AuditoriaInvalida("Decisão humana exige justificativa (Princípio 3)")
    linha = con.execute(
        "INSERT INTO nucleo.auditoria (ator, tipo_ator, entidade, entidade_id, operacao, antes, depois, "
        "justificativa, origem, ator_id, perfil, ip, sessao_id, item_id) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::inet, %s::uuid, %s::uuid) RETURNING id",
        (
            ator.strip(),
            tipo_ator,
            entidade,
            entidade_id,
            operacao,
            Jsonb(logs.higienizar(antes)) if antes is not None else None,
            Jsonb(logs.higienizar(depois)) if depois is not None else None,
            justificativa,
            origem,
            ator_id,
            perfil,
            ip,
            str(sessao_id) if sessao_id is not None else None,
            str(item_id) if item_id is not None else None,
        ),
    ).fetchone()
    return linha["id"] if isinstance(linha, dict) else linha[0]
