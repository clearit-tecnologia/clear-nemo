"""Auxiliares de teste para montar fontes e capturas direto no banco."""

from __future__ import annotations

from datetime import UTC, datetime

from psycopg.types.json import Jsonb


def criar_fonte(
    con,
    codigo: str = "cgibs-resolucoes",
    *,
    papel: str = "oficial",
    tipo: str = "html",
    url: str = "https://cgibs.gov.br/resolucoes",
    intervalo: str | None = "6 hours",
    diaria_apos: str | None = None,
    ativa: bool = True,
    parametros: dict | None = None,
    trilha: str = "geral",
    numero: int = 1,
    criado_em: datetime | None = None,
) -> int:
    con.execute("INSERT INTO coleta.fonte (codigo) VALUES (%s) ON CONFLICT DO NOTHING", (codigo,))
    return con.execute(
        """INSERT INTO coleta.fonte_versao (fonte_codigo, numero, nome, url, tipo_coletor, papel, trilha,
             intervalo, diaria_apos, parametros, ativa, validada_em, origem, alterado_por, justificativa,
             criado_em)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'config', 'teste', 'teste', %s)
           RETURNING id""",
        (
            codigo,
            numero,
            codigo.upper(),
            url,
            tipo,
            papel,
            trilha,
            intervalo,
            diaria_apos,
            Jsonb(parametros or {}),
            ativa,
            "2026-11-01" if ativa else None,
            criado_em or datetime(2026, 11, 1, tzinfo=UTC),
        ),
    ).fetchone()["id"]


def criar_captura(
    con,
    fonte_versao_id: int,
    *,
    resultado: str = "sucesso",
    tipo_falha: str | None = None,
    capturada_em: datetime | None = None,
) -> int:
    fonte = con.execute(
        "SELECT fonte_codigo, url FROM coleta.fonte_versao WHERE id = %s", (fonte_versao_id,)
    ).fetchone()
    momento = capturada_em or datetime(2026, 11, 25, 12, tzinfo=UTC)
    return con.execute(
        """INSERT INTO coleta.captura (fonte_versao_id, fonte_codigo, url, disparo, iniciada_em, capturada_em,
             resultado, tipo_falha, duracao_ms, hash_normalizado)
           VALUES (%s, %s, %s, 'agendado', %s, %s, %s, %s, 10, %s) RETURNING id""",
        (
            fonte_versao_id,
            fonte["fonte_codigo"],
            fonte["url"],
            momento,
            momento,
            resultado,
            tipo_falha,
            None if resultado == "falha" else "0" * 64,
        ),
    ).fetchone()["id"]
