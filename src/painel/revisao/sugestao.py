"""Sugestão da IA sobre a ordem de início (D006-13, decisão de 30/11/2026): **recomendação**, nunca muda a ordem.

A ordem da lista é sempre a da regra (`revisao.ordem`). A sugestão guardada em `revisao.sugestao_ordem` é comparada
com ela só sobre as ações ainda abertas: na primeira posição em que as duas divergem, a tela mostra a ação da regra
e a da IA lado a lado, e a pessoa escolhe por onde começar (a escolha fica na versão da ação: `escolha`).
Na demo a sugestão vem do adaptador `fixo` (sem LLM); a chamada real à IA fica para depois da demo.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import psycopg


@dataclass(frozen=True)
class Comparacao:
    diverge: bool
    posicao: int | None  # 0-based, na lista das abertas
    id_regra: str | None
    id_ia: str | None
    ordem_ia: list[str]  # ids abertos, na ordem da IA


def registrar(
    con: psycopg.Connection,
    *,
    ordem: Sequence[str],
    justificativa: str,
    adaptador: str,
    demo: bool,
    regra_versao: str,
    agora: datetime,
    modelo: str | None = None,
) -> str:
    if not ordem or len(set(ordem)) != len(ordem):
        raise ValueError("a ordem sugerida precisa de ações, sem repetição")
    return str(
        con.execute(
            """INSERT INTO revisao.sugestao_ordem (ordem, justificativa, adaptador, modelo, demo, regra_versao,
                 gerada_em) VALUES (%s::uuid[], %s, %s, %s, %s, %s, %s) RETURNING id""",
            (list(ordem), justificativa.strip(), adaptador, modelo, demo, regra_versao, agora),
        ).fetchone()["id"]
    )


def vigente(con: psycopg.Connection) -> dict[str, Any] | None:
    return con.execute("SELECT * FROM revisao.sugestao_ordem ORDER BY gerada_em DESC, id LIMIT 1").fetchone()


def comparar(ordem_regra: Sequence[str], ordem_ia: Sequence[str]) -> Comparacao:
    """Compara as duas ordens sobre as ações abertas (as da regra). Ação aberta que a IA não citou vai ao fim, na
    ordem da regra; ação que a IA citou e já não está aberta sai."""
    abertas = [str(x) for x in ordem_regra]
    conjunto = set(abertas)
    ia = [str(x) for x in ordem_ia if str(x) in conjunto]
    ia += [x for x in abertas if x not in set(ia)]
    for i, (r, s) in enumerate(zip(abertas, ia, strict=True)):
        if r != s:
            return Comparacao(True, i, r, s, ia)
    return Comparacao(False, None, None, None, ia)
