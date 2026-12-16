"""Gravação do diagnóstico (plano 005 §5): pedido, versão 1 (origem `ia`), fundamentos, divergências, descartes,
sugestões de benefício e eventos `diagnostico.*`. Tudo imutável; SQL explícito.

O pedido de item complementar é recusado aqui (DIA-01) e, de novo, por gatilho no banco.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from painel.diagnostico.registro import Registro
from painel.diagnostico.validacao import Descarte, FundamentoValido
from painel.nucleo import eventos, logs
from painel.nucleo.eventos import esquemas

log = logging.getLogger(__name__)
ORIGEM_EVENTO = "diagnostico"


class ItemNaoOficial(ValueError):
    """Item complementar (ou inexistente) não gera diagnóstico (DIA-01, Princípio 1)."""


class RelevanciaSemDiagnostico(ValueError):
    """Só relevância `media` ou `alta` gera diagnóstico (RF29, CA005-02)."""


def criar_pedido(
    con: psycopg.Connection,
    *,
    item_id: str,
    relevancia: str,
    motivo: str,
    referencia_sla_em: datetime,
    agora: datetime,
    sla_min: int,
    chave_trabalho: str,
    documento_versao_id: int | None = None,
    avaliacao_id: str | None = None,
    solicitado_por: str | None = None,
    justificativa: str | None = None,
    linha_de_base: bool = False,
) -> str:
    if relevancia not in ("media", "alta"):
        raise RelevanciaSemDiagnostico(f"relevância {relevancia!r} não gera diagnóstico")
    papel = con.execute("SELECT papel FROM coleta.item WHERE id = %s", (item_id,)).fetchone()
    if papel is None or papel["papel"] != "oficial":
        raise ItemNaoOficial(f"o item {item_id} não é de fonte oficial; não gera diagnóstico")
    return str(
        con.execute(
            """INSERT INTO diagnostico.pedido (item_id, documento_versao_id, avaliacao_id, relevancia, motivo,
                 referencia_sla_em, limite_sla_em, solicitado_por, justificativa, chave_trabalho, linha_de_base,
                 criado_em)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
            (
                item_id,
                documento_versao_id,
                avaliacao_id,
                relevancia,
                motivo,
                referencia_sla_em,
                referencia_sla_em + timedelta(minutes=sla_min),
                solicitado_por,
                justificativa,
                chave_trabalho,
                linha_de_base,
                agora,
            ),
        ).fetchone()["id"]
    )


def carregar_pedido(con: psycopg.Connection, pedido_id: str) -> dict[str, Any] | None:
    return con.execute(
        """SELECT p.*, i.titulo, i.papel, d.id AS diagnostico_id
           FROM diagnostico.pedido p JOIN coleta.item i ON i.id = p.item_id
           LEFT JOIN diagnostico.diagnostico d ON d.pedido_id = p.id
           WHERE p.id = %s""",
        (pedido_id,),
    ).fetchone()


def registrar_descartes(
    con: psycopg.Connection,
    *,
    pedido_id: str,
    ia_chamada_id: int,
    tentativa: int,
    descartes: Iterable[Descarte],
    agora: datetime,
) -> int:
    n = 0
    for d in descartes:
        con.execute(
            """INSERT INTO diagnostico.descarte (pedido_id, ia_chamada_id, tentativa, escopo, motivo, detalhe,
                 criado_em) VALUES (%s, %s, %s, %s, %s, %s, %s)""",
            (
                pedido_id,
                ia_chamada_id,
                tentativa,
                d.escopo,
                d.motivo,
                logs.higienizar(d.detalhe) if d.detalhe else None,
                agora,
            ),
        )
        n += 1
    return n


@dataclass(frozen=True)
class NovaVersaoIA:
    pedido_id: str
    item_id: str
    registro: Registro
    fundamentos: list[FundamentoValido]
    prompt_versao: int
    schema_versao: int
    modelo: str
    adaptador: str
    ia_chamada_id: int
    perfil_versao: str | None
    mapa_versao: str | None
    regras_versao: str
    duracao_ms: int | None
    tentativas: int
    agora: datetime


