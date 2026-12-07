"""Montagem do Dashboard (`GET /`, spec 008): um `PainelDashboard` a partir das consultas, num retrato coerente.

`montar(con, ctx, hoje=...)` abre uma transação `REPEATABLE READ, READ ONLY`: "Atualizado em" e todos os blocos vêm
do mesmo instante (ADR-90). A ordem das Prioridades e dos cartões é regra explícita, em funções puras testáveis:

- PRESUMIDO(fis-d008) D008-02: janela para frente (atrasados + hoje..hoje+7 dias corridos);
- PRESUMIDO(fis-d008) D008-05: ordem atrasada → prazo → relevância → criação (a mais antiga primeiro);
- D008-04: cartões pelos temas do Perfil vigente, os seis da spec primeiro e os demais na ordem do documento;
- D008-07: pendências de processamento só para administradoras (`RECLASSIFICAR`); leitura recebe `None`.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from datetime import date, timedelta
from typing import Any
from urllib.parse import urlencode

import psycopg

from painel.acesso.contexto import ContextoAcesso
from painel.acesso.perfis import Permissao
from painel.dashboard import consultas
from painel.dashboard.modelos import (
    CartaoTema,
    ContagensFeed,
    Feeds,
    FilaRevisao,
    FonteSaude,
    ItemResumo,
    LinhaPrioridade,
    PainelDashboard,
    Pendencias,
    Prioridades,
    ResumoFeed,
    Saude,
    Temas,
    UltimoItem,
)
from painel.nucleo import tempo
from painel.relevancia import razoes as rrazoes
from painel.relevancia.consultas import ItemFeed, itens_por_id, texto_do_motivo
from painel.web import presumidos

log = logging.getLogger(__name__)

PRESUMIDO = "fis-d008"
presumidos.registrar(
    PRESUMIDO,
    "Prioridades da semana: atrasados e o que vence nos próximos 7 dias corridos, na ordem atrasada → prazo → "
    "relevância → criação (D008-02 e D008-05).",
)

JANELA_DIAS = 7
LIMITE_PRIORIDADES = 15
ITENS_POR_FEED = 5
TEMAS_PADRAO = ("locacao", "notas_de_debito", "split_payment", "cclasstrib", "fornecedores_simples", "compras_publicas")
AVISO_SEM_ACOES = "Ações entram com a 006"
AVISO_ACOES_INCOMPATIVEIS = "Ações indisponíveis: a visão de ações não tem as colunas esperadas (ver log)."

_ORDEM_RELEVANCIA = {"alta": 0, "media": 1, "baixa": 2}
_ORDEM_ESTADO_FONTE = {"com_falha": 0, "suspensa": 1, "silenciosa": 2, "nunca_coletada": 3, "ok": 4}
ROTULOS_ESTADO_FONTE = {
    "ok": "Coletando",
    "com_falha": "Com falha",
    "suspensa": "Suspensa por bloqueio",
    "silenciosa": "Em silêncio",
    "nunca_coletada": "Nunca coletada",
}
FEEDS = {
    "governo": ("oficial", "Governo (fontes oficiais)"),
    "mercado": ("complementar", "Mercado (fontes complementares)"),
}


# ---- regras puras ----------------------------------------------------------------------------------------


def ordenar_prioridades(linhas: Iterable[LinhaPrioridade]) -> list[LinhaPrioridade]:
    """PRESUMIDO(fis-d008) D008-05: atrasadas primeiro; depois prazo crescente (sem prazo no fim); relevância
    (alta → baixa); criação (a mais antiga primeiro); por fim o id, para a ordem ser estável."""

    def chave(linha: LinhaPrioridade) -> tuple[Any, ...]:
        return (
            not linha.atrasada,
            linha.prazo is None,
            linha.prazo or date.max,
            _ORDEM_RELEVANCIA.get(linha.relevancia or "", 3),
            linha.criado_em is None,
            linha.criado_em.timestamp() if linha.criado_em else 0.0,
            linha.ref_id,
        )

    return sorted(linhas, key=chave)


def juntar_prioridades(
    itens: Sequence[LinhaPrioridade],
    diagnosticos: Sequence[LinhaPrioridade],
    acoes: Sequence[LinhaPrioridade],
    *,
    limite: int = LIMITE_PRIORIDADES,
) -> tuple[list[LinhaPrioridade], int]:
    """Junta os três tipos, tira o item que já aparece como diagnóstico pendente, ordena e corta no `limite`.
    Devolve (linhas exibidas, total antes do corte)."""
    com_diagnostico = {d.item_id for d in diagnosticos if d.item_id}
    todas = [i for i in itens if i.item_id not in com_diagnostico] + list(diagnosticos) + list(acoes)
    ordenadas = ordenar_prioridades(todas)
    return ordenadas[:limite], len(ordenadas)


def ordenar_temas(temas: Mapping[str, str], padrao: Sequence[str] = TEMAS_PADRAO) -> list[tuple[str, str]]:
    """D008-04: os temas padrão presentes no Perfil vêm primeiro (na ordem de `padrao`), depois os demais na ordem
    do documento. `temas`: código → nome, na ordem do Perfil."""
    primeiros = [(c, temas[c]) for c in padrao if c in temas]
    return primeiros + [(c, n) for c, n in temas.items() if c not in padrao]


def href_tema(codigo: str) -> str:
    return "/feed?" + urlencode({"aba": "governo", "tema": codigo})


def montar_temas(
    temas: Sequence[tuple[str, str]],
    contagens: Mapping[str, Mapping[str, int]],
    diag_pendentes: Mapping[str, int],
    ultimos: Mapping[str, Mapping[str, Any]],
    *,
    janela_dias: int = JANELA_DIAS,
) -> Temas:
    """Um cartão por tema, na ordem recebida; os sem novidades vão para `recolhidos`."""
    cartoes, recolhidos = [], []
    for codigo, nome in temas:
        k = contagens.get(codigo, {})
        u = ultimos.get(codigo)
        cartao = CartaoTema(
            codigo=codigo,
            nome=nome,
            novidades=int(k.get("novidades", 0)),
            em_avaliacao=int(k.get("em_avaliacao", 0)),
            diag_pendentes=int(diag_pendentes.get(codigo, 0)),
            ultimo=UltimoItem(u["titulo"], f"/itens/{u['item_id']}", u["publicado_em"]) if u else None,
            href_lista=href_tema(codigo),
        )
        (cartoes if cartao.novidades else recolhidos).append(cartao)
    return Temas(cartoes=cartoes, recolhidos=recolhidos, janela_dias=janela_dias)


# ---- linhas das prioridades ------------------------------------------------------------------------------


def _dias(prazo: date | None, hoje: date) -> int | None:
    return (prazo - hoje).days if prazo else None


def linha_item(r: Mapping[str, Any], hoje: date) -> LinhaPrioridade:
    prazo = r["data_referencia"]
    atrasada = prazo is not None and prazo < hoje
    motivo = texto_do_motivo(r["motivo_principal"], r.get("motivo_detalhe"), r.get("motivo_termo"))
    return LinhaPrioridade(
        tipo="item",
        ref_id=str(r["item_id"]),
        item_id=str(r["item_id"]),
        titulo=r["titulo"],
        href=f"/itens/{r['item_id']}",
        prazo=prazo,
        tipo_prazo=r.get("tipo_data"),
        dias_ate_prazo=_dias(prazo, hoje),
        atrasada=atrasada,
        relevancia=r["relevancia"],
        criado_em=r.get("avaliado_em") or r.get("publicado_em"),
        motivo=motivo + (" · prazo vencido" if atrasada else ""),
        em_avaliacao=bool(r.get("em_avaliacao")),
    )


def linha_diagnostico(r: Mapping[str, Any], hoje: date) -> LinhaPrioridade:
    prazo = r["data_referencia"]
    motivo = "Pré-diagnóstico aguardando revisão"
    if r.get("vigencia_pendente"):
        motivo += " · vigência a confirmar"
    return LinhaPrioridade(
        tipo="diagnostico",
        ref_id=str(r["diagnostico_id"]),
        item_id=str(r["item_id"]),
        item_href=f"/itens/{r['item_id']}",
        titulo=r["titulo"],
        href=f"/revisao/{r['diagnostico_id']}",
        prazo=prazo,
        tipo_prazo=None,  # data de referência da versão vigente (vigência ou produção)
        dias_ate_prazo=_dias(prazo, hoje),
        atrasada=prazo is not None and prazo < hoje,
        relevancia=r["nivel"],
        criado_em=r["criado_em"],
        motivo=motivo,
        status="aguardando_revisao",
        demo=bool(r.get("demo")),
    )


def linha_acao(r: Mapping[str, Any], hoje: date) -> LinhaPrioridade:
    """`r` vem de `SELECT a.*` em `revisao.acao_vigente` (006): o id pode vir como `acao_id` ou `id`."""
    acao_id = str(r.get("acao_id") or r["id"])
    prazo = r["prazo"]
    atrasada = prazo < hoje
    item_id = str(r["item_id"]) if r.get("item_id") else None
    return LinhaPrioridade(
        tipo="acao",
        ref_id=acao_id,
        item_id=item_id,
        item_href=f"/itens/{item_id}" if item_id else None,
        titulo=r.get("descricao") or r.get("item_titulo") or "Ação",
        href=f"/acoes/{acao_id}",
        prazo=prazo,
        tipo_prazo="prazo_acao",
        dias_ate_prazo=_dias(prazo, hoje),
        atrasada=atrasada,
        relevancia=r.get("diag_nivel"),  # a ação herda a prioridade do diagnóstico
        criado_em=r.get("criado_em") or r.get("criada_em"),
        motivo="Ação atrasada" if atrasada else "Prazo da ação na semana",
        status=r.get("status"),
        acompanhante=r.get("acompanhante"),
        origem_acao=r.get("origem"),
    )


MAX_RAZOES_LINHA = 2
ROTULO_ORIGEM_ACAO = {
    "ia": "Sugestão da IA",
    "regra_rn16": "Regra RN16 · jurídico",
    "regra_rn19": "Regra RN19 · fornecedor do sistema",
    "humano": "Incluída por pessoa",
}  # mesmos rótulos de `revisao.consultas.ROTULO_ORIGEM` (sem importar a 006 no Dashboard)


def completar_razoes(linha: LinhaPrioridade, item: ItemFeed | None, hoje: date) -> LinhaPrioridade:
    """Razões (até 2) e trecho de uma linha das Prioridades, por código. `item`: o item do feed (pode faltar)."""
    do_item = list(item.razoes) if item else []
    if linha.tipo == "diagnostico":
        espera = (hoje - tempo.hoje_local_de(linha.criado_em)).days if linha.criado_em else 0
        razoes = [rrazoes.razao_diagnostico(espera), *do_item[:1]]
    elif linha.tipo == "acao":
        razoes = [rrazoes.razao_acao(linha.dias_ate_prazo)] if linha.dias_ate_prazo is not None else []
        if linha.origem_acao:
            razoes.append(f"Origem: {ROTULO_ORIGEM_ACAO.get(linha.origem_acao, linha.origem_acao)}")
        razoes += do_item[:1]
    else:
        razoes = do_item or ([linha.motivo] if linha.motivo else [])
    trecho = item.trechos[0] if item and item.trechos else None
    return replace(linha, razoes=razoes[:MAX_RAZOES_LINHA], trecho=trecho)


# ---- blocos ---------------------------------------------------------------------------------------------


def _acoes(con: psycopg.Connection, hoje: date, ate: date) -> tuple[list[LinhaPrioridade], str | None]:
    if not consultas.existe_acoes(con):
        log.warning("dashboard sem ações: revisao.acao_vigente ainda não existe", extra={"bloco": "prioridades"})
        return [], AVISO_SEM_ACOES
    try:
        with con.transaction():  # savepoint: contrato divergente não derruba o retrato inteiro
            linhas = consultas.acoes_abertas_ate(con, ate)
    except (psycopg.errors.UndefinedColumn, psycopg.errors.UndefinedTable) as erro:
        log.error("dashboard: revisao.acao_vigente fora do contrato", extra={"erro": type(erro).__name__})
        return [], AVISO_ACOES_INCOMPATIVEIS
    return [linha_acao(r, hoje) for r in linhas], None


def _com_razoes(con: psycopg.Connection, linhas: list[LinhaPrioridade], hoje: date) -> list[LinhaPrioridade]:
    """Só das linhas exibidas, numa consulta agregada (sem N+1)."""
    itens = itens_por_id(con, sorted({ln.item_id for ln in linhas if ln.item_id}))
    return [completar_razoes(ln, itens.get(ln.item_id or ""), hoje) for ln in linhas]


def prioridades(con: psycopg.Connection, hoje: date) -> Prioridades:
    ate = hoje + timedelta(days=JANELA_DIAS)
    itens = [linha_item(r, hoje) for r in consultas.itens_alta_na_janela(con, hoje, ate)]
    diags = [linha_diagnostico(r, hoje) for r in consultas.diagnosticos_pendentes(con)]
    acoes, aviso = _acoes(con, hoje, ate)
    linhas, total = juntar_prioridades(itens, diags, acoes)
    linhas = _com_razoes(con, linhas, hoje)
    return Prioridades(linhas, total, LIMITE_PRIORIDADES, JANELA_DIAS, aviso)


def temas(con: psycopg.Connection, hoje: date) -> Temas:
    from painel.referencia.perfil import LeitorPerfil, PerfilAusente

    try:
        perfil = LeitorPerfil().vigente(con)
    except PerfilAusente:
        log.warning("dashboard sem cartões por tema: não há Perfil Fiscal vigente")
        return Temas([], [], JANELA_DIAS)
    ordem = ordenar_temas({c: t.nome for c, t in perfil.temas.items()})
    desde = hoje - timedelta(days=JANELA_DIAS - 1)
    return montar_temas(
        ordem,
        consultas.contagens_por_tema(con, desde, hoje),
        consultas.diagnosticos_pendentes_por_tema(con),
        consultas.ultimo_item_por_tema(con),
    )


def resumo_feed(con: psycopg.Connection, aba: str) -> ResumoFeed:
    papel, rotulo = FEEDS[aba]
    k, itens = consultas.resumo_feed(con, papel, ITENS_POR_FEED)
    return ResumoFeed(
        papel=aba,  # type: ignore[arg-type]
        rotulo=rotulo,
        href="/feed?" + urlencode({"aba": aba}),
        contagens=ContagensFeed(k["alta"], k["media"], k["baixa"], k["em_avaliacao"]),
        linha_de_base=k["linha_de_base"],
        itens=[
            ItemResumo(
                item_id=str(r["item_id"]),
                titulo=r["titulo"],
                href=f"/itens/{r['item_id']}",
                relevancia=r["relevancia"],
                em_avaliacao=bool(r["em_avaliacao"]),
                sinal_buscar_ato=bool(r["sinal_buscar_ato"]),
                fonte_nome=r["fonte_nome"],
                publicado_em=r["publicado_em"],
            )
            for r in itens
        ],
    )


def pendencias(con: psycopg.Connection) -> Pendencias:
    p = consultas.pendencias(con)
    return Pendencias(
        fila=FilaRevisao(**{k: p["fila"].get(k, 0) for k in FilaRevisao.__dataclass_fields__}),
        linha_de_base_agrupada=p["linha_de_base_agrupada"],
        extracao_falhou=p["extracao_falhou"],
        diagnostico_falhou=p["diagnostico_falhou"],
        fontes_silenciosas=p["fontes_silenciosas"],
        fontes_suspensas=p["fontes_suspensas"],
        # Só há destino para as fontes (bloco de saúde nesta página); as telas da fila da 002 e das falhas de
        # processamento ainda não existem.
        links={"fontes_silenciosas": "#bloco-saude", "fontes_suspensas": "#bloco-saude"},
    )


def montar_saude(linhas: Iterable[Mapping[str, Any]], silenciosas: set[str]) -> Saude:
    """Fontes com falha primeiro (depois suspensas, em silêncio, nunca coletadas e as saudáveis), por nome."""
    fontes = []
    for r in linhas:
        estado = "silenciosa" if r["estado"] == "ok" and r["codigo"] in silenciosas else r["estado"]
        fontes.append(
            FonteSaude(
                codigo=r["codigo"],
                nome=r["nome"],
                papel=r["papel"],
                estado=estado,
                estado_rotulo=ROTULOS_ESTADO_FONTE.get(estado, estado),
                ultimo_sucesso_em=r["ultimo_sucesso_em"],
                tipo_falha_atual=r["tipo_falha_atual"],
                falhas_consecutivas=r["falhas_consecutivas"] or 0,
                limiar_estourado=bool(r["limiar_estourado"]),
            )
        )
    fontes.sort(key=lambda f: (_ORDEM_ESTADO_FONTE.get(f.estado, 5), f.nome.casefold(), f.codigo))
    com_falha = sum(f.estado in ("com_falha", "suspensa") for f in fontes)
    return Saude(total=len(fontes), com_falha=com_falha, fontes=fontes)


def montar(con: psycopg.Connection, ctx: ContextoAcesso, *, hoje: date) -> PainelDashboard:
    """Todos os blocos num retrato só. A conexão chega em autocommit e parada (fora de transação)."""
    with con.transaction():
        con.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        return PainelDashboard(
            hoje=hoje,
            atualizacao=consultas.atualizacao(con),
            presumidos=[PRESUMIDO],
            prioridades=prioridades(con, hoje),
            temas=temas(con, hoje),
            feed=Feeds(governo=resumo_feed(con, "governo"), mercado=resumo_feed(con, "mercado")),
            pendencias=pendencias(con) if ctx.pode(Permissao.RECLASSIFICAR) else None,
            saude=montar_saude(consultas.fontes_saude(con), consultas.fontes_silenciosas(con)),
        )
