"""Resumos diário e semanal do fiscal, montados a partir do estado das visões (spec 009 §5.1, plano 009 §6.3).

Na demo só existem as prévias (`previa = true`, chave `diario:<data>:previa` / `semanal:<aaaa-Www>:previa`): ficam no
painel com o selo "Prévia: ainda não enviado" e não geram entrega. Nenhum resumo traz conteúdo da IA (só títulos dos
itens da fonte e contagens) nem dado de cliente/fornecedor.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta
from typing import Any

import psycopg

from painel.alertas import corpo as c
from painel.alertas import lembretes
from painel.alertas.motor import NovoAlerta, gravar, url_painel
from painel.nucleo import tempo

log = logging.getLogger(__name__)
LIMITE_ITENS = 30


def _item(r: dict[str, Any], detalhe: str | None = None) -> c.ItemCorpo:
    return c.ItemCorpo(r["titulo"], url_painel(f"/itens/{r['item_id']}"), detalhe)


def _vigencia(ref: date | None) -> str:
    return f"vigência {tempo.formatar_data(ref)}" if ref else "vigência não identificada"


def _plural(n: int, um: str, varios: str) -> str:
    return f"{n} {um if n == 1 else varios}"


def _diagnosticos_pendentes(con: psycopg.Connection) -> list[dict[str, Any]]:
    return con.execute(
        """SELECT s.diagnostico_id, i.titulo FROM diagnostico.situacao s
            JOIN diagnostico.pedido p ON p.id=s.pedido_id JOIN coleta.item i ON i.id = s.item_id
            WHERE NOT p.linha_de_base AND s.estado_revisao = 'aguardando_revisao' ORDER BY s.criado_em LIMIT %s""",
        (LIMITE_ITENS,),
    ).fetchall()


def _secao_diagnosticos(con: psycopg.Connection, excluir: set[str] | None = None) -> c.Secao | None:
    diags = [r for r in _diagnosticos_pendentes(con) if not excluir or str(r["diagnostico_id"]) not in excluir]
    if not diags:
        return None
    itens = tuple(c.ItemCorpo(d["titulo"], url_painel(f"/revisao/diagnosticos/{d['diagnostico_id']}")) for d in diags)
    return c.Secao(f"Pré-diagnósticos aguardando revisão ({len(diags)})", itens=itens)


def _fontes(con: psycopg.Connection, inicio: datetime, fim: datetime, *, com_falha: bool) -> list[str]:
    linhas = []
    estados = ("suspensa", "com_falha") if com_falha else ("suspensa",)
    for r in con.execute(
        "SELECT nome, estado FROM coleta.fonte_saude WHERE ativa AND estado = ANY(%s) ORDER BY nome", (list(estados),)
    ).fetchall():
        situacao = "fonte suspensa (acesso bloqueado pelo site)" if r["estado"] == "suspensa" else "com falha"
        linhas.append(f"{r['nome']}: {situacao}")
    for r in con.execute(
        """SELECT DISTINCT payload->>'fonte_nome' AS nome FROM nucleo.evento
            WHERE tipo = 'coleta.fonte_em_silencio' AND ocorrido_em >= %s AND ocorrido_em < %s ORDER BY 1""",
        (inicio, fim),
    ).fetchall():
        linhas.append(f"{r['nome']}: sem item novo além do esperado (silêncio da fonte)")
    if com_falha:
        for r in con.execute(
            """SELECT DISTINCT payload->>'fonte_nome' AS nome FROM nucleo.evento
           WHERE tipo='coleta.sem_sucesso_24h' AND ocorrido_em >= %s AND ocorrido_em < %s""",
            (inicio, fim),
        ).fetchall():
            if not any(linha.startswith(f"{r['nome']}:") for linha in linhas):
                linhas.append(f"{r['nome']}: falha na semana")
    return linhas


def _acoes(con: psycopg.Connection, hoje: date, *, semanal: bool = False) -> c.Secao | None:
    acoes = lembretes.acoes_com_prazo(con, hoje)
    atrasadas = [a for a in acoes if a.situacao in ("atrasada", "escalar")]
    vencendo = []
    if semanal:
        from painel.revisao import consultas

        vencendo = [
            lembretes.AcaoPrazo(str(x["id"]), x["descricao"], x["prazo"], "aberta", None, None)
            for x in consultas.acoes(con, hoje, estado="abertas")
            if hoje <= x["prazo"] <= hoje + timedelta(days=7)
        ]
    itens = tuple(
        c.ItemCorpo(a.descricao, url_painel(a.link), f"prazo {tempo.formatar_data(a.prazo)}")
        for a in atrasadas + vencendo
    )
    if not itens:
        return None
    return c.Secao(f"Ações: {len(atrasadas)} atrasada(s), {len(vencendo)} vencendo", itens=itens[:LIMITE_ITENS])


def _contar_base(con, inicio, fim, secoes):
    total = con.execute(
        """SELECT count(*) AS n FROM relevancia.vigente WHERE linha_de_base
         AND criado_em >= %s AND criado_em < %s""",
        (inicio, fim),
    ).fetchone()["n"]
    if total:
        secoes.append(c.Secao("Linha de base", (f"{total} itens",)))


def gerar_previa_diaria(
    con: psycopg.Connection, dia: date, agora: datetime, *, previa: bool = True, desde: datetime | None = None
) -> str | None:
    """Prévia do resumo diário de `dia` (São Paulo). Sem conteúdo → None (o diário só sai se houver o que dizer)."""
    inicio = desde or tempo.local_para_utc(dia, time(0, 0))
    # `agora` antes do início do dia (semente da demo com dia fixo e relógio real): janela vazia, nunca invertida.
    fim = max(inicio, min(agora, tempo.local_para_utc(dia + timedelta(days=1), time(0, 0))))
    secoes: list[c.Secao] = []
    medias = con.execute(
        """SELECT v.item_id, i.titulo, v.data_referencia
             FROM relevancia.vigente v JOIN coleta.item i ON i.id = v.item_id
            WHERE v.relevancia_final = 'media' AND NOT v.linha_de_base AND v.criado_em >= %s AND v.criado_em < %s
            ORDER BY v.data_referencia NULLS LAST, i.titulo LIMIT %s""",
        (inicio, fim + timedelta(microseconds=1), LIMITE_ITENS),
    ).fetchall()
    if medias:
        secoes.append(
            c.Secao(
                f"Itens de relevância média ({len(medias)})",
                itens=tuple(_item(r, _vigencia(r["data_referencia"])) for r in medias),
            )
        )
    substitutos = con.execute(
        """SELECT e.id,e.payload->>'diagnostico_id' AS diagnostico,e.payload->>'titulo' AS titulo
          FROM nucleo.evento e JOIN nucleo.evento_consumo c ON c.evento_id=e.id
          WHERE c.consumidor='alertas' AND c.resultado='substituicao_diario'
            AND NOT (e.payload->>'linha_de_base')::boolean AND e.ocorrido_em<=%s
            AND NOT EXISTS (SELECT 1 FROM alertas.alerta_evento x JOIN alertas.alerta a ON a.id=x.alerta_id
              WHERE x.evento_id=e.id AND a.tipo_alerta='resumo_diario' AND NOT a.previa)
          ORDER BY e.id""",
        (fim,),
    ).fetchall()
    por_id = {x["diagnostico"]: x["titulo"] for x in substitutos}
    if por_id:
        itens = tuple(
            c.ItemCorpo(titulo, url_painel(f"/revisao/{diag}"), "substitui diagnóstico anterior")
            for diag, titulo in por_id.items()
        )
        secoes.append(c.Secao("Diagnósticos substitutos", itens=itens))
    if (s := _secao_diagnosticos(con, set(por_id))) is not None:
        secoes.append(s)
    sem_vigencia = con.execute(
        "SELECT count(*) AS n FROM classificacao.fila_revisao WHERE motivo = 'vigencia_nao_identificada'"
    ).fetchone()["n"]
    if sem_vigencia:
        secoes.append(
            c.Secao(
                "Vigência não identificada",
                (_plural(sem_vigencia, "item aguarda", "itens aguardam") + " revisão da data de vigência.",),
            )
        )
    if fontes := _fontes(con, inicio, fim + timedelta(microseconds=1), com_falha=False):
        secoes.append(c.Secao("Fontes", tuple(fontes)))
    decisoes = []
    if n := con.execute("SELECT count(*) AS n FROM referencia.sugestao_pendente").fetchone()["n"]:
        decisoes.append(
            _plural(
                n,
                "sugestão de status do Mapa de Benefícios aguarda",
                "sugestões de status do Mapa de Benefícios aguardam",
            )
            + " decisão."
        )
    if n := con.execute("SELECT count(*) AS n FROM referencia.carga_pendente").fetchone()["n"]:
        decisoes.append(_plural(n, "carga de referência aguarda", "cargas de referência aguardam") + " aprovação.")
    if decisoes:
        secoes.append(c.Secao("Decisões pendentes", tuple(decisoes)))
    if (s := _acoes(con, dia)) is not None:
        secoes.append(s)
    _contar_base(con, inicio, fim, secoes)
    if not secoes:
        log.info("resumo diário sem conteúdo; prévia não gerada", extra={"dia": dia.isoformat()})
        return None
    titulo = f"Resumo diário de {tempo.formatar_data(dia)}"
    corpo = c.renderizar(
        c.Dados(titulo=titulo, secoes=tuple(secoes), link=url_painel("/"), link_rotulo="Abrir o painel")
    )
    alerta_id, _ = gravar(
        con,
        NovoAlerta(
            tipo_alerta="resumo_diario",
            categoria="conteudo",
            lista="fiscal",
            chave_dedup=f"diario:{dia.isoformat()}" + (":previa" if previa else ""),
            titulo=titulo,
            corpo=corpo,
            link="/",
            resumo=f"{len(secoes)} seções",
            conteudo={"secoes": [s.titulo for s in secoes]},
            janela_inicio=inicio,
            janela_fim=fim,
            previa=previa,
        ),
        agora,
        evento_ids=[x["id"] for x in substitutos],
    )
    return alerta_id


def gerar_previa_semanal(
    con: psycopg.Connection, dia: date, agora: datetime, *, previa: bool = True, desde: datetime | None = None
) -> str:
    """Prévia do resumo semanal da semana ISO de `dia` (sempre gerada, mesmo vazia: prova de vida)."""
    ano, semana, _ = dia.isocalendar()
    inicio, fim = desde or agora - timedelta(days=7), agora + timedelta(microseconds=1)
    secoes: list[c.Secao] = []
    novidades = con.execute(
        """SELECT v.relevancia_final AS rel, count(*) AS n FROM relevancia.vigente v
            WHERE NOT v.linha_de_base AND v.criado_em >= %s AND v.criado_em < %s GROUP BY 1""",
        (inicio, fim),
    ).fetchall()
    cont = {r["rel"]: r["n"] for r in novidades}
    altas = con.execute(
        """SELECT v.item_id, i.titulo, v.data_referencia
             FROM relevancia.vigente v JOIN coleta.item i ON i.id = v.item_id
            WHERE v.relevancia_final = 'alta' AND NOT v.linha_de_base AND v.criado_em >= %s AND v.criado_em < %s
            ORDER BY v.data_referencia NULLS LAST LIMIT %s""",
        (inicio, fim, LIMITE_ITENS),
    ).fetchall()
    secoes.append(
        c.Secao(
            "Novidades da semana",
            (f"Alta: {cont.get('alta', 0)} · Média: {cont.get('media', 0)} · Baixa: {cont.get('baixa', 0)}",),
            tuple(_item(r, _vigencia(r["data_referencia"])) for r in altas),
        )
    )
    from painel.revisao import consultas

    primeiras = consultas.acoes(con, dia, estado="abertas")[:5]
    if primeiras:
        secoes.append(
            c.Secao(
                "Comece por aqui",
                itens=tuple(c.ItemCorpo(x["descricao"], url_painel(f"/acoes/{x['id']}")) for x in primeiras),
            )
        )
    proximas = con.execute(
        """SELECT v.item_id, i.titulo, v.data_referencia
             FROM relevancia.vigente v JOIN coleta.item i ON i.id = v.item_id
            WHERE NOT v.linha_de_base AND v.relevancia_final IN ('alta', 'media')
              AND v.data_referencia BETWEEN %s AND %s
            ORDER BY v.data_referencia LIMIT %s""",
        (dia, dia + timedelta(days=30), LIMITE_ITENS),
    ).fetchall()
    if proximas:
        secoes.append(
            c.Secao(
                "Vigências nos próximos 30 dias",
                itens=tuple(_item(r, _vigencia(r["data_referencia"])) for r in proximas),
            )
        )
    if (s := _secao_diagnosticos(con)) is not None:
        secoes.append(s)
    if (s := _acoes(con, dia, semanal=True)) is not None:
        secoes.append(s)
    _contar_base(con, inicio, fim, secoes)
    fontes = _fontes(con, inicio, fim, com_falha=True)
    secoes.append(c.Secao("Fontes", tuple(fontes) or ("Todas as fontes ativas sem falha.",)))
    titulo = f"Resumo semanal · semana {semana:02d}/{ano}"
    corpo = c.renderizar(
        c.Dados(titulo=titulo, secoes=tuple(secoes), link=url_painel("/"), link_rotulo="Abrir o painel")
    )
    alerta_id, _ = gravar(
        con,
        NovoAlerta(
            tipo_alerta="resumo_semanal",
            categoria="conteudo",
            lista="fiscal",
            chave_dedup=f"semanal:{ano}-W{semana:02d}" + (":previa" if previa else ""),
            titulo=titulo,
            corpo=corpo,
            link="/",
            resumo=f"Alta {cont.get('alta', 0)}, média {cont.get('media', 0)}, baixa {cont.get('baixa', 0)}",
            conteudo={"contagem": cont, "secoes": [s.titulo for s in secoes]},
            janela_inicio=inicio,
            janela_fim=agora,
            previa=previa,
        ),
        agora,
    )
    return alerta_id
