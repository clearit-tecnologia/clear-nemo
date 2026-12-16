"""Montagem do Dashboard (`GET /`, spec 008): um `PainelDashboard` a partir das consultas, num retrato coerente.

`montar(con, ctx, hoje=...)` abre uma transação `REPEATABLE READ, READ ONLY`: "Atualizado em" e todos os blocos vêm
do mesmo instante (ADR-90). A ordem das Prioridades e dos cartões é regra explícita, em funções puras testáveis:

- D008-02: janela para frente (atrasados + hoje..hoje+7 dias corridos);
- D008-05 / ADR-96: ordem atrasada → diagnóstico que substitui outro aprovado ou ajustado (D008-12, D006-28) →
  prazo → relevância → criação (a mais antiga primeiro); (D008-02 e D008-05 validadas pelo fiscal em 15/12/2026.)
- D008-11: entre as ações vale a ordem sugerida da 006 (`revisao.ordem.ordenar`, a mesma do bloco "Plano de ação"):
  a 008 chama a função da 006 e só redistribui as ações nas posições que o ADR-96 deu a elas;
- D008-04: cartões pelos temas do Perfil vigente, os seis da spec primeiro e os demais na ordem do documento;
- D008-07: pendências de processamento só para administradoras (`RECLASSIFICAR`); leitura recebe `None`.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from datetime import date, timedelta
from math import inf
from typing import Any
from urllib.parse import quote, urlencode

import psycopg

from painel.acesso.contexto import ContextoAcesso
from painel.acesso.perfis import Permissao
from painel.dashboard import consultas
from painel.dashboard.modelos import (
    AcaoPlano,
    BeneficioZF,
    CartaoTema,
    ContagensFeed,
    DataLinha,
    Feeds,
    FilaRevisao,
    FonteSaude,
    ItemPendencia,
    ItemResumo,
    ItemSemVigencia,
    LinhaDoTempo,
    LinhaPrioridade,
    NovidadesTema,
    NovidadeTema,
    PaginaPendencia,
    PaginaPrioridades,
    PaginaVigencias,
    PaginaZonaFranca,
    PainelDashboard,
    Pendencias,
    PlanoAcao,
    Prioridades,
    ResumoDescartados,
    ResumoFeed,
    Saude,
    SinalizadoResumo,
    SugestaoZF,
    Temas,
    UltimoItem,
    ZonaFranca,
)
from painel.nucleo import tempo
from painel.nucleo.config import ConfiguracaoInvalida
from painel.relevancia import razoes as rrazoes
from painel.relevancia.consultas import ItemFeed, itens_por_id, texto_do_motivo
from painel.revisao import config as config_006
from painel.revisao import ordem as ordem_006

log = logging.getLogger(__name__)

JANELA_DIAS = 7
LIMITE_PRIORIDADES = 15
JANELA_VIGENCIAS = 30  # destaque da linha do tempo (spec §5.1 item 5)
LIMITE_VIGENCIAS_BLOCO = 10  # no Dashboard; `/vigencias` mostra tudo
LIMITE_SEM_VIGENCIA_BLOCO = 5
LIMITE_ZONA_FRANCA = 5  # itens da trilha e alterações da LC 214 no bloco; `/zona-franca` mostra todos
LIMITE_SUGESTOES_ZF = 3
LIMITE_PLANO = 8  # plano 008 §6.1, bloco 6
LIMITE_SINALIZADOS = 5  # plano 008 §6.1, bloco 7
AVISO_PLANO_INDISPONIVEL = "Plano de ação indisponível no momento (ver log)."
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
    """ADR-96 (D008-05): atrasadas primeiro; depois o diagnóstico que substitui outro aprovado ou ajustado; prazo
    crescente (sem prazo no fim); relevância (alta → baixa); criação (a mais antiga primeiro); por fim o id, para a
    ordem ser estável."""

    def chave(linha: LinhaPrioridade) -> tuple[Any, ...]:
        return (
            not linha.atrasada,
            not linha.substitui_anterior,
            linha.prazo is None,
            linha.prazo or date.max,
            _ORDEM_RELEVANCIA.get(linha.relevancia or "", 3),
            linha.criado_em is None,
            linha.criado_em.timestamp() if linha.criado_em else 0.0,
            linha.ref_id,
        )

    return sorted(linhas, key=chave)


def aplicar_ordem_acoes(linhas: Sequence[LinhaPrioridade], posicoes: Mapping[str, int]) -> list[LinhaPrioridade]:
    """D008-11: as ações ficam nas posições que o ADR-96 deu a elas, mas preenchidas na ordem sugerida da 006
    (`posicoes`: id da ação → posição). Itens e diagnósticos não mudam de lugar. Ação sem posição vai depois das que
    têm, na ordem que já tinha. Como a 006 também põe as atrasadas primeiro, nenhuma atrasada sai do grupo."""
    acoes = [ln for ln in linhas if ln.tipo == "acao"]
    na_ordem = iter(ln for _, ln in sorted(enumerate(acoes), key=lambda t: (posicoes.get(t[1].ref_id, inf), t[0])))
    return [next(na_ordem) if ln.tipo == "acao" else ln for ln in linhas]


def juntar_prioridades(
    itens: Sequence[LinhaPrioridade],
    diagnosticos: Sequence[LinhaPrioridade],
    acoes: Sequence[LinhaPrioridade],
    *,
    posicoes_acoes: Mapping[str, int] | None = None,
    limite: int | None = LIMITE_PRIORIDADES,
) -> tuple[list[LinhaPrioridade], int]:
    """Junta os três tipos, tira o item que já aparece como diagnóstico pendente, ordena (ADR-96 e, entre as ações,
    a ordem da 006) e corta no `limite` (`None`: lista completa, `/prioridades`). Devolve (linhas, total)."""
    com_diagnostico = {d.item_id for d in diagnosticos if d.item_id}
    todas = [i for i in itens if i.item_id not in com_diagnostico] + list(diagnosticos) + list(acoes)
    ordenadas = aplicar_ordem_acoes(ordenar_prioridades(todas), posicoes_acoes or {})
    return (ordenadas if limite is None else ordenadas[:limite]), len(ordenadas)


def ordenar_temas(temas: Mapping[str, str], padrao: Sequence[str] = TEMAS_PADRAO) -> list[tuple[str, str]]:
    """D008-04: os temas padrão presentes no Perfil vêm primeiro (na ordem de `padrao`), depois os demais na ordem
    do documento. `temas`: código → nome, na ordem do Perfil."""
    primeiros = [(c, temas[c]) for c in padrao if c in temas]
    return primeiros + [(c, n) for c, n in temas.items() if c not in padrao]


def href_tema(codigo: str) -> str:
    return "/feed?" + urlencode({"aba": "governo", "tema": codigo})


def href_novidades(codigo: str) -> str:
    """A contagem do cartão leva à lista dos mesmos itens (CA008-20)."""
    return f"/temas/{quote(codigo, safe='')}"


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
            href_novidades=href_novidades(codigo),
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
    substitui = bool(r.get("substitui_aprovado"))  # só com o anterior aprovado ou ajustado (D006-28)
    if substitui:
        motivo += " · substitui diagnóstico anterior"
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
        substitui_anterior=substitui,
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
RAZAO_SUBSTITUICAO = "Substitui um diagnóstico anterior já aprovado: confira o que mudou"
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
        if linha.substitui_anterior:
            razoes.insert(0, RAZAO_SUBSTITUICAO)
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


def ordem_sugerida_006(linhas: Sequence[Mapping[str, Any]], hoje: date) -> dict[str, ordem_006.Posicao]:
    """Chama a ordem sugerida da 006 (a mesma do bloco "Plano de ação", com a configuração da 006); não recalcula.
    A regra é por ação, então a ordem relativa das ações da janela é a mesma da lista completa. Se a 006 recusar
    os dados (esforço desconhecido, configuração inválida), as Prioridades seguem só o ADR-96 e isso vai ao log."""
    cfg = config_006().ordem
    try:
        posicoes = ordem_006.ordenar(
            [
                ordem_006.AcaoOrdenavel(
                    str(r.get("acao_id") or r["id"]),
                    r["prazo"],
                    r["esforco"],
                    r["status"],
                    r.get("criada_em") or r.get("criado_em"),
                )
                for r in linhas
            ],
            hoje,
            vence_em_breve_dias=cfg.vence_em_breve_dias,
            faixas_dias=cfg.faixas_urgencia_dias,
            regra_versao=cfg.regra_versao,
        )
    except (KeyError, ValueError, TypeError) as erro:
        log.error("dashboard: ordem sugerida da 006 indisponível", extra={"erro": type(erro).__name__})
        return {}
    return {p.acao_id: p for p in posicoes}


def _acoes(con: psycopg.Connection, hoje: date, ate: date) -> tuple[list[LinhaPrioridade], dict[str, int], str | None]:
    if not consultas.existe_acoes(con):
        log.warning("dashboard sem ações: revisao.acao_vigente ainda não existe", extra={"bloco": "prioridades"})
        return [], {}, AVISO_SEM_ACOES
    try:
        with con.transaction():  # savepoint: contrato divergente não derruba o retrato inteiro
            linhas = consultas.acoes_abertas_ate(con, ate)
    except (psycopg.errors.UndefinedColumn, psycopg.errors.UndefinedTable) as erro:
        log.error("dashboard: revisao.acao_vigente fora do contrato", extra={"erro": type(erro).__name__})
        return [], {}, AVISO_ACOES_INCOMPATIVEIS
    try:
        sugerida = ordem_sugerida_006(linhas, hoje)
    except ConfiguracaoInvalida as erro:
        log.error("dashboard: configuração da 006 inválida; ações só pelo ADR-96", extra={"erro": str(erro)})
        sugerida = {}
    acoes = []
    for r in linhas:
        linha = linha_acao(r, hoje)
        p = sugerida.get(linha.ref_id)
        acoes.append(replace(linha, motivo=f"Ordem do plano de ação: {p.motivo}") if p else linha)
    return acoes, {k: p.posicao for k, p in sugerida.items()}, None


def _com_razoes(con: psycopg.Connection, linhas: list[LinhaPrioridade], hoje: date) -> list[LinhaPrioridade]:
    """Só das linhas exibidas, numa consulta agregada (sem N+1)."""
    itens = itens_por_id(con, sorted({ln.item_id for ln in linhas if ln.item_id}))
    return [completar_razoes(ln, itens.get(ln.item_id or ""), hoje) for ln in linhas]


def prioridades(con: psycopg.Connection, hoje: date, *, completo: bool = False) -> Prioridades:
    """O bloco (até `LIMITE_PRIORIDADES`) ou, com `completo`, a lista inteira da página `/prioridades`."""
    ate = hoje + timedelta(days=JANELA_DIAS)
    itens = [linha_item(r, hoje) for r in consultas.itens_alta_na_janela(con, hoje, ate)]
    diags = [linha_diagnostico(r, hoje) for r in consultas.diagnosticos_pendentes(con)]
    acoes, posicoes, aviso = _acoes(con, hoje, ate)
    limite = None if completo else LIMITE_PRIORIDADES
    linhas, total = juntar_prioridades(itens, diags, acoes, posicoes_acoes=posicoes, limite=limite)
    linhas = _com_razoes(con, linhas, hoje)
    return Prioridades(linhas, total, total if completo else LIMITE_PRIORIDADES, JANELA_DIAS, aviso)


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


def novidades_tema(con: psycopg.Connection, codigo: str, *, hoje: date) -> NovidadesTema | None:
    """`/temas/{codigo}`: os itens contados no cartão, num retrato coerente (ADR-90). `None`: tema fora do Perfil
    vigente (a rota responde 404)."""
    from painel.referencia.perfil import LeitorPerfil, PerfilAusente

    with con.transaction():
        con.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        try:
            perfil = LeitorPerfil().vigente(con)
        except PerfilAusente:
            return None
        tema = perfil.temas.get(codigo)
        if tema is None:
            return None
        desde = hoje - timedelta(days=JANELA_DIAS - 1)
        linhas = consultas.novidades_do_tema(con, codigo, desde, hoje)
        itens = itens_por_id(con, [str(r["item_id"]) for r in linhas])
        novidades = [
            NovidadeTema(itens[str(r["item_id"])], r["versao_id"], r["versao_numero"], r["versao_capturada_em"])
            for r in linhas
            if str(r["item_id"]) in itens
        ]
        return NovidadesTema(
            codigo=codigo,
            nome=tema.nome,
            hoje=hoje,
            desde=desde,
            janela_dias=JANELA_DIAS,
            atualizacao=consultas.atualizacao(con),
            itens=novidades,
        )


def montar_linha_do_tempo(
    datas: Iterable[Mapping[str, Any]],
    sem_vigencia: Iterable[Mapping[str, Any]],
    total_sem_vigencia: int,
    hoje: date,
    *,
    completo: bool,
    janela_dias: int = JANELA_VIGENCIAS,
    limite_bloco: int = LIMITE_VIGENCIAS_BLOCO,
) -> LinhaDoTempo:
    """CA008-05: ordem cronológica (data, tipo, título, item); três seções pela distância de hoje. No bloco
    (`completo=False`) só os próximos, até `limite_bloco`; `total_proximos` conta todos."""
    linhas = sorted(
        (
            DataLinha(
                item_id=str(r["item_id"]),
                titulo=r["titulo"],
                href=f"/itens/{r['item_id']}",
                tipo_data=r["tipo_data"],
                data=r["data"],
                dias=(r["data"] - hoje).days,
                trecho=r.get("trecho"),
            )
            for r in datas
        ),
        key=lambda d: (d.data, d.tipo_data, d.titulo, d.item_id),
    )
    recentes = [d for d in linhas if -janela_dias <= d.dias < 0]
    proximos = [d for d in linhas if 0 <= d.dias <= janela_dias]
    depois = [d for d in linhas if d.dias > janela_dias]
    itens = [ItemSemVigencia(str(r["item_id"]), r["titulo"], f"/itens/{r['item_id']}") for r in sem_vigencia]
    return LinhaDoTempo(
        recentes=recentes if completo else [],
        proximos=proximos if completo else proximos[:limite_bloco],
        depois=depois if completo else [],
        nao_identificadas=itens,
        total_proximos=len(proximos),
        total_nao_identificadas=total_sem_vigencia,
        janela_dias=janela_dias,
        completo=completo,
    )


def linha_do_tempo(con: psycopg.Connection, hoje: date, *, completo: bool = False) -> LinhaDoTempo:
    desde = hoje - timedelta(days=JANELA_VIGENCIAS) if completo else hoje
    ate = None if completo else hoje + timedelta(days=JANELA_VIGENCIAS)
    datas = consultas.datas_da_linha_do_tempo(con, desde, ate)
    sem, total = consultas.vigencias_nao_identificadas(con, None if completo else LIMITE_SEM_VIGENCIA_BLOCO)
    return montar_linha_do_tempo(datas, sem, total, hoje, completo=completo)


def _item_resumo(r: Mapping[str, Any]) -> ItemResumo:
    return ItemResumo(
        item_id=str(r["item_id"]),
        titulo=r["titulo"],
        href=f"/itens/{r['item_id']}",
        relevancia=r["relevancia"],
        em_avaliacao=bool(r["em_avaliacao"]),
        sinal_buscar_ato=bool(r["sinal_buscar_ato"]),
        fonte_nome=r["fonte_nome"],
        publicado_em=r["publicado_em"],
    )


def _mapa_003(con: psycopg.Connection) -> tuple[int | None, list[BeneficioZF]]:
    """Mapa vigente pela função da 003; sem Mapa (base ainda não semeada), o bloco mostra só os itens."""
    from painel.referencia import mapa as mapa_003

    try:
        with con.transaction():  # savepoint: Mapa ausente não derruba o retrato inteiro
            vigente = mapa_003.mapa_vigente(con)
    except (TypeError, psycopg.errors.UndefinedTable) as erro:
        log.warning("dashboard sem Mapa de Benefícios", extra={"bloco": "zona_franca", "erro": type(erro).__name__})
        return None, []
    return vigente.revisao, [
        BeneficioZF(
            codigo=b.codigo,
            nome=b.nome,
            tributo=b.tributo,
            status=b.status,
            base_legal=b.base_legal,
            evidencia_verificada=b.evidencia_verificada,
            href=f"/mapa/beneficios/{quote(b.codigo, safe='')}",
        )
        for b in vigente.beneficios
    ]


def zona_franca(con: psycopg.Connection) -> ZonaFranca:
    """CA008-03: o Mapa da 003 (status e base legal de cada benefício), as sugestões de status pendentes, os itens
    da trilha e as alterações da LC 214 por capítulo. Só leitura: as decisões são na tela do Mapa."""
    from painel.referencia import consultas_web

    revisao, beneficios = _mapa_003(con)
    nomes = {b.codigo: b.nome for b in beneficios}
    sugestoes = [
        SugestaoZF(
            beneficio_codigo=r["beneficio_codigo"],
            beneficio_nome=nomes.get(r["beneficio_codigo"], r["beneficio_codigo"]),
            status_sugerido=r["status_sugerido"],
            item_titulo=r["item_titulo"],
            item_href=r["item_href"],
        )
        for r in consultas_web.sugestoes_pendentes(con)
    ]
    itens, total_itens = consultas.itens_zona_franca(con, alteracoes=False, limite=LIMITE_ZONA_FRANCA)
    alteracoes, total_alt = consultas.itens_zona_franca(con, alteracoes=True, limite=LIMITE_ZONA_FRANCA)
    return ZonaFranca(
        mapa_revisao=revisao,
        beneficios=beneficios,
        sugestoes=sugestoes[:LIMITE_SUGESTOES_ZF],
        total_sugestoes=len(sugestoes),
        itens=[_item_resumo(r) for r in itens],
        total_itens=total_itens,
        alteracoes=[_item_resumo(r) for r in alteracoes],
        total_alteracoes=total_alt,
        limite=LIMITE_ZONA_FRANCA,
    )


def montar_zona_franca(con: psycopg.Connection, *, hoje: date) -> PaginaZonaFranca:
    """`/zona-franca`: todos os itens contados no bloco, no mesmo retrato coerente (ADR-90)."""
    with con.transaction():
        con.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        alteracoes, _ = consultas.itens_zona_franca(con, alteracoes=True, limite=None)
        itens, _ = consultas.itens_zona_franca(con, alteracoes=False, limite=None)
        return PaginaZonaFranca(
            hoje=hoje,
            atualizacao=consultas.atualizacao(con),
            alteracoes=[_item_resumo(r) for r in alteracoes],
            itens=[_item_resumo(r) for r in itens],
        )


def montar_plano(acoes: Iterable[Mapping[str, Any]], ator: str, *, limite: int = LIMITE_PLANO) -> PlanoAcao:
    """`acoes`: a lista da 006 (`revisao.consultas.acoes`), já na ordem sugerida (abertas com `posicao`, depois as
    encerradas). A 008 não reordena: só corta, conta e separa as da acompanhante logada ("minhas ações")."""
    todas = list(acoes)
    abertas = [
        AcaoPlano(
            acao_id=str(a["id"]),
            descricao=a["descricao"],
            href=f"/acoes/{quote(str(a['id']), safe='')}",
            status=a["status"],
            executor=a.get("executor"),
            acompanhante=a.get("acompanhante"),
            prazo=a.get("prazo"),
            situacao_prazo=a.get("situacao_prazo"),
            posicao=a.get("posicao"),
            comece_por_aqui=bool(a.get("comece_por_aqui")),
            motivo=a.get("motivo"),
        )
        for a in todas
        if a.get("posicao") is not None
    ]
    minhas = [a for a in abertas if a.acompanhante == ator]
    por_status = {s: 0 for s in ("a_fazer", "em_andamento", "concluida", "cancelada")}
    for a in todas:
        por_status[a["status"]] = por_status.get(a["status"], 0) + 1
    return PlanoAcao(
        acoes=abertas[:limite],
        minhas=minhas[:limite],
        total_abertas=len(abertas),
        total_minhas=len(minhas),
        atrasadas=sum(1 for a in abertas if a.atrasada),
        por_status=por_status,
        limite=limite,
        href="/acoes",
        href_minhas="/acoes?" + urlencode({"acompanhante": ator}) if minhas else None,
    )


def plano_acao(con: psycopg.Connection, ctx: ContextoAcesso, hoje: date) -> PlanoAcao:
    """CA008-06: pela função da 006 (`revisao.consultas.acoes`), que aplica `revisao.ordem.ordenar`."""
    from painel.revisao import consultas as consultas_006

    vazio = montar_plano([], ctx.ator)
    if not consultas.existe_acoes(con):
        log.warning("dashboard sem ações: revisao.acao_vigente ainda não existe", extra={"bloco": "plano_acao"})
        return replace(vazio, aviso=AVISO_SEM_ACOES)
    try:
        with con.transaction():  # savepoint: contrato divergente não derruba o retrato inteiro
            acoes = consultas_006.acoes(con, hoje)
    except (psycopg.errors.UndefinedColumn, psycopg.errors.UndefinedTable, ConfiguracaoInvalida, ValueError) as erro:
        log.error("dashboard: plano de ação da 006 indisponível", extra={"erro": type(erro).__name__})
        return replace(vazio, aviso=AVISO_PLANO_INDISPONIVEL)
    return montar_plano(acoes, ctx.ator)


def descartados(con: psycopg.Connection, hoje: date) -> ResumoDescartados:
    """Bloco 7 (recolhido): contagem e os sinalizados mais urgentes, sem botões de decisão (ficam na aba da 004)."""
    total, total_sin, linhas = consultas.descartados(con, LIMITE_SINALIZADOS)
    return ResumoDescartados(
        total=total,
        total_sinalizados=total_sin,
        sinalizados=[
            SinalizadoResumo(
                item_id=str(r["item_id"]),
                titulo=r["titulo"],
                href=f"/itens/{r['item_id']}",
                data=r["sinalizacao_data"],
                tipo_data=r["sinalizacao_tipo_data"],
                dias=(r["sinalizacao_data"] - hoje).days if r["sinalizacao_data"] else None,
                relevancia_indicada=r["relevancia_indicada"],
            )
            for r in linhas
        ],
        limite=LIMITE_SINALIZADOS,
    )


def montar_vigencias(con: psycopg.Connection, *, hoje: date) -> PaginaVigencias:
    """`/vigencias`: a linha do tempo completa, no mesmo retrato coerente do Dashboard (ADR-90)."""
    with con.transaction():
        con.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        return PaginaVigencias(
            hoje=hoje, atualizacao=consultas.atualizacao(con), linha_do_tempo=linha_do_tempo(con, hoje, completo=True)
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
        # Toda contagem leva à lista que a compõe (CA008-17): os itens em `/pendencias/{tipo}`; as fontes, no bloco
        # de saúde desta página.
        links={
            **{tipo: f"/pendencias/{tipo}" for tipo in ROTULOS_PENDENCIA},
            "fontes_silenciosas": "#bloco-saude",
            "fontes_suspensas": "#bloco-saude",
        },
    )


ROTULOS_PENDENCIA = {
    "vigencia_nao_identificada": "Vigência não identificada",
    "classificacao_pendente": "Classificação pendente",
    "tipo_outro": "Tipo de documento “outro”",
    "linha_de_base_agrupada": "Linha de base agrupada",
    "extracao_falhou": "Falha na extração de texto",
    "diagnostico_falhou": "Falha na geração do diagnóstico",
}
_ROTULOS_MOTIVO_FILA = {k: v for k, v in ROTULOS_PENDENCIA.items() if k in consultas.MOTIVOS_FILA}


def montar_pendencia(con: psycopg.Connection, tipo: str, *, hoje: date) -> PaginaPendencia | None:
    """`/pendencias/{tipo}` (CA008-17): os itens contados na linha `tipo` do cartão; `None` se o tipo não existe."""
    if tipo not in ROTULOS_PENDENCIA:
        return None
    with con.transaction():
        con.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        linhas = consultas.itens_pendencia(con, tipo)
        return PaginaPendencia(
            hoje=hoje,
            atualizacao=consultas.atualizacao(con),
            tipo=tipo,
            rotulo=ROTULOS_PENDENCIA[tipo],
            itens=[
                ItemPendencia(
                    item_id=str(r["item_id"]),
                    titulo=r["titulo"] or "(sem título)",
                    href=f"/itens/{r['item_id']}",
                    detalhe=_ROTULOS_MOTIVO_FILA.get(r["detalhe"], r["detalhe"]) if r["detalhe"] else None,
                )
                for r in linhas
            ],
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


def montar_prioridades(con: psycopg.Connection, *, hoje: date) -> PaginaPrioridades:
    """`/prioridades`: a lista completa, no mesmo retrato coerente do Dashboard (ADR-90)."""
    with con.transaction():
        con.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        return PaginaPrioridades(
            hoje=hoje, atualizacao=consultas.atualizacao(con), prioridades=prioridades(con, hoje, completo=True)
        )


def montar(con: psycopg.Connection, ctx: ContextoAcesso, *, hoje: date) -> PainelDashboard:
    """Todos os blocos num retrato só. A conexão chega em autocommit e parada (fora de transação)."""
    with con.transaction():
        con.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        return PainelDashboard(
            hoje=hoje,
            atualizacao=consultas.atualizacao(con),
            presumidos=[],
            prioridades=prioridades(con, hoje),
            temas=temas(con, hoje),
            feed=Feeds(governo=resumo_feed(con, "governo"), mercado=resumo_feed(con, "mercado")),
            linha_do_tempo=linha_do_tempo(con, hoje),
            zona_franca=zona_franca(con),
            plano_acao=plano_acao(con, ctx, hoje),
            descartados=descartados(con, hoje),
            pendencias=pendencias(con) if ctx.pode(Permissao.RECLASSIFICAR) else None,
            saude=montar_saude(consultas.fontes_saude(con), consultas.fontes_silenciosas(con)),
        )