def gravar_versao_ia(con: psycopg.Connection, n: NovaVersaoIA) -> tuple[str, str]:
    """Cria o diagnóstico e a versão 1. Devolve (diagnostico_id, versao_id)."""
    diag_id = str(
        con.execute(
            "INSERT INTO diagnostico.diagnostico (item_id, pedido_id, criado_em) VALUES (%s, %s, %s) RETURNING id",
            (n.item_id, n.pedido_id, n.agora),
        ).fetchone()["id"]
    )
    c = n.registro.colunas
    versao_id = str(
        con.execute(
            """INSERT INTO diagnostico.diagnostico_versao (diagnostico_id, numero, versao_anterior_id, origem, autor,
                 justificativa, conteudo, efeito, nivel, urgencia, esforco, confianca, baixa_confianca,
                 requer_juridico, requer_juridico_origem, destaque_contrato, vigencia_pendente, data_referencia,
                 rn19_aplicada, rn19_prazo_esgotado, tem_briefing, briefing_prazo_pendente, prompt_versao,
                 schema_versao, modelo, adaptador, ia_chamada_id, perfil_versao, mapa_versao, regras_versao,
                 duracao_ms, tentativas, criado_em)
               VALUES (%s, 1, NULL, 'ia', NULL, NULL, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                       %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
               RETURNING id""",
            (
                diag_id,
                Jsonb(n.registro.conteudo),
                c["efeito"],
                c["nivel"],
                c["urgencia"],
                c["esforco"],
                c["confianca"],
                c["baixa_confianca"],
                c["requer_juridico"],
                c["requer_juridico_origem"],
                c["destaque_contrato"],
                c["vigencia_pendente"],
                c["data_referencia"],
                c["rn19_aplicada"],
                c["rn19_prazo_esgotado"],
                c["tem_briefing"],
                c["briefing_prazo_pendente"],
                n.prompt_versao,
                n.schema_versao,
                n.modelo,
                n.adaptador,
                n.ia_chamada_id,
                n.perfil_versao,
                n.mapa_versao,
                n.regras_versao,
                n.duracao_ms,
                n.tentativas,
                n.agora,
            ),
        ).fetchone()["id"]
    )
    for f in n.fundamentos:
        con.execute(
            """INSERT INTO diagnostico.fundamento (versao_id, ordem, item_id, documento_versao_id, fonte_codigo, papel,
                 trecho, pagina) VALUES (%s, %s, %s, %s, %s, 'oficial', %s, %s)""",
            (versao_id, f.ordem, f.item_id, f.documento_versao_id, f.fonte_codigo, f.trecho, f.pagina),
        )
    for d in n.registro.divergencias:
        con.execute(
            """INSERT INTO diagnostico.divergencia (versao_id, campo, valor_ia, valor_regra, regra, termo, criado_em)
               VALUES (%s, %s, %s, %s, %s, %s, %s)""",
            (versao_id, d.campo, d.valor_ia, d.valor_regra, d.regra, d.termo, n.agora),
        )
    for b in n.registro.conteudo["beneficios_afetados"]:
        con.execute(
            """INSERT INTO diagnostico.sugestao_beneficio (versao_id, beneficio_codigo, status_sugerido, trecho,
                 item_id, criado_em) VALUES (%s, %s, %s, %s, %s, %s)""",
            (versao_id, b["beneficio_id"], b["status_sugerido"], b["trecho"], n.item_id, n.agora),
        )
    return diag_id, versao_id


def publicar_gerado(
    con: psycopg.Connection, *, pedido: dict[str, Any], diagnostico_id: str, versao_id: str, registro: Registro
) -> int:
    c = registro.colunas
    # preenchido pelo gatilho da 0021 no INSERT (diagnóstico anterior do mesmo item)
    anterior = con.execute(
        "SELECT substitui_diagnostico_id FROM diagnostico.diagnostico WHERE id = %s", (diagnostico_id,)
    ).fetchone()["substitui_diagnostico_id"]
    return eventos.publicar(
        con,
        esquemas.DiagnosticoGerado(
            item_id=str(pedido["item_id"]),
            diagnostico_id=diagnostico_id,
            versao_id=versao_id,
            pedido_id=str(pedido["id"]),
            relevancia=pedido["relevancia"],
            efeito=c["efeito"],
            nivel=c["nivel"],
            requer_juridico=c["requer_juridico"],
            baixa_confianca=c["baixa_confianca"],
            vigencia_pendente=c["vigencia_pendente"],
            tem_briefing=c["tem_briefing"],
            rn19_aplicada=c["rn19_aplicada"],
            qtd_sugestoes_beneficio=len(registro.conteudo["beneficios_afetados"]),
            linha_de_base=bool(pedido["linha_de_base"]),
            titulo=pedido["titulo"],
            substitui_diagnostico_id=str(anterior) if anterior else None,
        ),
        origem=ORIGEM_EVENTO,
        chave_agrupamento=f"diagnostico:{pedido['item_id']}",
    )


def publicar_falhou(con: psycopg.Connection, *, pedido: dict[str, Any], motivo: str, tentativas: int) -> int:
    return eventos.publicar(
        con,
        esquemas.DiagnosticoFalhou(
            item_id=str(pedido["item_id"]),
            pedido_id=str(pedido["id"]),
            motivo=motivo,
            tentativas=tentativas,
            titulo=pedido["titulo"],
        ),
        origem=ORIGEM_EVENTO,
        chave_agrupamento=f"diagnostico:{pedido['item_id']}",
    )
