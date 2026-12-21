"""Consultas das telas do filtro de relevância (feed, Descartados e detalhe do item). Só leitura, pelas visões.

Ordem do feed (decidida por código, nunca pela IA): relevância (alta → baixa), `data_referencia` crescente com as
sem data no fim, e `publicado_em` decrescente. A Sugestão da IA vem junto do item, mas **não** entra na ordem nem
na relevância (D004-13).

Abas (`aba`): `todos`, `oficiais` (ou `governo`), `complementares` (ou `mercado`) e `zona_franca`. `tema`:
código de tema do perfil (filtra pela classificação vigente). `baixa` fica recolhida, numa lista à parte (D004-02).

Filtros da spec 008 (D008-13, CA008-14, CA008-22; T03): `fonte` (código do catálogo), `relevancia` (alta, media ou
baixa) e `efeito` (do diagnóstico **aprovado ou ajustado**; só faz sentido nas abas oficiais). O item também traz o
efeito e as pendências do aprovado, o selo do Congresso (proposição: situação e último evento relevante) e, nos
complementares, se o ato oficial já foi encontrado (`coleta.vinculo`) ou ainda está sendo buscado.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from typing import Any

import psycopg

from painel.relevancia import config as rconfig
from painel.relevancia import manchete as rmanchete
from painel.relevancia import razoes as rrazoes

log = logging.getLogger(__name__)

ABAS = ("todos", "oficiais", "complementares", "zona_franca", "governo", "mercado")  # governo/mercado: abas da tela
ABAS_OFICIAIS = ("oficiais", "governo")
NIVEIS_FILTRO = ("alta", "media", "baixa")
EFEITOS = ("positivo", "negativo", "misto", "neutro", "a_avaliar")
ESTADOS_APROVADOS = ("aprovado", "ajustado")
MARCAS = ("trilha_zona_franca", "sinal_buscar_ato", "prazo_vencido", "reavaliacao_diaria", "em_avaliacao")

_ORDEM_SQL = """
  CASE f.relevancia WHEN 'alta' THEN 0 WHEN 'media' THEN 1 WHEN 'baixa' THEN 2 ELSE 3 END,
  f.data_referencia ASC NULLS LAST, f.publicado_em DESC NULLS LAST, f.item_id"""

_TEXTO_MOTIVO = {
    "lei_da_reforma": rrazoes.FRASE_LEI_DA_REFORMA,
    "trilha_zona_franca": "Trilha Zona Franca",
    "exclusao": "Fora do interesse (exclusão)",
    "sem_termos_da_reforma": "Sem termos da reforma tributária",
    "camada2": "Avaliação da IA com trecho da norma",
    "vigencia_proxima": "Vigência em até 30 dias (RN22)",
    "alteracao_vigencia_90d": "Alteração estrutural com vigência em até 90 dias (RN10)",
    "vigencia_365d": "Vigência em até 365 dias (RN10)",
    "reclassificacao_humana": "Reclassificado pelo time fiscal",
    "reforco_zona_franca": "Termo da Zona Franca sem termo territorial (reforço)",
}


class ConsultaInvalida(ValueError):
    pass


@dataclass(frozen=True)
class SugestaoIA:
    atencao: str  # prioritaria | normal
    justificativa: str
    trechos: list[str]
    demo: bool  # gerada com respostas gravadas (adaptador fixo): a tela mostra o selo "demo"


@dataclass(frozen=True)
class ItemFeed:
    item_id: str
    titulo: str
    papel: str  # oficial | complementar
    fonte_nome: str | None
    url_fonte: str | None
    trilha: str
    publicado_em: datetime | None
    relevancia: str
    motivo_codigo: str
    motivo_texto: str
    data_referencia: date | None
    tipo_data: str | None
    dias_ate_data: int | None
    marcas: list[str] = field(default_factory=list)
    presumidos: list[str] = field(default_factory=list)
    sugestao_ia: SugestaoIA | None = None
    # "Você precisa ver isso porque…": montados por código (`razoes.py`), nunca pela IA
    razoes: list[str] = field(default_factory=list)  # 1 a 3 frases, a principal primeiro
    trechos: list[str] = field(default_factory=list)  # até 2 citações literais da fonte
    fonte_orgao: str | None = None  # nome curto da fonte ("Receita RTC — Legislação" → "Receita RTC")
    capturado_em: datetime | None = None  # primeira ocorrência do item
    diagnostico_id: uuid.UUID | None = None
    diagnostico_estado: str | None = None  # aguardando_revisao | aprovado | ajustado | descartado
    natureza: str | None = None  # documento | manchete | proposicao | ...
    # Só de item oficial com diagnóstico aprovado ou ajustado (RN11, RN12; CA008-14); senão None / [].
    efeito: str | None = None
    pendencias_efeito: list[str] = field(default_factory=list)
    # Complementar: "encontrado" (vínculo com item oficial) ou "buscando"; oficial: None (CA008-02).
    ato_oficial: str | None = None
    ato_oficial_item_id: str | None = None
    congresso: Congresso | None = None  # proposição da Câmara ou do Senado (CA008-15)
    # Manchete e impacto escritos pela IA (PRESUMIDO(fis-d004-manchete-ia)); a tela rotula "Resumo gerado pela IA".
    manchete: str | None = None
    impacto: str | None = None
    manchete_origem: str | None = None  # "IA" quando há manchete ou impacto


@dataclass(frozen=True)
class Congresso:
    """Proposição: "Congresso — ainda não é norma", a situação atual e o último evento de tramitação relevante."""

    situacao: str | None
    evento: str | None
    evento_em: datetime | None


@dataclass(frozen=True)
class Paginacao:
    pagina: int
    por_pagina: int
    total: int

    @property
    def paginas(self) -> int:
        return max(1, -(-self.total // self.por_pagina))

    @property
    def tem_anterior(self) -> bool:
        return self.pagina > 1

    @property
    def tem_proxima(self) -> bool:
        return self.pagina < self.paginas


@dataclass(frozen=True)
class Feed:
    principais: list[ItemFeed]
    baixa: list[ItemFeed]
    contagens: dict[str, int]
    paginacao: Paginacao


@dataclass(frozen=True)
class ItemDescartado:
    item_id: str
    avaliacao_id: str
    numero: int
    titulo: str
    papel: str
    fonte_nome: str | None
    camada: str
    motivo_codigo: str
    motivo: str  # rótulo exibido: exclusao:combustiveis, sem_termos_da_reforma...
    motivo_texto: str
    regra: str | None
    termo: str | None
    trecho: str | None
    justificativa: str | None  # camada 2: texto da IA
    avaliado_em: datetime
    linha_de_base: bool
    sinalizacao: dict[str, Any] | None  # ver `_sinalizacao`
    relevancia: str = "nao_se_aplica"


@dataclass(frozen=True)
class Descartados:
    sinalizados: list[ItemDescartado]
    descartados: list[ItemDescartado]
    paginacao: Paginacao


@dataclass(frozen=True)
class DetalheItem:
    item: ItemFeed
    avaliacao: dict[str, Any]
    motivos: list[dict[str, Any]]  # codigo, texto, regra, detalhe, termo, trecho, pagina, data
    trechos_ia: list[str]
    classificacao: dict[str, Any]
    historico: list[dict[str, Any]]
    sinalizacao: dict[str, Any] | None
    sugestao_ia: SugestaoIA | None


# ---- montagem ----------------------------------------------------------------------------------


def texto_do_motivo(codigo: str, detalhe: str | None = None, termo: str | None = None) -> str:
    base = _TEXTO_MOTIVO.get(codigo, codigo)
    if codigo == "exclusao" and detalhe:
        return f"{base}: {detalhe}" + (f" (termo “{termo}”)" if termo else "")
    if codigo == "trilha_zona_franca":
        if detalhe and detalhe.startswith("fonte:"):
            return f"{base}: fonte da trilha"
        if termo:
            return f"{base}: termo “{termo}”"
    return base


_REGRA_TEXTO = {
    "RN22": "vigência em até 30 dias",
    "RN10_90d": "alteração estrutural com vigência em até 90 dias",
}


def _sinalizacao(*, regra, relevancia_indicada, data_referencia, tipo_data, trecho_data, pagina, dias,
                 motivo_descarte) -> dict[str, Any]:  # fmt: skip
    """Sinalização de prazo no formato do componente `aviso_sinalizacao` (só tela; nunca evento)."""
    return {
        "regra": regra,
        "regra_texto": _REGRA_TEXTO.get(regra, regra),
        "relevancia_indicada": relevancia_indicada,
        "data_referencia": data_referencia,
        "tipo_data": tipo_data,
        "dias_ate_data": dias,  # contado no dia da avaliação que sinalizou
        "trecho_data": trecho_data,
        "pagina": pagina,
        "motivo_descarte": motivo_descarte,
    }


def _sugestao(linha: dict[str, Any]) -> SugestaoIA | None:
    if linha.get("sug_resultado") != "ok":
        return None
    return SugestaoIA(
        atencao=linha["sug_atencao"],
        justificativa=linha["sug_justificativa"],
        trechos=list(linha["sug_trechos"] or []),
        demo=linha["sug_adaptador"] == "fixo",
    )


def _item(linha: dict[str, Any], cfg: rconfig.ConfigRelevancia) -> ItemFeed:
    marcas = []
    if "trilha_zona_franca" in (linha["motivos"] or []) or linha["trilha"] == "zona_franca":
        marcas.append("trilha_zona_franca")
    for m in MARCAS[1:]:
        if linha[m]:
            marcas.append(m)
    presumidos = list(cfg.presumidos_da_faixa(linha["dias_ate_data"]))
    return ItemFeed(
        item_id=str(linha["item_id"]),
        titulo=linha["titulo"],
        papel=linha["papel"],
        fonte_nome=linha["fonte_nome"],
        url_fonte=linha["url_fonte"],
        trilha=linha["trilha"],
        publicado_em=linha["publicado_em"],
        relevancia=linha["relevancia"],
        motivo_codigo=linha["motivo_principal"],
        motivo_texto=texto_do_motivo(linha["motivo_principal"], linha["motivo_detalhe"], linha["motivo_termo"]),
        data_referencia=linha["data_referencia"],
        tipo_data=linha["tipo_data"],
        dias_ate_data=linha["dias_ate_data"],
        marcas=marcas,
        presumidos=presumidos,
        sugestao_ia=_sugestao(linha),
        fonte_orgao=fonte_curta(linha["fonte_nome"]),
        natureza=linha.get("natureza"),
    )


def fonte_curta(nome: str | None) -> str | None:
    """Nome curto da fonte: o que vem antes do travessão do catálogo ("Receita RTC — Legislação" → "Receita RTC")."""
    if not nome:
        return None
    return nome.split(" — ", 1)[0].strip() or nome


def _nomes_perfil(con: psycopg.Connection) -> tuple[dict[str, str], dict[str, str]]:
    """Nomes dos temas e das exclusões do Perfil vigente; sem Perfil legível, as razões saem sem o tema."""
    from painel.referencia.perfil import LeitorPerfil, PerfilAusente, PerfilCorrompido

    try:
        p = LeitorPerfil().vigente(con)
    except (PerfilAusente, PerfilCorrompido) as erro:
        log.warning("razões do feed sem nomes do Perfil", extra={"erro": type(erro).__name__})
        return {}, {}
    return {c: t.nome for c, t in p.temas.items()}, {c: x.nome for c, x in p.exclusoes.items()}


def _complementos(con: psycopg.Connection, linhas: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Motivos, trechos da IA, captura, diagnóstico e manchete da IA de uma página inteira: uma consulta por fonte
    (`= ANY`), sem N+1. Chave: `item_id` em texto."""
    if not linhas:
        return {}
    itens = [r["item_id"] for r in linhas]
    avaliacoes = [r["avaliacao_id"] for r in linhas]
    por_av = {r["avaliacao_id"]: str(r["item_id"]) for r in linhas}
    saida: dict[str, dict[str, Any]] = {str(i): {"motivos": [], "trechos_ia": []} for i in itens}
    for m in con.execute(
        """SELECT avaliacao_id, codigo, detalhe, termo, trecho, data FROM relevancia.motivo
            WHERE avaliacao_id = ANY(%s) ORDER BY avaliacao_id, ordem""",
        (avaliacoes,),
    ).fetchall():
        saida[por_av[m["avaliacao_id"]]]["motivos"].append(dict(m))
    for t in con.execute(
        "SELECT avaliacao_id, trecho FROM relevancia.trecho_ia WHERE avaliacao_id = ANY(%s) ORDER BY avaliacao_id, id",
        (avaliacoes,),
    ).fetchall():
        saida[por_av[t["avaliacao_id"]]]["trechos_ia"].append(t["trecho"])
    for o in con.execute(
        """SELECT DISTINCT ON (item_id) item_id, capturado_em FROM coleta.ocorrencia
            WHERE item_id = ANY(%s) ORDER BY item_id, id""",
        (itens,),
    ).fetchall():
        saida[str(o["item_id"])]["capturado_em"] = o["capturado_em"]
    # `diagnostico.situacao` já traz o estado redefinido pela 006 (decisão da revisão) quando a 0017 existe.
    for d in con.execute(
        """SELECT v.item_id, v.diagnostico_id, s.estado_revisao, v.efeito,
                  v.conteudo->'pendencias_avaliacao' AS pendencias
             FROM diagnostico.vigente v LEFT JOIN diagnostico.situacao s ON s.pedido_id = v.pedido_id
            WHERE v.item_id = ANY(%s)""",
        (itens,),
    ).fetchall():
        x = saida[str(d["item_id"])]
        x["diagnostico_id"] = d["diagnostico_id"]
        x["diagnostico_estado"] = d["estado_revisao"] or "aguardando_revisao"
        if x["diagnostico_estado"] in ESTADOS_APROVADOS:  # efeito só depois da revisão humana (Princípio 3)
            x["efeito"] = d["efeito"]
            x["pendencias_efeito"] = [str(p) for p in (d["pendencias"] or []) if str(p).strip()]
    # Ato oficial das notícias e proposições (CA008-02): vínculo com um item oficial já capturado.
    for v in con.execute(
        """SELECT DISTINCT ON (v.item_origem_id) v.item_origem_id, v.item_destino_id
             FROM coleta.vinculo v JOIN coleta.item d ON d.id = v.item_destino_id AND d.papel = 'oficial'
            WHERE v.item_origem_id = ANY(%s)
            ORDER BY v.item_origem_id, v.criado_em, v.id""",
        (itens,),
    ).fetchall():
        saida[str(v["item_origem_id"])]["ato_oficial_item_id"] = str(v["item_destino_id"])
    # Proposições (CA008-15): situação atual e o último evento relevante de tramitação.
    for t in con.execute(
        """SELECT i.id AS item_id,
                  (SELECT x.situacao FROM coleta.evento_tramitacao x
                    WHERE x.item_id = i.id AND x.situacao IS NOT NULL
                    ORDER BY x.ocorrido_em DESC, x.id DESC LIMIT 1) AS situacao,
                  e.descricao AS evento, e.ocorrido_em AS evento_em
             FROM coleta.item i
             LEFT JOIN LATERAL (SELECT descricao, ocorrido_em FROM coleta.evento_tramitacao x
                                 WHERE x.item_id = i.id AND x.relevante
                                 ORDER BY x.ocorrido_em DESC, x.id DESC LIMIT 1) e ON true
            WHERE i.id = ANY(%s) AND i.natureza = 'proposicao'""",
        (itens,),
    ).fetchall():
        saida[str(t["item_id"])]["congresso"] = Congresso(t["situacao"], t["evento"], t["evento_em"])
    for item_id, (titulo_ia, impacto) in rmanchete.vigentes(con, avaliacoes).items():
        saida[item_id]["manchete"] = titulo_ia
        saida[item_id]["impacto"] = impacto
    return saida


