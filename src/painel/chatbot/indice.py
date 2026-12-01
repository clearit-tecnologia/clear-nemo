"""Indexação da base do chatbot (plano 007 §5.2, §6.1): texto extraído de itens OFICIAIS → trechos → vetores.

Idempotente e incremental: o trecho é único por (extração, versão do fatiador, ordem) e o vetor por (trecho, geração);
rodar de novo só acrescenta o que falta. Complementar nunca entra (Princípio 1, CA007-04): o indexador recusa e a
migração 0020 tem um gatilho de defesa. Diagnósticos aprovados entram quando o contrato da 006 estiver estável.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass

import psycopg

from painel.chatbot import ConfigChatbot, embeddings, fatiador
from painel.chatbot.embeddings import Embedder

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class ResultadoIndexacao:
    extracoes: int
    trechos_novos: int
    vetores_novos: int


def paginas_da_extracao(armazenamento, texto_sha256: str) -> list[str]:
    corpo = json.loads(armazenamento.abrir(texto_sha256))
    return [str(p.get("texto") or "") for p in corpo.get("paginas", [])]


def indexar_extracao(
    con: psycopg.Connection, armazenamento, extracao_id: int, cfg: ConfigChatbot, embedder: Embedder | None
) -> tuple[int, int]:
    """Indexa uma extração com sucesso de item oficial. Devolve (trechos novos, vetores novos)."""
    e = con.execute(
        """SELECT e.id, e.item_id, e.documento_versao_id, e.texto_sha256, i.papel
             FROM classificacao.extracao e JOIN coleta.item i ON i.id = e.item_id
            WHERE e.id = %s AND e.resultado = 'sucesso' AND e.texto_sha256 IS NOT NULL""",
        (extracao_id,),
    ).fetchone()
    if e is None or e["papel"] != "oficial":
        return 0, 0
    fatias = fatiador.fatiar(paginas_da_extracao(armazenamento, e["texto_sha256"]), cfg.fatiador)
    novos = 0
    for f in fatias:
        r = con.execute(
            """INSERT INTO chatbot.trecho (origem, item_id, extracao_id, documento_versao_id, pagina, ordem, rotulo,
                 texto, texto_sha256, tokens_aprox, fatiador_versao)
               VALUES ('norma', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
               ON CONFLICT (extracao_id, fatiador_versao, ordem) DO NOTHING""",
            (e["item_id"], e["id"], e["documento_versao_id"], f.pagina, f.ordem, f.rotulo, f.texto, f.sha256,
             f.tokens_aprox, cfg.fatiador.versao),
        )  # fmt: skip
        novos += r.rowcount
    vetores = 0
    if embedder is not None:
        g = embeddings.geracao(con, embedder, cfg.fatiador.versao)
        faltam = con.execute(
            """SELECT t.id, tsvector_to_array(t.tsv) AS lexemas FROM chatbot.trecho t
                WHERE t.extracao_id = %s AND t.fatiador_versao = %s
                  AND NOT EXISTS (SELECT 1 FROM chatbot.vetor v WHERE v.trecho_id = t.id AND v.geracao_id = %s)
                ORDER BY t.ordem""",
            (e["id"], cfg.fatiador.versao, g),
        ).fetchall()
        for t in faltam:
            con.execute(
                "INSERT INTO chatbot.vetor (trecho_id, geracao_id, embedding) VALUES (%s, %s, %s::vector)",
                (t["id"], g, embeddings.literal(embedder.vetor(t["lexemas"]))),
            )
            vetores += 1
    return novos, vetores


def indexar_oficiais(
    con: psycopg.Connection,
    armazenamento,
    cfg: ConfigChatbot,
    embedder: Embedder | None,
    *,
    itens: list[str] | None = None,
) -> ResultadoIndexacao:
    """Indexa as extrações com sucesso de itens oficiais (todas, ou só as de `itens`)."""
    sql = """SELECT e.id FROM classificacao.extracao e JOIN coleta.item i ON i.id = e.item_id
              WHERE e.resultado = 'sucesso' AND e.texto_sha256 IS NOT NULL AND i.papel = 'oficial'"""
    params: tuple = ()
    if itens is not None:
        sql += " AND e.item_id = ANY(%s::uuid[])"
        params = (itens,)
    ids = [r["id"] for r in con.execute(sql + " ORDER BY e.id", params).fetchall()]
    trechos = vetores = 0
    for extracao_id in ids:
        t, v = indexar_extracao(con, armazenamento, extracao_id, cfg, embedder)
        trechos += t
        vetores += v
    log.info(
        "base do chatbot indexada",
        extra={"extracoes": len(ids), "trechos_novos": trechos, "vetores_novos": vetores},
    )
    return ResultadoIndexacao(len(ids), trechos, vetores)
