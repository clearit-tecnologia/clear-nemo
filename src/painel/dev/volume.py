"""Semeador de volume (spec 008, T10; CA008-16): `painel dev semear --meses 12`.

Grava N meses de itens fictícios (coleta, classificação, relevância, diagnóstico, revisão e plano de ação) em SQL de
massa (`volume.sql`), para medir o dashboard com o volume de referência (D008-14). Regras:

- só roda com `PAINEL_AMBIENTE` `dev` ou `demo` (a mesma trava da semente da demo);
- pré-requisitos: fontes e Perfil Fiscal vigente gravados (`painel demo semear`);
- determinístico (ids e escolhas por md5 de chaves estáveis) e idempotente (segunda rodada não grava nada);
- tudo numa transação: erro desfaz a semente inteira;
- no fim, `ANALYZE` das tabelas lidas pelo dashboard. Sem estatísticas o planejador escolhe planos ruins e a
  medição sai falsa (14,7 s contra 0,1 s na leitura do feed com 14 mil itens). O `ANALYZE` exige o dono das tabelas
  (`painel_migracao`); sem esse papel, o resultado avisa para rodar antes de medir.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import psycopg

from painel import demo

log = logging.getLogger(__name__)

SQL = Path(__file__).with_name("volume.sql")
PAPEL_DONO = "painel_migracao"
# Tabelas que o semeador escreve e o dashboard lê (estatísticas para o planejador).
TABELAS = (
    "coleta.captura",
    "coleta.item",
    "coleta.ocorrencia",
    "coleta.vinculo",
    "coleta.evento_tramitacao",
    "classificacao.classificacao",
    "classificacao.data",
    "relevancia.avaliacao",
    "relevancia.motivo",
    "nucleo.ia_chamada",
    "nucleo.trabalho",
    "diagnostico.pedido",
    "diagnostico.diagnostico",
    "diagnostico.diagnostico_versao",
    "diagnostico.fundamento",
    "revisao.decisao",
    "revisao.acao",
    "revisao.acao_versao",
    "revisao.evidencia",
)


@dataclass(frozen=True)
class ParametrosVolume:
    """Volume de referência (D008-14): 40 oficiais e 15 complementares por dia útil ≈ 14 mil itens em 12 meses."""

    meses: int = 12
    oficiais_por_dia: int = 40
    complementares_por_dia: int = 15


def semear(con: psycopg.Connection, hoje: date, parametros: ParametrosVolume | None = None) -> dict[str, Any]:
    """Roda o semeador numa transação e analisa as tabelas. Devolve as contagens e `analisado` (bool)."""
    p = parametros or ParametrosVolume()
    amb = demo.ambiente()  # dev/demo ou SementeDemoRecusada, antes de qualquer escrita
    with con.transaction():
        con.execute(SQL.read_text(encoding="utf-8"))  # sem parâmetros: vai como está (o SQL usa `%`)
        linha = con.execute(
            "SELECT pg_temp.semear_volume(%s, %s, %s, %s) AS r",
            (p.meses, hoje, p.oficiais_por_dia, p.complementares_por_dia),
        ).fetchone()
    resultado = dict(linha["r"] if isinstance(linha, dict) else linha[0])
    resultado["analisado"] = analisar(con)
    log.info("semeador de volume", extra={"ambiente": amb, **{k: resultado.get(k) for k in ("itens", "ja_semeado")}})
    return resultado


def analisar(con: psycopg.Connection) -> bool:
    """`ANALYZE` das tabelas do volume como `painel_migracao`. Falso quando a conexão não pode assumir o papel."""
    pode = con.execute("SELECT pg_has_role(current_user, %s, 'USAGE') AS pode", (PAPEL_DONO,)).fetchone()
    if not (pode["pode"] if isinstance(pode, dict) else pode[0]):
        log.warning("semeador de volume: sem o papel dono; ANALYZE não rodou", extra={"papel": PAPEL_DONO})
        return False
    with con.transaction():
        con.execute(f"SET LOCAL ROLE {PAPEL_DONO}")
        con.execute("ANALYZE " + ", ".join(TABELAS))
    return True