def _completar(
    item: ItemFeed,
    linha: dict[str, Any],
    extra: dict[str, Any],
    nomes_temas: dict[str, str],
    nomes_exclusoes: dict[str, str],
) -> ItemFeed:
    motivos = extra.get("motivos", [])
    return replace(
        item,
        razoes=rrazoes.montar_razoes(
            motivos,
            motivo_principal=linha["motivo_principal"],
            marcas=item.marcas,
            data_referencia=linha["data_referencia"],
            tipo_data=linha["tipo_data"],
            dias=linha["dias_ate_data"],
            temas=list(linha["temas"] or []),
            tributos=list(linha["tributos"] or []),
            nomes_temas=nomes_temas,
            nomes_exclusoes=nomes_exclusoes,
            relevancia=linha["relevancia"],
            fallback=item.motivo_texto,
        ),
        trechos=rrazoes.montar_trechos(
            motivos, extra.get("trechos_ia", []), linha["trecho_data"], motivo_principal=linha["motivo_principal"]
        ),
        capturado_em=extra.get("capturado_em"),
        diagnostico_id=extra.get("diagnostico_id"),
        diagnostico_estado=extra.get("diagnostico_estado"),
        efeito=extra.get("efeito") if item.papel == "oficial" else None,
        pendencias_efeito=extra.get("pendencias_efeito", []) if item.papel == "oficial" else [],
        ato_oficial=(
            ("encontrado" if extra.get("ato_oficial_item_id") else "buscando") if item.papel == "complementar" else None
        ),
        ato_oficial_item_id=extra.get("ato_oficial_item_id") if item.papel == "complementar" else None,
        congresso=extra.get("congresso"),
        manchete=extra.get("manchete"),
        impacto=extra.get("impacto"),
        manchete_origem=rmanchete.ORIGEM if extra.get("manchete") or extra.get("impacto") else None,
    )


