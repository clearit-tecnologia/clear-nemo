"""Indexação da base do chatbot (plano 007 §5.2, §6.1): texto extraído de itens OFICIAIS e diagnósticos aprovados →
trechos → vetores.

Idempotente e incremental: o trecho é único por (extração, versão do fatiador, ordem) ou (versão do diagnóstico,
versão do fatiador, ordem) e o vetor por (trecho, geração); rodar de novo só acrescenta o que falta. Complementar
nunca entra (Princípio 1, CA007-04): o indexador recusa e a migração 0020 tem um gatilho de defesa.

O que é buscável (versão vigente, diagnóstico não substituído) é decidido pela visão `chatbot.trecho_buscavel`
(migração 0031), não aqui: os trechos antigos ficam para o histórico.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass

import psycopg

from painel.chatbot import ConfigChatbot, Privacidade, embeddings, fatiador, privacidade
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
    return novos, _vetores(con, cfg, embedder, "extracao_id", e["id"])


def _vetores(con: psycopg.Connection, cfg: ConfigChatbot, embedder: Embedder | None, coluna: str, valor) -> int:
    """Vetores que faltam na geração ativa para os trechos de uma extração ou de uma versão de diagnóstico.
    Falha do serviço de embeddings sobe (`EmbeddingIndisponivel`, `DimensaoDivergente`): quem chama decide."""
    if embedder is None:
        return 0
    assert coluna in ("extracao_id", "diagnostico_versao_id")
    g = embeddings.geracao(con, embedder, cfg.fatiador.versao)
    faltam = con.execute(
        f"""SELECT t.id, t.texto, tsvector_to_array(t.tsv) AS lexemas FROM chatbot.trecho t
             WHERE t.{coluna} = %s AND t.fatiador_versao = %s
               AND NOT EXISTS (SELECT 1 FROM chatbot.vetor v WHERE v.trecho_id = t.id AND v.geracao_id = %s)
             ORDER BY t.ordem""",
        (valor, cfg.fatiador.versao, g),
    ).fetchall()
    if not faltam:
        return 0
    vetores = embedder.vetores_documentos([(t["texto"], t["lexemas"]) for t in faltam])
    for t, v in zip(faltam, vetores, strict=True):
        con.execute(
            "INSERT INTO chatbot.vetor (trecho_id, geracao_id, embedding) VALUES (%s, %s, %s::vector)",
            (t["id"], g, embeddings.literal(v)),
        )
    return len(faltam)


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


# ---- diagnósticos aprovados (CA007-05, CA007-08; D007-07, D007-11) ------------------------------------------------


def texto_diagnostico(conteudo: dict, catalogo: privacidade.Catalogo, cfg: Privacidade) -> str:
    """Texto indexado do diagnóstico: "como afeta" e as ações de "o que fazer", com CPF/CNPJ e nomes de clientes e
    fornecedores mascarados, como na pergunta (D007-08, D007-18): a resposta nunca identifica cliente ou fornecedor."""
    partes = [str(conteudo.get("como_afeta") or "").strip()]
    partes += [str(a.get("acao") or "").strip() for a in conteudo.get("o_que_fazer") or [] if isinstance(a, dict)]
    return privacidade.mascarar_pergunta("\n".join(p for p in partes if p), catalogo, cfg).texto


def indexar_diagnostico(
    con: psycopg.Connection,
    versao_id: str,
    cfg: ConfigChatbot,
    embedder: Embedder | None,
    *,
    catalogo: privacidade.Catalogo,
) -> tuple[int, int]:
    """Indexa a versão decidida de um diagnóstico aprovado ou ajustado. Outra decisão (ou nenhuma) → (0, 0).
    `catalogo`: nomes de clientes e fornecedores (`privacidade.catalogo`). Devolve (trechos novos, vetores novos)."""
    v = con.execute(
        """SELECT v.id, v.conteudo, d.item_id FROM diagnostico.diagnostico_versao v
             JOIN diagnostico.diagnostico d ON d.id = v.diagnostico_id
             JOIN revisao.decisao dc ON dc.diagnostico_id = d.id AND dc.versao_decidida_id = v.id
            WHERE v.id = %s AND dc.decisao IN ('aprovado', 'ajustado')""",
        (versao_id,),
    ).fetchone()
    if v is None:
        return 0, 0
    texto = texto_diagnostico(v["conteudo"], catalogo, cfg.privacidade)
    novos = 0
    for f in fatiador.fatiar([texto], cfg.fatiador) if texto else []:
        r = con.execute(
            """INSERT INTO chatbot.trecho (origem, item_id, diagnostico_versao_id, ordem, rotulo, texto, texto_sha256,
                 tokens_aprox, fatiador_versao)
               VALUES ('diagnostico', %s, %s, %s, %s, %s, %s, %s, %s)
               ON CONFLICT (diagnostico_versao_id, fatiador_versao, ordem) DO NOTHING""",
            (v["item_id"], v["id"], f.ordem, f.rotulo, f.texto, f.sha256, f.tokens_aprox, cfg.fatiador.versao),
        )
        novos += r.rowcount
    return novos, _vetores(con, cfg, embedder, "diagnostico_versao_id", v["id"])


def indexar_diagnosticos_aprovados(
    con: psycopg.Connection, cfg: ConfigChatbot, embedder: Embedder | None, *, catalogo: privacidade.Catalogo
) -> ResultadoIndexacao:
    """Indexa as versões decididas de todos os diagnósticos aprovados ou ajustados (substituídos também: a visão
    `trecho_buscavel` é quem os tira da busca). `extracoes` conta as versões de diagnóstico vistas."""
    ids = [
        str(r["versao_decidida_id"])
        for r in con.execute(
            """SELECT versao_decidida_id FROM revisao.decisao WHERE decisao IN ('aprovado', 'ajustado')
                ORDER BY decidido_em, id"""
        ).fetchall()
    ]
    trechos = vetores = 0
    for versao_id in ids:
        t, v = indexar_diagnostico(con, versao_id, cfg, embedder, catalogo=catalogo)
        trechos += t
        vetores += v
    log.info(
        "diagnósticos aprovados indexados no chatbot",
        extra={"diagnosticos": len(ids), "trechos_novos": trechos, "vetores_novos": vetores},
    )
    return ResultadoIndexacao(len(ids), trechos, vetores)


def vetorizar(con: psycopg.Connection, cfg: ConfigChatbot, embedder: Embedder | None, coluna: str, valor) -> int:
    """Vetores que faltam na geração atual (troca de modelo de embeddings; `painel chatbot revetorizar`)."""
    return _vetores(con, cfg, embedder, coluna, valor)


def pendentes_vetorizacao(con: psycopg.Connection, cfg: ConfigChatbot, embedder: Embedder) -> list[tuple[str, str]]:
    """(origem `ext`|`diag`, id) das extrações e versões de diagnóstico com trecho sem vetor na geração atual."""
    g = embeddings.geracao(con, embedder, cfg.fatiador.versao)
    linhas = con.execute(
        """SELECT DISTINCT CASE WHEN t.extracao_id IS NOT NULL THEN 'ext' ELSE 'diag' END AS origem,
                  coalesce(t.extracao_id::text, t.diagnostico_versao_id::text) AS id
             FROM chatbot.trecho t
            WHERE t.fatiador_versao = %s
              AND NOT EXISTS (SELECT 1 FROM chatbot.vetor v WHERE v.trecho_id = t.id AND v.geracao_id = %s)
            ORDER BY 1, 2""",
        (cfg.fatiador.versao, g),
    ).fetchall()
    return [(x["origem"], x["id"]) for x in linhas]
