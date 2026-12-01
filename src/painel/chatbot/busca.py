"""Busca híbrida da base do chatbot (plano 007 §5.4; versão da demo).

1. Lexemas da pergunta pelo mesmo `chatbot.painel_pt` (sem acento) do `tsvector` dos trechos; os de
   `busca.ignorar_lexemas` saem. Sem lexemas → nada recuperado ("não sei").
2. Candidatos: trechos de `chatbot.trecho_buscavel` (só itens oficiais) com algum lexema (índice GIN).
3. **Recuperado** = cobertura (fração dos lexemas da pergunta presentes no trecho) ≥ `busca.cobertura_minima`. Com o
   embedder `fixo` o vetor só mede essa mesma sobreposição, então o critério é o da cobertura; o limiar semântico do
   plano vale quando houver o modelo de embeddings real.
4. Ordem por RRF: posto textual (cobertura, `ts_rank_cd`) + posto vetorial (cosseno na geração ativa), cada um com
   `1/(rrf_k + posto)`. No máximo `max_por_documento` trechos por item e `k_prompt` no total.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

import psycopg

from painel.chatbot import CONFIG_TEXTO, ConfigChatbot, embeddings
from painel.chatbot.embeddings import Embedder


@dataclass(frozen=True)
class TrechoRecuperado:
    trecho_id: int
    item_id: UUID
    documento_versao_id: int | None
    pagina: int | None
    rotulo: str | None
    texto: str
    titulo: str
    fonte_nome: str | None
    capturado_em: datetime | None
    url: str
    cobertura: float
    similaridade: float | None
    rank_texto: int
    rank_vetor: int | None
    rrf: float


def lexemas(con: psycopg.Connection, texto: str, cfg: ConfigChatbot) -> list[str]:
    linha = con.execute(
        f"SELECT tsvector_to_array(to_tsvector('{CONFIG_TEXTO}', chatbot.sem_acento(%s))) AS lex", (texto,)
    ).fetchone()
    return sorted(set(linha["lex"] or ()) - cfg.busca.ignorar_lexemas)


def tsquery_ou(lex: list[str]) -> str:
    """`'a' | 'b'` com os lexemas já normalizados (aspas e barras escapadas como na entrada de `tsquery`)."""
    return " | ".join("'" + x.replace("\\", "\\\\").replace("'", "''") + "'" for x in lex)


_SQL = """
WITH c AS (
  SELECT b.id,
         cardinality(ARRAY(SELECT unnest(%(lex)s::text[]) INTERSECT SELECT unnest(tsvector_to_array(b.tsv))))::real
           / cardinality(%(lex)s::text[]) AS cobertura,
         ts_rank_cd(b.tsv, %(tsq)s::tsquery) AS rank_ts
    FROM chatbot.trecho_buscavel b
   WHERE b.tsv @@ %(tsq)s::tsquery
), r AS (
  SELECT c.id, c.cobertura,
         row_number() OVER (ORDER BY c.cobertura DESC, c.rank_ts DESC, c.id) AS rank_texto
    FROM c WHERE c.cobertura >= %(minimo)s
   ORDER BY rank_texto LIMIT %(candidatos)s
), v AS (
  SELECT r.id, 1 - (vv.embedding <=> %(qv)s::vector) AS similaridade,
         row_number() OVER (ORDER BY vv.embedding <=> %(qv)s::vector, r.id) AS rank_vetor
    FROM r JOIN chatbot.vetor vv ON vv.trecho_id = r.id AND vv.geracao_id = %(g)s
)
SELECT b.id AS trecho_id, b.item_id, b.documento_versao_id, b.pagina, b.rotulo, b.texto, b.titulo, b.fonte_nome,
       b.capturado_em, b.url, r.cobertura, v.similaridade, r.rank_texto, v.rank_vetor,
       1.0 / (%(rrf_k)s + r.rank_texto) + coalesce(1.0 / (%(rrf_k)s + v.rank_vetor), 0) AS rrf
  FROM r JOIN chatbot.trecho_buscavel b ON b.id = r.id
  LEFT JOIN v ON v.id = r.id
 ORDER BY rrf DESC, r.rank_texto
"""


def buscar(
    con: psycopg.Connection, texto: str, cfg: ConfigChatbot, embedder: Embedder | None
) -> tuple[list[str], list[TrechoRecuperado]]:
    """Devolve (lexemas da pergunta, trechos recuperados já limitados a k e por documento)."""
    lex = lexemas(con, texto, cfg)
    if not lex:
        return lex, []
    g, qv = None, None
    if embedder is not None:
        g = embeddings.geracao(con, embedder, cfg.fatiador.versao)
        qv = embeddings.literal(embedder.vetor(lex))
    b = cfg.busca
    linhas = con.execute(
        _SQL,
        {"lex": lex, "tsq": tsquery_ou(lex), "minimo": b.cobertura_minima, "candidatos": b.candidatos,
         "qv": qv, "g": g, "rrf_k": b.rrf_k},
    ).fetchall()  # fmt: skip
    saida: list[TrechoRecuperado] = []
    por_doc: dict[UUID, int] = {}
    for linha in linhas:
        if por_doc.get(linha["item_id"], 0) >= b.max_por_documento:
            continue
        por_doc[linha["item_id"]] = por_doc.get(linha["item_id"], 0) + 1
        saida.append(TrechoRecuperado(**{**linha, "rrf": float(linha["rrf"])}))
        if len(saida) >= b.k_prompt:
            break
    return lex, saida