def _itens(con: psycopg.Connection, linhas: list[dict[str, Any]], cfg: rconfig.ConfigRelevancia) -> list[ItemFeed]:
    if not linhas:
        return []
    extras = _complementos(con, linhas)
    temas, exclusoes = _nomes_perfil(con)
    return [_completar(_item(r, cfg), r, extras[str(r["item_id"])], temas, exclusoes) for r in linhas]


_SELECT_FEED = """
SELECT f.*, s.resultado AS sug_resultado, s.atencao AS sug_atencao, s.justificativa AS sug_justificativa,
       s.trechos AS sug_trechos, s.adaptador AS sug_adaptador
  FROM relevancia.feed f
  LEFT JOIN relevancia.sugestao_vigente s ON s.item_id = f.item_id
"""


def _filtros(
    aba: str,
    tema: str | None,
    *,
    fonte: str | None = None,
    relevancia: str | None = None,
    efeito: str | None = None,
) -> tuple[str, dict[str, Any]]:
    if aba not in ABAS:
        raise ConsultaInvalida(f"Aba inválida: use uma destas: {', '.join(ABAS)}.")
    if relevancia is not None and relevancia not in NIVEIS_FILTRO:
        raise ConsultaInvalida(f"Relevância inválida: use uma destas: {', '.join(NIVEIS_FILTRO)}.")
    if efeito is not None and efeito not in EFEITOS:
        raise ConsultaInvalida(f"Efeito inválido: use um destes: {', '.join(EFEITOS)}.")
    if efeito is not None and aba not in ABAS_OFICIAIS:
        raise ConsultaInvalida("O filtro por efeito vale só para o Feed Governo (fontes oficiais).")
    condicoes, params = ["TRUE"], {}
    if aba in ("oficiais", "governo"):
        condicoes.append("f.papel = 'oficial'")
    elif aba in ("complementares", "mercado"):
        condicoes.append("f.papel = 'complementar'")
    elif aba == "zona_franca":
        condicoes.append("(f.trilha = 'zona_franca' OR 'trilha_zona_franca' = ANY(f.motivos))")
    if tema:
        condicoes.append("%(tema)s = ANY(f.temas)")
        params["tema"] = tema
    if fonte:
        condicoes.append("f.fonte_codigo = %(fonte)s")
        params["fonte"] = fonte
    if relevancia:
        condicoes.append("f.relevancia = %(relevancia)s")
        params["relevancia"] = relevancia
    if efeito:
        condicoes.append(
            """EXISTS (SELECT 1 FROM diagnostico.vigente dv JOIN diagnostico.situacao ds ON ds.pedido_id = dv.pedido_id
                     WHERE dv.item_id = f.item_id AND dv.efeito = %(efeito)s
                       AND ds.estado_revisao IN ('aprovado', 'ajustado'))"""
        )
        params["efeito"] = efeito
    return " AND ".join(condicoes), params


