"""Gravação e leitura do histórico do chatbot (D007-03: guardado por 5 anos, imutável; acesso só com VER_AUDITORIA).

Pergunta, resposta e trechos recuperados entram numa única transação. Só o texto JÁ MASCARADO é gravado (D007-08);
da pessoa, só o identificador estável (`ator_id`), o nome exibido e o perfil.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb


@dataclass(frozen=True)
class Autor:
    origem: str  # 'web' | 'semente'
    ator_id: str
    ator_nome: str
    perfil: str
    sessao_id: UUID | None = None


@dataclass(frozen=True)
class Recuperado:
    posicao: int
    trecho_id: int
    cobertura: float
    similaridade: float | None
    rank_texto: int | None
    rank_vetor: int | None
    rrf: float
    citado: bool


@dataclass
class Registro:
    autor: Autor
    texto: str
    mascaras: dict[str, int]
    resultado: str
    pedido_calculo: bool
    mensagens_fixas: list[str]
    frases: list[dict[str, Any]]
    sinais: list[dict[str, Any]]
    link_svrs: str | None
    motivo_substituicao: str | None
    ia_chamada_id: int | None
    geracao_id: int | None
    adaptador: str | None
    modelo: str | None
    prompt_versao: int | None
    schema_versao: int | None
    config_sha256: str
    total_ms: int
    criado_em: datetime
    recuperados: list[Recuperado] = field(default_factory=list)


def gravar(con: psycopg.Connection, r: Registro) -> UUID:
    with con.transaction():
        pergunta_id = con.execute(
            """INSERT INTO chatbot.pergunta (origem, sessao_id, ator_id, ator_nome, perfil, texto, mascaras, criado_em)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
            (r.autor.origem, r.autor.sessao_id, r.autor.ator_id, r.autor.ator_nome, r.autor.perfil, r.texto,
             Jsonb(r.mascaras), r.criado_em),
        ).fetchone()["id"]  # fmt: skip
        con.execute(
            """INSERT INTO chatbot.resposta (pergunta_id, resultado, pedido_calculo, mensagens_fixas, frases, sinais,
                 link_svrs, motivo_substituicao, ia_chamada_id, geracao_id, adaptador, modelo, prompt_versao,
                 schema_versao, config_sha256, total_ms, criado_em)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (pergunta_id, r.resultado, r.pedido_calculo, Jsonb(r.mensagens_fixas), Jsonb(r.frases), Jsonb(r.sinais),
             r.link_svrs, r.motivo_substituicao, r.ia_chamada_id, r.geracao_id, r.adaptador, r.modelo,
             r.prompt_versao, r.schema_versao, r.config_sha256, r.total_ms, r.criado_em),
        )  # fmt: skip
        for x in r.recuperados:
            con.execute(
                """INSERT INTO chatbot.recuperado (pergunta_id, posicao, trecho_id, cobertura, similaridade,
                     rank_vetor, rank_texto, rrf, acima_limiar, numero_no_prompt, citado)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, true, %s, %s)""",
                (pergunta_id, x.posicao, x.trecho_id, x.cobertura, x.similaridade, x.rank_vetor, x.rank_texto,
                 x.rrf, x.posicao, x.citado),
            )  # fmt: skip
    return pergunta_id


@dataclass(frozen=True)
class PaginaHistorico:
    linhas: list[dict[str, Any]]
    pagina: int
    tem_proxima: bool


def historico(con: psycopg.Connection, pagina: int = 1, por_pagina: int = 50) -> PaginaHistorico:
    pagina = max(1, pagina)
    linhas = con.execute(
        """SELECT criado_em, ator_nome, perfil, pergunta, resultado, n_citacoes FROM chatbot.historico
            ORDER BY criado_em DESC, id LIMIT %s OFFSET %s""",
        (por_pagina + 1, (pagina - 1) * por_pagina),
    ).fetchall()
    return PaginaHistorico([dict(x) for x in linhas[:por_pagina]], pagina, len(linhas) > por_pagina)
