"""Busca híbrida da base do chatbot (plano 007 §5.4; versão da demo).

1. Lexemas da pergunta pelo mesmo `chatbot.painel_pt` (sem acento) do `tsvector` dos trechos; os de
   `busca.ignorar_lexemas` saem. Sem lexemas → nada recuperado ("não sei").
2. Candidatos: trechos de `chatbot.trecho_buscavel` com algum lexema (índice GIN). A visão (migração 0031) só traz a
   versão vigente de itens oficiais e os diagnósticos aprovados vigentes (D007-21, CA007-05); aqui só os trechos da
   versão do fatiador da configuração (troca de fatiador não duplica trechos). Trecho de norma com versão mais nova
   ainda sem texto é usado (a versão sem texto não tira a anterior) e fica registrado no log.
3. **Recuperado** = cobertura (fração dos lexemas da pergunta presentes no trecho) ≥ `busca.cobertura_minima`. Com o
   embedder `fixo` o vetor só mede essa mesma sobreposição, então o critério é o da cobertura; o limiar semântico do
   plano vale quando houver o modelo de embeddings real.
4. Ordem por RRF: posto textual (cobertura, `ts_rank_cd`) + posto vetorial (cosseno na geração ativa), cada um com
   `1/(rrf_k + posto)`. No máximo `max_por_documento` trechos por item (norma e diagnóstico contados à parte) e
   `k_prompt` no total.
5. Lote 2: com `busca.similaridade_minima` configurada (embeddings reais), trechos com cosseno ≥ o limiar também
   contam como recuperados, mesmo sem cobertura textual; a ordem passa a ser o RRF da união. `null` (padrão) = só o
   critério textual. PRESUMIDO(fis-d007-similaridade-minima): o limiar só será calibrado com o modelo real.
   O vetor da pergunta vem de `vetor_consulta`; se o serviço de embeddings falhar, a busca segue só no texto (log).
   A geração usada é a atual (modelo + fatiador): enquanto ela não tiver vetores, o ramo vetorial fica vazio.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

import psycopg

from painel.chatbot import CONFIG_TEXTO, ConfigChatbot, embeddings
from painel.chatbot.embeddings import Embedder, EmbeddingErro

log = logging.getLogger(__name__)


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
    rank_texto: int | None
    rank_vetor: int | None
    rrf: float
    origem: str = "norma"  # 'norma' | 'diagnostico'
    versao_numero: int | None = None
    versao_sha256: str | None = None
    documento_item_id: UUID | None = None  # item dono do documento (capítulo aponta para o documento do item-pai)
    diagnostico_id: UUID | None = None
    diagnostico_versao_id: UUID | None = None
    aprovado_por: str | None = None
    aprovado_em: datetime | None = None
    ha_versao_mais_nova_sem_texto: bool = False
    extracao_id: int | None = None  # norma: extração de onde saiu o trecho (texto arquivado, `texto_href`)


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
   WHERE b.tsv @@ %(tsq)s::tsquery AND b.fatiador_versao = %(fatiador)s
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
       1.0 / (%(rrf_k)s + r.rank_texto) + coalesce(1.0 / (%(rrf_k)s + v.rank_vetor), 0) AS rrf,
       b.origem, b.versao_numero, b.versao_sha256, b.documento_item_id, b.diagnostico_id, b.diagnostico_versao_id,
       b.aprovado_por, b.aprovado_em, b.ha_versao_mais_nova_sem_texto, b.extracao_id
  FROM r JOIN chatbot.trecho_buscavel b ON b.id = r.id
  LEFT JOIN v ON v.id = r.id
 ORDER BY rrf DESC, r.rank_texto
"""


