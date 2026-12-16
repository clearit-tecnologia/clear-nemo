"""Consultas do Dashboard: só leitura, pelas visões-contrato (coleta, classificação, relevância, diagnóstico e, se
existir, `revisao.acao_vigente`). Devolvem linhas (dicts); a montagem e a ordem ficam no `servico`.

Todas recebem o "hoje" de São Paulo explícito (`nucleo.tempo`), nunca o `now()` do banco, para que a tela e os
testes com relógio falso concordem. Itens de linha de base ficam fora de feeds, cartões e prioridades (D008-08).
"""

from __future__ import annotations

from datetime import date
from typing import Any

import psycopg

# Motivos de prazo da 004: com a data já passada, o item segue `alta` com a marca "prazo vencido" (D004-11).
MOTIVOS_DE_PRAZO = ["vigencia_proxima", "alteracao_vigencia_90d", "vigencia_365d"]
ESTADOS_ACAO_ABERTA = ["a_fazer", "em_andamento"]

# Mesma ordem do feed da 004 (relevância, data de referência, publicação).
_ORDEM_FEED = """
  CASE f.relevancia WHEN 'alta' THEN 0 WHEN 'media' THEN 1 WHEN 'baixa' THEN 2 ELSE 3 END,
  f.data_referencia ASC NULLS LAST, f.publicado_em DESC NULLS LAST, f.item_id"""

# Diagnóstico pendente = versão vigente cujo pedido está `aguardando_revisao` (a 006 redefine a situação).
_DIAG_VIGENTE = "diagnostico.vigente v JOIN diagnostico.situacao s ON s.pedido_id = v.pedido_id"
_DIAG_AGUARDANDO = "s.estado_revisao = 'aguardando_revisao'"


def atualizacao(con: psycopg.Connection) -> dict[str, Any]:
    linha = con.execute(
        "SELECT atualizado_em, ha_fonte_com_falha, fontes_com_falha FROM coleta.ultima_atualizacao"
    ).fetchone()
    return dict(linha) if linha else {"atualizado_em": None, "ha_fonte_com_falha": False, "fontes_com_falha": 0}


# ---- prioridades ------------------------------------------------------------------------------------------


def itens_alta_na_janela(con: psycopg.Connection, hoje: date, ate: date) -> list[dict[str, Any]]:
    """Itens oficiais `alta`, fora da linha de base, com a data de referência entre `hoje` e `ate` ou com prazo
    vencido (data passada e motivo de prazo)."""
    return con.execute(
        """SELECT f.item_id, f.titulo, f.relevancia, f.data_referencia, f.tipo_data, f.em_avaliacao,
                  f.motivo_principal, f.motivo_detalhe, f.motivo_termo, f.publicado_em, f.avaliado_em
             FROM relevancia.feed f
            WHERE f.papel = 'oficial' AND f.relevancia = 'alta' AND NOT f.linha_de_base
              AND (f.data_referencia BETWEEN %(hoje)s AND %(ate)s
                   OR (f.data_referencia < %(hoje)s AND f.motivos && %(motivos)s::text[]))""",
        {"hoje": hoje, "ate": ate, "motivos": MOTIVOS_DE_PRAZO},
    ).fetchall()


def diagnosticos_pendentes(con: psycopg.Connection) -> list[dict[str, Any]]:
    """Todos os diagnósticos vigentes `aguardando_revisao` (o prazo é a data de referência da versão vigente).
    `substitui_aprovado`: aponta para um diagnóstico anterior do item que estava aprovado ou ajustado (D008-12,
    D006-28); anterior aguardando ou descartado não conta como substituição."""
    return con.execute(
        f"""SELECT v.diagnostico_id, v.item_id, i.titulo, v.nivel, v.data_referencia, v.vigencia_pendente, v.demo,
                   v.criado_em, v.substitui_diagnostico_id,
                   coalesce(ant.estado_revisao IN ('aprovado', 'ajustado'), false) AS substitui_aprovado
              FROM {_DIAG_VIGENTE} JOIN coleta.item i ON i.id = v.item_id
              LEFT JOIN diagnostico.situacao ant ON ant.diagnostico_id = v.substitui_diagnostico_id
             WHERE {_DIAG_AGUARDANDO}"""
    ).fetchall()


