"""Montagem do "Resumo do dia" (`GET /api/resumo-do-dia`): lê as visões das features num retrato coerente e entrega
os dados às funções puras de `frases`. Nada aqui chama IA.

- PRESUMIDO(prod-resumo-janela): a janela começa no `ultimo_uso_em` da sessão **anterior** da mesma pessoa
  (`ator_id`) em `acesso.sessao`; sem sessão anterior, nas últimas 24 h.
- A saudação usa o relógio injetável, no horário de São Paulo.
- Leitura numa transação `REPEATABLE READ, READ ONLY` (como o Dashboard): todos os blocos do mesmo instante.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

import psycopg

from painel.acesso.contexto import ContextoAcesso
from painel.acesso.perfis import Permissao
from painel.alertas import consultas as alertas_consultas
from painel.dashboard import consultas as dashboard_consultas
from painel.nucleo import tempo
from painel.nucleo.tempo import Relogio
from painel.relevancia.consultas import ItemFeed, itens_por_id
from painel.resumo_dia import frases as fr
from painel.web import presumidos
from painel.web.presumidos import Presumido

log = logging.getLogger(__name__)

PRESUMIDO_JANELA = "prod-resumo-janela"
presumidos.registrar(
    PRESUMIDO_JANELA,
    "Resumo do dia: conta o que mudou desde o último uso da sessão anterior da mesma pessoa; sem sessão anterior, "
    "as últimas 24 horas.",
)

JANELA_PADRAO = timedelta(hours=24)
LIMITE_LINHAS = 50  # por bloco; o resumo mostra no máximo `frases.MAX_FRASES`
ESTADOS_FALHA_FONTE = ("com_falha", "suspensa")


@dataclass(frozen=True)
class Contagens:
    """Números do resumo contados por consulta (não pelas frases), para o "2 revisões · 12 alertas" do front."""

    revisoes_pendentes: int
    acoes_atrasadas: int
    acoes_vencendo_7d: int
    alertas_nao_lidos: int
    normas_alta_novas: int


@dataclass(frozen=True)
class ResumoDia:
    saudacao: str
    nome: str
    gerado_em: datetime
    desde: datetime
    desde_ultima_visita: bool
    frases: list[fr.Frase]
    ha_mais: bool
    total_frases: int
    vazio_texto: str | None
    presumidos: list[Presumido]
    contagens: Contagens


# ---- janela -------------------------------------------------------------------------------------------------


def inicio_janela(con: psycopg.Connection, ctx: ContextoAcesso, agora: datetime) -> tuple[datetime, bool]:
    """PRESUMIDO(prod-resumo-janela). Devolve (início, veio da sessão anterior?)."""
    linha = con.execute(
        """SELECT s.ultimo_uso_em
             FROM acesso.sessao s JOIN acesso.sessao atual ON atual.id = %(sessao)s
            WHERE s.ator_id = %(ator_id)s AND s.id <> atual.id AND s.criada_em < atual.criada_em
            ORDER BY s.criada_em DESC
            LIMIT 1""",
        {"sessao": ctx.sessao_id, "ator_id": ctx.ator_id},
    ).fetchone()
    if linha is not None and linha["ultimo_uso_em"] < agora:
        return linha["ultimo_uso_em"], True
    return agora - JANELA_PADRAO, False


# ---- leituras -----------------------------------------------------------------------------------------------


def _ids_itens_novos(con: psycopg.Connection, desde: datetime) -> list[dict[str, Any]]:
    """Itens `alta` cuja avaliação vigente é da janela (fora da linha de base)."""
    return con.execute(
        """SELECT f.item_id::text AS item_id, f.avaliado_em
             FROM relevancia.feed f
            WHERE f.relevancia = 'alta' AND NOT f.linha_de_base AND f.avaliado_em >= %s
            ORDER BY f.avaliado_em DESC, f.item_id
            LIMIT %s""",
        (desde, LIMITE_LINHAS),
    ).fetchall()


def _vigencias(con: psycopg.Connection, hoje: date) -> list[dict[str, Any]]:
    return con.execute(
        """SELECT f.item_id::text AS item_id, f.titulo, f.data_referencia, f.tipo_data, f.relevancia
             FROM relevancia.feed f
            WHERE f.relevancia IN ('alta', 'media') AND NOT f.linha_de_base
              AND f.data_referencia BETWEEN %s AND %s
            ORDER BY f.data_referencia, f.item_id
            LIMIT %s""",
        (hoje, hoje + timedelta(days=fr.JANELA_PRAZO_DIAS), LIMITE_LINHAS),
    ).fetchall()


def _tramitacoes(con: psycopg.Connection, desde: datetime) -> list[dict[str, Any]]:
    """Eventos de tramitação relevantes capturados na janela (fora da linha de base), o mais recente por item."""
    return con.execute(
        """SELECT DISTINCT ON (t.item_id) t.item_id::text AS item_id, i.titulo, t.descricao, t.situacao,
                  t.ocorrido_em, i.papel, o.url, c.capturada_em, fv.nome AS fonte_nome
             FROM coleta.evento_tramitacao t
             JOIN coleta.captura c ON c.id = t.captura_id
             JOIN coleta.item i ON i.id = t.item_id
             JOIN coleta.ocorrencia o ON o.id = t.ocorrencia_id
             LEFT JOIN coleta.fonte_vigente fv ON fv.fonte_codigo = o.fonte_codigo
            WHERE t.relevante AND NOT c.linha_de_base AND c.capturada_em >= %s
            ORDER BY t.item_id, t.ocorrido_em DESC, t.id DESC
            LIMIT %s""",
        (desde, LIMITE_LINHAS),
    ).fetchall()


def _acoes(con: psycopg.Connection, sql: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    """Ações da 006; sem a visão (ou fora do contrato), o resumo segue sem elas, como o Dashboard."""
    if not dashboard_consultas.existe_acoes(con):
        return []
    try:
        with con.transaction():  # savepoint: contrato divergente não derruba o resumo
            return con.execute(sql, params).fetchall()
    except (psycopg.errors.UndefinedColumn, psycopg.errors.UndefinedTable) as erro:
        log.error("resumo do dia: revisao.acao_vigente fora do contrato", extra={"erro": type(erro).__name__})
        return []


def _acoes_abertas_dos_itens(con: psycopg.Connection, item_ids: Sequence[str]) -> dict[str, list[fr.AcaoAberta]]:
    if not item_ids:
        return {}
    linhas = _acoes(
        con,
        """SELECT a.id::text AS acao_id, a.item_id::text AS item_id, a.descricao, a.status, a.prazo
             FROM revisao.acao_vigente a
            WHERE a.item_id = ANY(%(itens)s::uuid[]) AND a.status = ANY(%(abertas)s::text[])""",
        {"itens": list(item_ids), "abertas": dashboard_consultas.ESTADOS_ACAO_ABERTA},
    )
    saida: dict[str, list[fr.AcaoAberta]] = {}
    for r in linhas:
        saida.setdefault(r["item_id"], []).append(fr.AcaoAberta(r["acao_id"], r["descricao"], r["status"], r["prazo"]))
    return saida


def _acoes_pendentes(con: psycopg.Connection, hoje: date) -> list[fr.AcaoPendente]:
    linhas = _acoes(
        con,
        """SELECT a.id::text AS acao_id, a.item_id::text AS item_id, a.descricao, a.status, a.prazo,
                  i.titulo AS item_titulo
             FROM revisao.acao_vigente a LEFT JOIN coleta.item i ON i.id = a.item_id
            WHERE a.status = ANY(%(abertas)s::text[]) AND a.prazo <= %(ate)s
            ORDER BY a.prazo, a.id
            LIMIT %(limite)s""",
        {
            "abertas": dashboard_consultas.ESTADOS_ACAO_ABERTA,
            "ate": hoje + timedelta(days=fr.JANELA_PRAZO_DIAS),
            "limite": LIMITE_LINHAS,
        },
    )
    return [
        fr.AcaoPendente(r["acao_id"], r["descricao"], r["status"], r["prazo"], r["item_id"], r["item_titulo"])
        for r in linhas
    ]


def contagens(con: psycopg.Connection, ctx: ContextoAcesso, *, hoje: date, desde: datetime) -> Contagens:
    """Mesmos critérios das frases (itens novos, revisão, ações e alertas), sem o corte de `LIMITE_LINHAS`."""
    normas = con.execute(
        """SELECT count(*) AS n FROM relevancia.feed f
            WHERE f.relevancia = 'alta' AND NOT f.linha_de_base AND f.avaliado_em >= %s""",
        (desde,),
    ).fetchone()["n"]
    acoes = _acoes(
        con,
        """SELECT count(*) FILTER (WHERE a.prazo < %(hoje)s) AS atrasadas,
                  count(*) FILTER (WHERE a.prazo BETWEEN %(hoje)s AND %(ate)s) AS vencendo
             FROM revisao.acao_vigente a
            WHERE a.status = ANY(%(abertas)s::text[])""",
        {
            "hoje": hoje,
            "ate": hoje + timedelta(days=fr.JANELA_PRAZO_DIAS),
            "abertas": dashboard_consultas.ESTADOS_ACAO_ABERTA,
        },
    )
    return Contagens(
        revisoes_pendentes=len(dashboard_consultas.diagnosticos_pendentes(con)),
        acoes_atrasadas=acoes[0]["atrasadas"] if acoes else 0,
        acoes_vencendo_7d=acoes[0]["vencendo"] if acoes else 0,
        alertas_nao_lidos=sum(alertas_consultas.nao_lidos_por_tipo(con, ctx.ator_id).values()),
        normas_alta_novas=normas,
    )


# ---- conversões ---------------------------------------------------------------------------------------------


def fonte_do_item(item: ItemFeed | None) -> fr.Fonte | None:
    if item is None:
        return None
    return fr.Fonte(item.fonte_nome, item.papel, item.url_fonte, item.capturado_em)


def item_novo(item: ItemFeed, avaliado_em: datetime, hoje: date) -> fr.ItemNovo:
    return fr.ItemNovo(
        item_id=item.item_id,
        titulo=item.titulo,
        razoes=list(item.razoes),
        trechos=list(item.trechos),
        fonte=fonte_do_item(item),
        avaliado_em_hoje=tempo.hoje_local_de(avaliado_em) == hoje,
        sinal_buscar_ato="sinal_buscar_ato" in item.marcas,
        diagnostico_id=str(item.diagnostico_id) if item.diagnostico_id else None,
        diagnostico_estado=item.diagnostico_estado,
    )


# ---- montagem -----------------------------------------------------------------------------------------------


def frases_do_banco(con: psycopg.Connection, ctx: ContextoAcesso, *, hoje: date, desde: datetime) -> list[fr.Frase]:
    novos = _ids_itens_novos(con, desde)
    vigencias = _vigencias(con, hoje)
    itens = itens_por_id(con, sorted({r["item_id"] for r in novos} | {r["item_id"] for r in vigencias}))
    acoes_por_item = _acoes_abertas_dos_itens(con, [r["item_id"] for r in vigencias])

    saida: list[fr.Frase | None] = []
    for r in novos:
        if r["item_id"] in itens:
            saida.append(fr.frase_item_novo(item_novo(itens[r["item_id"]], r["avaliado_em"], hoje)))
    for r in vigencias:
        item = itens.get(r["item_id"])
        v = fr.Vigencia(
            item_id=r["item_id"],
            titulo=r["titulo"],
            data=r["data_referencia"],
            tipo_data=r["tipo_data"],
            relevancia=r["relevancia"],
            fonte=fonte_do_item(item),
            trechos=list(item.trechos) if item else [],
            acoes=acoes_por_item.get(r["item_id"], []),
        )
        saida.append(fr.frase_vigencia(v, hoje))
    for r in _tramitacoes(con, desde):
        fonte = fr.Fonte(r["fonte_nome"], r["papel"], r["url"], r["capturada_em"])
        saida.append(
            fr.frase_tramitacao(
                fr.Tramitacao(r["item_id"], r["titulo"], r["descricao"], r["situacao"], r["ocorrido_em"], fonte)
            )
        )
    diags = [
        fr.DiagnosticoPendente(
            diagnostico_id=str(r["diagnostico_id"]),
            item_id=str(r["item_id"]),
            titulo=r["titulo"],
            data_referencia=r["data_referencia"],
            criado_em_dia=tempo.hoje_local_de(r["criado_em"]) if r["criado_em"] else None,
        )
        for r in dashboard_consultas.diagnosticos_pendentes(con)
    ]
    saida.append(fr.frase_revisao(diags, hoje, pode_revisar=ctx.pode(Permissao.REVISAR_DIAGNOSTICO)))
    saida.extend(fr.frase_acao(a, hoje) for a in _acoes_pendentes(con, hoje))
    saida.append(
        fr.frase_alertas(alertas_consultas.nao_lidos_por_tipo(con, ctx.ator_id), alertas_consultas.TIPOS_ROTULO)
    )
    falhas = [f["nome"] for f in dashboard_consultas.fontes_saude(con) if f["estado"] in ESTADOS_FALHA_FONTE]
    saida.append(fr.frase_coleta(falhas))
    return [f for f in saida if f is not None]


def montar(con: psycopg.Connection, ctx: ContextoAcesso, *, relogio: Relogio, todas: bool = False) -> ResumoDia:
    """A conexão chega em autocommit e parada (fora de transação). `todas`: sem o corte de `frases.MAX_FRASES`
    (o "Ver tudo")."""
    agora = relogio.agora()
    hoje = tempo.hoje_local_de(agora)
    with con.transaction():
        con.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        desde, da_sessao = inicio_janela(con, ctx, agora)
        exibidas, ha_mais, total = fr.organizar(
            frases_do_banco(con, ctx, hoje=hoje, desde=desde), None if todas else fr.MAX_FRASES
        )
        numeros = contagens(con, ctx, hoje=hoje, desde=desde)
    return ResumoDia(
        saudacao=fr.saudacao(tempo.para_local(agora)),
        nome=fr.primeiro_nome(ctx.nome, ctx.ator),
        gerado_em=agora,
        desde=desde,
        desde_ultima_visita=da_sessao,
        frases=exibidas,
        ha_mais=ha_mais,
        total_frases=total,
        vazio_texto=None if exibidas else fr.VAZIO_TEXTO,
        presumidos=[presumidos.PRESUMIDOS[PRESUMIDO_JANELA]],
        contagens=numeros,
    )