_SQL_VETOR = """
SELECT b.id AS trecho_id, b.item_id, b.documento_versao_id, b.pagina, b.rotulo, b.texto, b.titulo, b.fonte_nome,
       b.capturado_em, b.url, 0.0::real AS cobertura, 1 - (vv.embedding <=> %(qv)s::vector) AS similaridade,
       NULL::bigint AS rank_texto, NULL::bigint AS rank_vetor, 0.0 AS rrf,
       b.origem, b.versao_numero, b.versao_sha256, b.documento_item_id, b.diagnostico_id, b.diagnostico_versao_id,
       b.aprovado_por, b.aprovado_em, b.ha_versao_mais_nova_sem_texto, b.extracao_id
  FROM chatbot.vetor vv JOIN chatbot.trecho_buscavel b ON b.id = vv.trecho_id
 WHERE vv.geracao_id = %(g)s AND b.fatiador_versao = %(fatiador)s
   AND 1 - (vv.embedding <=> %(qv)s::vector) >= %(smin)s
 ORDER BY vv.embedding <=> %(qv)s::vector, b.id
 LIMIT %(candidatos)s
"""


def _unir_por_vetor(textuais: list[dict], vetoriais: list[dict], rrf_k: int) -> list[dict]:
    """União dos candidatos textuais e vetoriais (similaridade ≥ limiar), com RRF recalculado na união."""
    por_id = {x["trecho_id"]: dict(x) for x in textuais}
    for x in vetoriais:
        if x["trecho_id"] in por_id:
            por_id[x["trecho_id"]]["similaridade"] = x["similaridade"]
        else:
            por_id[x["trecho_id"]] = dict(x)
    linhas = list(por_id.values())
    com_vetor = sorted((x for x in linhas if x["similaridade"] is not None), key=lambda x: (-x["similaridade"],
                                                                                           x["trecho_id"]))  # fmt: skip
    for posto, x in enumerate(com_vetor, start=1):
        x["rank_vetor"] = posto
    for x in linhas:
        x["rrf"] = (1.0 / (rrf_k + x["rank_texto"]) if x["rank_texto"] else 0.0) + (
            1.0 / (rrf_k + x["rank_vetor"]) if x["rank_vetor"] else 0.0
        )
    return sorted(linhas, key=lambda x: (-x["rrf"], x["rank_texto"] or 10**9, x["trecho_id"]))


def buscar(
    con: psycopg.Connection, texto: str, cfg: ConfigChatbot, embedder: Embedder | None
) -> tuple[list[str], list[TrechoRecuperado]]:
    """Devolve (lexemas da pergunta, trechos recuperados já limitados a k e por documento)."""
    lex = lexemas(con, texto, cfg)
    if not lex:
        return lex, []
    g, qv = None, None
    if embedder is not None:
        try:
            qv = embeddings.literal(embedder.vetor_consulta(texto, lex))
            g = embeddings.geracao(con, embedder, cfg.fatiador.versao)
        except EmbeddingErro as erro:
            log.warning("embeddings indisponíveis; busca só textual", extra={"erro": type(erro).__name__})
            g, qv = None, None
    b = cfg.busca
    params = {"lex": lex, "tsq": tsquery_ou(lex), "minimo": b.cobertura_minima, "candidatos": b.candidatos,
              "qv": qv, "g": g, "rrf_k": b.rrf_k, "fatiador": cfg.fatiador.versao,
              "smin": b.similaridade_minima}  # fmt: skip
    linhas = [dict(x) for x in con.execute(_SQL, params).fetchall()]
    if b.similaridade_minima is not None and qv is not None:
        linhas = _unir_por_vetor(linhas, con.execute(_SQL_VETOR, params).fetchall(), b.rrf_k)
    saida: list[TrechoRecuperado] = []
    por_doc: dict[tuple[str, UUID], int] = {}
    for linha in linhas:
        chave = (linha["origem"], linha["item_id"])  # o diagnóstico do item não ocupa a cota da norma
        if por_doc.get(chave, 0) >= b.max_por_documento:
            continue
        por_doc[chave] = por_doc.get(chave, 0) + 1
        saida.append(TrechoRecuperado(**{**linha, "rrf": float(linha["rrf"])}))
        if linha["ha_versao_mais_nova_sem_texto"]:
            log.warning(
                "trecho citado de versão anterior: há versão mais nova do documento ainda sem texto extraído",
                extra={"item_id": str(linha["item_id"]), "documento_versao_id": linha["documento_versao_id"]},
            )
        if len(saida) >= b.k_prompt:
            break
    return lex, saida