def existe_acoes(con: psycopg.Connection) -> bool:
    """A visão `revisao.acao_vigente` é da 006; enquanto ela não existir, o bloco avisa (sem consultar)."""
    return con.execute("SELECT to_regclass('revisao.acao_vigente') IS NOT NULL AS existe").fetchone()["existe"]


def acoes_abertas_ate(con: psycopg.Connection, ate: date) -> list[dict[str, Any]]:
    """Ações abertas com prazo até `ate` (inclui as atrasadas). `SELECT a.*`: o id vem como `acao_id` (contrato do
    plano 008 §6.2) ou `id`; quem lê é o `servico`."""
    return con.execute(
        """SELECT a.*, i.titulo AS item_titulo, dv.nivel AS diag_nivel
             FROM revisao.acao_vigente a
             LEFT JOIN coleta.item i ON i.id = a.item_id
             LEFT JOIN diagnostico.vigente dv ON dv.diagnostico_id = a.diagnostico_id
            WHERE a.status = ANY(%(abertas)s::text[]) AND a.prazo IS NOT NULL AND a.prazo <= %(ate)s""",
        {"abertas": ESTADOS_ACAO_ABERTA, "ate": ate},
    ).fetchall()


# ---- linha do tempo de vigências (CA008-05) ----------------------------------------------------------------

# Datas tipadas da 002 de itens oficiais, fora da linha de base e não descartados pela 004 (item ainda sem
# avaliação entra). Notícia e proposição não definem vigência (Princípio 1).
_DATAS_DA_LINHA = """
  FROM classificacao.datas_vigentes d
  JOIN coleta.item i ON i.id = d.item_id
  LEFT JOIN relevancia.vigente r ON r.item_id = d.item_id
 WHERE i.papel = 'oficial' AND NOT i.linha_de_base AND r.relevancia_final IS DISTINCT FROM 'nao_se_aplica'"""
LIMITE_DATAS = 500  # proteção: a página completa nunca passa disto


def datas_da_linha_do_tempo(con: psycopg.Connection, desde: date, ate: date | None) -> list[dict[str, Any]]:
    """Datas de `desde` até `ate` (`None`: sem fim), em ordem cronológica."""
    return con.execute(
        f"""SELECT d.item_id, i.titulo, d.tipo_data, d.data, d.trecho
             {_DATAS_DA_LINHA}
               AND d.data >= %(desde)s AND (%(ate)s::date IS NULL OR d.data <= %(ate)s)
             ORDER BY d.data, d.tipo_data, i.titulo, d.item_id
             LIMIT %(limite)s""",
        {"desde": desde, "ate": ate, "limite": LIMITE_DATAS},
    ).fetchall()


def vigencias_nao_identificadas(con: psycopg.Connection, limite: int | None) -> tuple[list[dict[str, Any]], int]:
    """Itens oficiais na fila de revisão da 002 por vigência não identificada (fora da linha de base, que a fila
    agrupa à parte), os mais recentes primeiro. Devolve (itens até `limite`, total)."""
    filtro = """FROM classificacao.fila_revisao q JOIN coleta.item i ON i.id = q.item_id
               WHERE q.motivo = 'vigencia_nao_identificada' AND NOT q.linha_de_base AND i.papel = 'oficial'"""
    total = con.execute(f"SELECT count(*) AS n {filtro}").fetchone()["n"]
    itens = con.execute(
        f"""SELECT q.item_id, i.titulo, i.publicado_em {filtro}
             ORDER BY i.publicado_em DESC NULLS LAST, q.item_id LIMIT %(limite)s""",
        {"limite": limite if limite is not None else LIMITE_DATAS},
    ).fetchall()
    return itens, total


# ---- Zona Franca (CA008-03) --------------------------------------------------------------------------------

# O mesmo recorte da aba `zona_franca` do feed da 004 (trilha da fonte ou motivo da trilha), sem os descartados e
# sem a linha de base. Alteração da LC 214 por capítulo = item `alteracao_capitulo` da 001 na trilha.
_ZONA_FRANCA = """
  FROM relevancia.feed f
 WHERE (f.trilha = 'zona_franca' OR 'trilha_zona_franca' = ANY(f.motivos))
   AND NOT f.linha_de_base AND f.relevancia <> 'nao_se_aplica'"""
LIMITE_ZONA_FRANCA = 500