def fontes_do_feed(con: psycopg.Connection, aba: str) -> list[tuple[str, str]]:
    """Opções do filtro por fonte (código, nome) com itens na aba; ordem pelo nome."""
    where, params = _filtros(aba, None)
    return [
        (r["fonte_codigo"], r["fonte_nome"] or r["fonte_codigo"])
        for r in con.execute(
            f"""SELECT DISTINCT f.fonte_codigo, f.fonte_nome FROM relevancia.feed f
                 WHERE {where} AND f.fonte_codigo IS NOT NULL ORDER BY f.fonte_nome, f.fonte_codigo""",
            params,
        ).fetchall()
    ]


# ---- consultas ---------------------------------------------------------------------------------


def feed(
    con: psycopg.Connection,
    aba: str = "todos",
    tema: str | None = None,
    pagina: int = 1,
    *,
    cfg: rconfig.ConfigRelevancia | None = None,
    fonte: str | None = None,
    relevancia: str | None = None,
    efeito: str | None = None,
) -> Feed:
    cfg = cfg or rconfig.carregar()
    if pagina < 1:
        raise ConsultaInvalida("A página começa em 1.")
    where, params = _filtros(aba, tema, fonte=fonte, relevancia=relevancia, efeito=efeito)
    por_pagina = cfg.feed.itens_por_pagina
    contagens = {
        r["relevancia"]: r["n"]
        for r in con.execute(
            f"SELECT f.relevancia, count(*) AS n FROM relevancia.feed f WHERE {where} GROUP BY 1", params
        ).fetchall()
    }
    contagens = {n: contagens.get(n, 0) for n in ("alta", "media", "baixa", "nao_se_aplica")}
    contagens["sinalizacoes"] = con.execute("SELECT count(*) AS n FROM relevancia.sinalizacao_pendente").fetchone()["n"]
    contagens["pendentes"] = con.execute(  # classificados ainda sem avaliação de relevância (fila ou falha)
        """SELECT count(*) AS n FROM classificacao.vigente c
            WHERE NOT EXISTS (SELECT 1 FROM relevancia.avaliacao a WHERE a.item_id = c.item_id)"""
    ).fetchone()["n"]
    principais = con.execute(
        f"{_SELECT_FEED} WHERE {where} AND f.relevancia IN ('alta', 'media') ORDER BY {_ORDEM_SQL}"
        " LIMIT %(limite)s OFFSET %(offset)s",
        params | {"limite": por_pagina, "offset": (pagina - 1) * por_pagina},
    ).fetchall()
    baixa = con.execute(
        f"{_SELECT_FEED} WHERE {where} AND f.relevancia = 'baixa' ORDER BY {_ORDEM_SQL} LIMIT %(limite)s",
        params | {"limite": cfg.feed.baixa_maximo},
    ).fetchall()
    return Feed(
        principais=_itens(con, principais, cfg),
        baixa=_itens(con, baixa, cfg),
        contagens=contagens,
        paginacao=Paginacao(pagina, por_pagina, contagens["alta"] + contagens["media"]),
    )


