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
    """Todos os diagnósticos vigentes `aguardando_revisao` (o prazo é a data de referência da versão vigente)."""
    return con.execute(
        f"""SELECT v.diagnostico_id, v.item_id, i.titulo, v.nivel, v.data_referencia, v.vigencia_pendente, v.demo,
                   v.criado_em
              FROM {_DIAG_VIGENTE} JOIN coleta.item i ON i.id = v.item_id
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


# ---- temas --------------------------------------------------------------------------------------------------


def contagens_por_tema(con: psycopg.Connection, desde: date, hoje: date) -> dict[str, dict[str, int]]:
    """Por tema, itens publicados entre `desde` e `hoje` (São Paulo), fora da linha de base: `novidades` (não
    descartados e fora de avaliação) e `em_avaliacao`."""
    linhas = con.execute(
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