def itens_zona_franca(
    con: psycopg.Connection, *, alteracoes: bool, limite: int | None
) -> tuple[list[dict[str, Any]], int]:
    """Itens da trilha (`alteracoes`: só as alterações da LC 214 por capítulo; senão, os demais), na ordem do feed
    da 004. Devolve (itens até `limite`, total)."""
    filtro = f"{_ZONA_FRANCA} AND (f.natureza = 'alteracao_capitulo') = %(alteracoes)s"
    params = {"alteracoes": alteracoes}
    total = con.execute(f"SELECT count(*) AS n {filtro}", params).fetchone()["n"]
    itens = con.execute(
        f"""SELECT f.item_id, f.titulo, f.relevancia, f.em_avaliacao, f.sinal_buscar_ato, f.fonte_nome,
                   f.publicado_em {filtro}
             ORDER BY {_ORDEM_FEED} LIMIT %(limite)s""",
        params | {"limite": limite if limite is not None else LIMITE_ZONA_FRANCA},
    ).fetchall()
    return itens, total


# ---- descartados (spec 004 §5.4) ---------------------------------------------------------------------------


def descartados(con: psycopg.Connection, limite: int) -> tuple[int, int, list[dict[str, Any]]]:
    """(total de descartados, total com sinalização de prazo, os `limite` sinalizados mais urgentes). Mesma visão
    e mesma ordem da aba Descartados da 004."""
    k = con.execute(
        "SELECT count(*) AS total, count(*) FILTER (WHERE sinalizado) AS sinalizados FROM relevancia.descartados"
    ).fetchone()
    sinalizados = con.execute(
        """SELECT item_id, titulo, sinalizacao_data, sinalizacao_tipo_data, sinalizacao_dias, relevancia_indicada
             FROM relevancia.descartados WHERE sinalizado
            ORDER BY sinalizacao_dias ASC, avaliado_em DESC, item_id LIMIT %s""",
        (limite,),
    ).fetchall()
    return k["total"], k["sinalizados"], sinalizados


# ---- temas --------------------------------------------------------------------------------------------------


def contagens_por_tema(con: psycopg.Connection, desde: date, hoje: date) -> dict[str, dict[str, int]]:
    """Por tema, itens publicados entre `desde` e `hoje` (São Paulo), fora da linha de base: `novidades` (não
    descartados e fora de avaliação) e `em_avaliacao`."""
    linhas = con.execute(  # `novidades` com o mesmo critério da lista da contagem (`_NOVIDADE`)
        """SELECT t.tema,
                  count(*) FILTER (WHERE NOT f.em_avaliacao AND f.relevancia <> 'nao_se_aplica') AS novidades,
                  count(*) FILTER (WHERE f.em_avaliacao) AS em_avaliacao
             FROM relevancia.feed f CROSS JOIN LATERAL unnest(f.temas) AS t(tema)
            WHERE NOT f.linha_de_base
              AND (f.publicado_em AT TIME ZONE 'America/Sao_Paulo')::date BETWEEN %(desde)s AND %(hoje)s
            GROUP BY t.tema""",
        {"desde": desde, "hoje": hoje},
    ).fetchall()
    return {r["tema"]: {"novidades": r["novidades"], "em_avaliacao": r["em_avaliacao"]} for r in linhas}


# Novidade de um tema (cartão e lista da contagem, CA008-04/20): publicada na janela (São Paulo), fora da linha de
# base, não descartada e fora de avaliação. A contagem e a lista usam o mesmo filtro.
_NOVIDADE = """NOT f.linha_de_base AND NOT f.em_avaliacao AND f.relevancia <> 'nao_se_aplica'
  AND (f.publicado_em AT TIME ZONE 'America/Sao_Paulo')::date BETWEEN %(desde)s AND %(hoje)s"""


def novidades_do_tema(con: psycopg.Connection, tema: str, desde: date, hoje: date) -> list[dict[str, Any]]:
    """Os itens contados em `novidades` do cartão do tema, do mais recente ao mais antigo, com a última versão do
    documento (número, id e captura); manchete e proposição não têm documento (versão `None`)."""
    return con.execute(
        f"""SELECT f.item_id, f.publicado_em, dv.id AS versao_id, dv.numero AS versao_numero,
                   dv.capturado_em AS versao_capturada_em
              FROM relevancia.feed f
              LEFT JOIN LATERAL (SELECT v.id, v.numero, v.capturado_em
                                   FROM coleta.documento d JOIN coleta.documento_versao v ON v.documento_id = d.id
                                  WHERE d.item_id = f.item_id
                                  ORDER BY v.capturado_em DESC, v.id DESC LIMIT 1) dv ON true
             WHERE %(tema)s = ANY(f.temas) AND {_NOVIDADE}
             ORDER BY f.publicado_em DESC NULLS LAST, f.item_id""",
        {"tema": tema, "desde": desde, "hoje": hoje},
    ).fetchall()