def itens_por_id(
    con: psycopg.Connection, item_ids: list[str], *, cfg: rconfig.ConfigRelevancia | None = None
) -> dict[str, ItemFeed]:
    """Itens do feed (com razões e trechos) para uma lista de ids, numa consulta agregada (Dashboard, revisão)."""
    if not item_ids:
        return {}
    cfg = cfg or rconfig.carregar()
    linhas = con.execute(f"{_SELECT_FEED} WHERE f.item_id = ANY(%s::uuid[])", (list(item_ids),)).fetchall()
    return {i.item_id: i for i in _itens(con, linhas, cfg)}


def _descartado(r: dict[str, Any]) -> ItemDescartado:
    rotulo = f"exclusao:{r['motivo_detalhe']}" if r["motivo_principal"] == "exclusao" else r["motivo_principal"]
    sinal = None
    if r["sinalizado"]:
        sinal = _sinalizacao(
            regra=r["sinalizacao_regra"],
            relevancia_indicada=r["relevancia_indicada"],
            data_referencia=r["sinalizacao_data"],
            tipo_data=r["sinalizacao_tipo_data"],
            trecho_data=r["sinalizacao_trecho"],
            pagina=r["sinalizacao_pagina"],
            dias=r["sinalizacao_dias"],
            motivo_descarte=r["motivo_descarte"],
        )
    return ItemDescartado(
        item_id=str(r["item_id"]),
        avaliacao_id=str(r["avaliacao_id"]),
        numero=r["numero"],
        titulo=r["titulo"],
        papel=r["papel"],
        fonte_nome=r["fonte_nome"],
        camada=r["camada"],
        motivo_codigo=r["motivo_principal"],
        motivo=rotulo,
        motivo_texto=texto_do_motivo(r["motivo_principal"], r["motivo_detalhe"], r["motivo_termo"]),
        regra=r["motivo_regra"],
        termo=r["motivo_termo"],
        trecho=r["motivo_trecho"],
        justificativa=r["justificativa"],
        avaliado_em=r["avaliado_em"],
        linha_de_base=r["linha_de_base"],
        sinalizacao=sinal,
    )


