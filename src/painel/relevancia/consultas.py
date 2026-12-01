"""Consultas das telas do filtro de relevância (feed, Descartados e detalhe do item). Só leitura, pelas visões.

Ordem do feed (decidida por código, nunca pela IA): relevância (alta → baixa), `data_referencia` crescente com as
sem data no fim, e `publicado_em` decrescente. A Sugestão da IA vem junto do item, mas **não** entra na ordem nem
na relevância (D004-13).

Abas (`aba`): `todos`, `oficiais` (ou `governo`), `complementares` (ou `mercado`) e `zona_franca`. `tema`:
código de tema do perfil (filtra pela classificação vigente). `baixa` fica recolhida, numa lista à parte (D004-02).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

import psycopg

from painel.relevancia import config as rconfig

ABAS = ("todos", "oficiais", "complementares", "zona_franca", "governo", "mercado")  # governo/mercado: abas da tela
MARCAS = ("trilha_zona_franca", "sinal_buscar_ato", "prazo_vencido", "reavaliacao_diaria", "em_avaliacao")

_ORDEM_SQL = """
  CASE f.relevancia WHEN 'alta' THEN 0 WHEN 'media' THEN 1 WHEN 'baixa' THEN 2 ELSE 3 END,
  f.data_referencia ASC NULLS LAST, f.publicado_em DESC NULLS LAST, f.item_id"""

_TEXTO_MOTIVO = {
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
    )


_SELECT_FEED = """
SELECT f.*, s.resultado AS sug_resultado, s.atencao AS sug_atencao, s.justificativa AS sug_justificativa,
       s.trechos AS sug_trechos, s.adaptador AS sug_adaptador
  FROM relevancia.feed f
  LEFT JOIN relevancia.sugestao_vigente s ON s.item_id = f.item_id
"""


def _filtros(aba: str, tema: str | None) -> tuple[str, dict[str, Any]]:
    if aba not in ABAS:
        raise ConsultaInvalida(f"Aba inválida: use uma destas: {', '.join(ABAS)}.")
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
    return " AND ".join(condicoes), params


# ---- consultas ---------------------------------------------------------------------------------


def feed(
    con: psycopg.Connection,
    aba: str = "todos",
    tema: str | None = None,
    pagina: int = 1,
    *,
    cfg: rconfig.ConfigRelevancia | None = None,
) -> Feed:
    cfg = cfg or rconfig.carregar()
    if pagina < 1:
        raise ConsultaInvalida("A página começa em 1.")
    where, params = _filtros(aba, tema)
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
        principais=[_item(r, cfg) for r in principais],
        baixa=[_item(r, cfg) for r in baixa],
        contagens=contagens,
        paginacao=Paginacao(pagina, por_pagina, contagens["alta"] + contagens["media"]),
    )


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
    item = _item(linha, cfg)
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