def diagnosticos_pendentes_por_tema(con: psycopg.Connection) -> dict[str, int]:
    linhas = con.execute(
        f"""SELECT t.tema, count(*) AS n
              FROM {_DIAG_VIGENTE} JOIN classificacao.vigente c ON c.item_id = v.item_id
             CROSS JOIN LATERAL unnest(c.temas) AS t(tema)
             WHERE {_DIAG_AGUARDANDO}
             GROUP BY t.tema"""
    ).fetchall()
    return {r["tema"]: r["n"] for r in linhas}


def ultimo_item_por_tema(con: psycopg.Connection) -> dict[str, dict[str, Any]]:
    """Último item publicado (não descartado, fora da linha de base) de cada tema."""
    linhas = con.execute(
        """SELECT DISTINCT ON (t.tema) t.tema, f.item_id, f.titulo, f.publicado_em
             FROM relevancia.feed f CROSS JOIN LATERAL unnest(f.temas) AS t(tema)
            WHERE NOT f.linha_de_base AND f.relevancia <> 'nao_se_aplica'
            ORDER BY t.tema, f.publicado_em DESC NULLS LAST, f.item_id"""
    ).fetchall()
    return {r["tema"]: r for r in linhas}


# ---- feeds --------------------------------------------------------------------------------------------------


def resumo_feed(con: psycopg.Connection, papel: str, limite: int) -> tuple[dict[str, int], list[dict[str, Any]]]:
    """Contagens (alta/média/baixa fora de avaliação, em avaliação e linha de base) e os `limite` primeiros itens
    `alta`/`media` do feed do `papel` (oficial | complementar), na ordem do feed da 004."""
    contagens = con.execute(
        """SELECT count(*) FILTER (WHERE NOT f.linha_de_base AND NOT f.em_avaliacao AND f.relevancia = 'alta') AS alta,
                  count(*) FILTER (WHERE NOT f.linha_de_base AND NOT f.em_avaliacao AND f.relevancia = 'media')
                    AS media,
                  count(*) FILTER (WHERE NOT f.linha_de_base AND NOT f.em_avaliacao AND f.relevancia = 'baixa')
                    AS baixa,
                  count(*) FILTER (WHERE NOT f.linha_de_base AND f.em_avaliacao) AS em_avaliacao,
                  count(*) FILTER (WHERE f.linha_de_base AND f.relevancia <> 'nao_se_aplica') AS linha_de_base
             FROM relevancia.feed f WHERE f.papel = %s""",
        (papel,),
    ).fetchone()
    itens = con.execute(
        f"""SELECT f.item_id, f.titulo, f.relevancia, f.em_avaliacao, f.sinal_buscar_ato, f.fonte_nome,
                   f.publicado_em
              FROM relevancia.feed f
             WHERE f.papel = %s AND NOT f.linha_de_base AND f.relevancia IN ('alta', 'media')
             ORDER BY {_ORDEM_FEED} LIMIT %s""",
        (papel, limite),
    ).fetchall()
    return dict(contagens), itens


# ---- pendências de processamento (só administradoras) ------------------------------------------------------