def descartados(
    con: psycopg.Connection, pagina: int = 1, *, cfg: rconfig.ConfigRelevancia | None = None
) -> Descartados:
    """Sinalizações pendentes sempre no topo (todas); os demais descartes paginados, mais recentes primeiro."""
    cfg = cfg or rconfig.carregar()
    if pagina < 1:
        raise ConsultaInvalida("A página começa em 1.")
    por_pagina = cfg.feed.descartados_por_pagina
    sinalizados = con.execute(
        """SELECT * FROM relevancia.descartados WHERE sinalizado
            ORDER BY sinalizacao_dias ASC, avaliado_em DESC, item_id"""
    ).fetchall()
    total = con.execute("SELECT count(*) AS n FROM relevancia.descartados WHERE NOT sinalizado").fetchone()["n"]
    demais = con.execute(
        """SELECT * FROM relevancia.descartados WHERE NOT sinalizado
            ORDER BY avaliado_em DESC, item_id LIMIT %s OFFSET %s""",
        (por_pagina, (pagina - 1) * por_pagina),
    ).fetchall()
    return Descartados(
        sinalizados=[_descartado(r) for r in sinalizados],
        descartados=[_descartado(r) for r in demais],
        paginacao=Paginacao(pagina, por_pagina, total),
    )


def detalhe_item(
    con: psycopg.Connection, item_id: str, *, cfg: rconfig.ConfigRelevancia | None = None
) -> DetalheItem | None:
    cfg = cfg or rconfig.carregar()
    linha = con.execute(f"{_SELECT_FEED} WHERE f.item_id = %s", (item_id,)).fetchone()
    if linha is None:
        return None
    item = _itens(con, [linha], cfg)[0]
    av = dict(con.execute("SELECT * FROM relevancia.vigente WHERE item_id = %s", (item_id,)).fetchone())
    av["avaliado_em"] = av["criado_em"]
    av["versoes"] = {
        k: v
        for k, v in (
            ("prompt", av["prompt_versao"]),
            ("schema", av["schema_versao"]),
            ("modelo", av["modelo"]),
            ("adaptador", av["adaptador"]),
            ("regras", av["regras_versao"]),
            ("perfil", av["perfil_versao"]),
        )
        if v is not None
    }
    motivos = [
        dict(r) | {"texto": texto_do_motivo(r["codigo"], r["detalhe"], r["termo"])}
        for r in con.execute(
            """SELECT codigo, regra, detalhe, termo, trecho, pagina, data FROM relevancia.motivo
                WHERE avaliacao_id = %s ORDER BY ordem""",
            (av["id"],),
        ).fetchall()
    ]
    trechos = [
        r["trecho"]
        for r in con.execute(
            "SELECT trecho FROM relevancia.trecho_ia WHERE avaliacao_id = %s ORDER BY id", (av["id"],)
        ).fetchall()
    ]
    classificacao = dict(
        con.execute(
            """SELECT id, numero, tipo, tipo_detalhe, tributos, temas, vigencia_estado, origem, criado_em
                 FROM classificacao.classificacao WHERE id = %s""",
            (av["classificacao_id"],),
        ).fetchone()
    )
    classificacao["datas"] = [
        dict(r)
        for r in con.execute(
            """SELECT tipo_data AS tipo, data, trecho, pagina FROM classificacao.data
                WHERE classificacao_id = %s ORDER BY data""",
            (av["classificacao_id"],),
        ).fetchall()
    ]
    historico = [
        dict(r)
        for r in con.execute(
            """SELECT numero, origem, gatilho, camada, relevancia_final, motivo_principal, justificativa, ator,
                      criado_em
                 FROM relevancia.avaliacao WHERE item_id = %s ORDER BY numero DESC""",
            (item_id,),
        ).fetchall()
    ]
    s = con.execute("SELECT * FROM relevancia.sinalizacao_pendente WHERE avaliacao_id = %s", (av["id"],)).fetchone()
    sinal = (
        _sinalizacao(
            regra=s["regra"],
            relevancia_indicada=s["relevancia_indicada"],
            data_referencia=s["data_referencia"],
            tipo_data=s["tipo_data"],
            trecho_data=s["trecho_data"],
            pagina=s["pagina"],
            dias=s["dias"],
            motivo_descarte=s["motivo_descarte"],
        )
        if s
        else None
    )
    return DetalheItem(
        item=item,
        avaliacao=av,
        motivos=motivos,
        trechos_ia=trechos,
        classificacao=classificacao,
        historico=historico,
        sinalizacao=sinal,
        sugestao_ia=item.sugestao_ia,
    )