def pendencias(con: psycopg.Connection) -> dict[str, Any]:
    fila = {"vigencia_nao_identificada": 0, "classificacao_pendente": 0, "tipo_outro": 0}
    linha_de_base = 0
    for r in con.execute(
        """SELECT motivo, count(*) FILTER (WHERE NOT linha_de_base) AS n,
                  count(*) FILTER (WHERE linha_de_base) AS base
             FROM classificacao.fila_revisao GROUP BY motivo"""
    ).fetchall():
        fila[r["motivo"]] = r["n"]
        linha_de_base += r["base"]
    extracao = con.execute(
        "SELECT count(*) AS n FROM classificacao.item_situacao WHERE situacao = 'extracao_falhou'"
    ).fetchone()["n"]
    # Pedido que falhou e ainda não tem diagnóstico mais novo para o mesmo item.
    diag_falhou = con.execute(
        """SELECT count(DISTINCT s.item_id) AS n FROM diagnostico.situacao s
            WHERE s.etapa = 'falhou'
              AND NOT EXISTS (SELECT 1 FROM diagnostico.diagnostico d
                               WHERE d.item_id = s.item_id AND d.criado_em > s.criado_em)"""
    ).fetchone()["n"]
    suspensas = con.execute(
        "SELECT count(*) AS n FROM coleta.fonte_saude WHERE ativa AND estado = 'suspensa'"
    ).fetchone()["n"]
    return {
        "fila": fila,
        "linha_de_base_agrupada": linha_de_base,
        "extracao_falhou": extracao,
        "diagnostico_falhou": diag_falhou,
        "fontes_silenciosas": len(fontes_silenciosas(con)),
        "fontes_suspensas": suspensas,
    }


_SQL_PENDENCIA = {
    # Mesmas fontes e filtros das contagens de `pendencias` (a contagem do cartão é o tamanho desta lista).
    "fila": """SELECT f.item_id, f.titulo, NULL::text AS detalhe FROM classificacao.fila_revisao f
                WHERE f.motivo = %s AND NOT f.linha_de_base ORDER BY f.titulo, f.item_id""",
    "linha_de_base_agrupada": """SELECT f.item_id, f.titulo, f.motivo AS detalhe FROM classificacao.fila_revisao f
                WHERE f.linha_de_base ORDER BY f.titulo, f.item_id, f.motivo""",
    "extracao_falhou": """SELECT s.item_id, i.titulo, s.ultima_falha AS detalhe
                FROM classificacao.item_situacao s JOIN coleta.item i ON i.id = s.item_id
               WHERE s.situacao = 'extracao_falhou' ORDER BY i.titulo, s.item_id""",
    "diagnostico_falhou": """SELECT DISTINCT ON (s.item_id) s.item_id, i.titulo, s.motivo AS detalhe
                FROM diagnostico.situacao s JOIN coleta.item i ON i.id = s.item_id
               WHERE s.etapa = 'falhou'
                 AND NOT EXISTS (SELECT 1 FROM diagnostico.diagnostico d
                                  WHERE d.item_id = s.item_id AND d.criado_em > s.criado_em)
               ORDER BY s.item_id, s.criado_em DESC""",
}
MOTIVOS_FILA = ("vigencia_nao_identificada", "classificacao_pendente", "tipo_outro")


def itens_pendencia(con: psycopg.Connection, tipo: str) -> list[dict[str, Any]]:
    """Os itens de uma linha do cartão "Pendências de processamento" (CA008-17). `tipo` já validado."""
    if tipo in MOTIVOS_FILA:
        return con.execute(_SQL_PENDENCIA["fila"], (tipo,)).fetchall()
    linhas = con.execute(_SQL_PENDENCIA[tipo]).fetchall()
    if tipo == "diagnostico_falhou":
        linhas.sort(key=lambda r: (r["titulo"] or "", str(r["item_id"])))
    return linhas


# ---- saúde da coleta --------------------------------------------------------------------------------------


def fontes_saude(con: psycopg.Connection) -> list[dict[str, Any]]:
    return con.execute(
        """SELECT codigo, nome, papel, estado, ultimo_sucesso_em, tipo_falha_atual, falhas_consecutivas,
                  limiar_estourado
             FROM coleta.fonte_saude WHERE ativa ORDER BY nome"""
    ).fetchall()


def fontes_silenciosas(con: psycopg.Connection) -> set[str]:
    """Fontes ativas, não suspensas, com evento `coleta.fonte_em_silencio` (vigia, D001-16) sem item novo depois
    dele. O silêncio é calculado pelo vigia; aqui só se lê o episódio em aberto."""
    linhas = con.execute(
        """SELECT DISTINCT s.codigo
             FROM nucleo.evento e
             JOIN coleta.fonte_saude s ON s.codigo = e.payload->>'fonte_codigo'
            WHERE e.tipo = 'coleta.fonte_em_silencio' AND s.ativa AND s.suspensa_desde IS NULL
              AND e.ocorrido_em > coalesce(s.ultimo_item_novo_em, '-infinity'::timestamptz)"""
    ).fetchall()
    return {r["codigo"] for r in linhas}
