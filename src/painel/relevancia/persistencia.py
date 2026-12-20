"""Gravação de avaliações versionadas (plano 004 §5, ADR-40). Imutável: corrigir = versão N+1.

- Numeração com trava transacional por item; a decisão humana usa concorrência otimista (`numero_base`).
- Decisão humana prevalece (P3): avaliação automática nova (classificação, diff, reprocessamento) não grava por
  cima de uma vigente de camada `humano`; a reavaliação diária pode, porque parte da própria base humana.
- Motivos, trechos validados, descartes da IA e sinalização entram na mesma transação, junto com o evento
  `relevancia.avaliada`, publicado só quando a relevância final ou os motivos mudam.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

import psycopg

from painel.nucleo import eventos
from painel.nucleo.eventos import esquemas
from painel.relevancia.camada2 import Descarte
from painel.relevancia.datas import DataReferencia
from painel.relevancia.elevacao import Sinalizacao
from painel.relevancia.tipos import Motivo

ORIGEM_EVENTO = "relevancia"
TRAVA_ITEM = 727_040
log = logging.getLogger(__name__)


class ConflitoDeVersao(RuntimeError):
    """Outra avaliação foi gravada depois da versão que a pessoa via (concorrência otimista)."""


@dataclass
class NovaAvaliacao:
    item_id: str
    titulo: str
    papel: str
    natureza: str
    linha_de_base: bool
    origem: str  # regra | ia | humano
    gatilho: str
    camada: str  # 1 | 2 | humano
    relevancia_camada: str
    relevancia_final: str
    motivos: list[Motivo]  # o primeiro é o principal
    classificacao_id: str
    regras_versao: str
    data_avaliacao: date
    justificativa: str | None = None
    data: DataReferencia | None = None
    dias: int | None = None
    estrutural: bool = False
    extracao_id: int | None = None
    diff_nt_id: int | None = None
    diff_tabela_id: int | None = None
    camada2_origem_id: str | None = None
    ia_chamada_id: int | None = None
    prompt_versao: int | None = None
    schema_versao: int | None = None
    modelo: str | None = None
    adaptador: str | None = None
    perfil_versao: str | None = None
    trechos_ia: list[tuple[str, str | None, str, int | None]] = field(default_factory=list)  # tipo, valor, trecho, pág.
    descartes_ia: list[Descarte] = field(default_factory=list)
    sinalizacao: Sinalizacao | None = None
    ator: str = "sistema"
    numero_base: int | None = None
    criado_em: datetime | None = None

    @property
    def motivo_principal(self) -> str:
        return self.motivos[0].codigo


@dataclass(frozen=True)
class Gravada:
    id: str
    numero: int
    gravou: bool  # False: decisão humana vigente prevaleceu
    publicou: bool


def vigente(con: psycopg.Connection, item_id: str) -> dict[str, Any] | None:
    return con.execute("SELECT * FROM relevancia.vigente WHERE item_id = %s", (item_id,)).fetchone()


def motivos_de(con: psycopg.Connection, avaliacao_id: str) -> list[Motivo]:
    return [
        Motivo(r["codigo"], r["regra"], r["detalhe"], r["termo"], r["trecho"], r["pagina"], r["data"])
        for r in con.execute(
            "SELECT * FROM relevancia.motivo WHERE avaliacao_id = %s ORDER BY ordem", (avaliacao_id,)
        ).fetchall()
    ]


def trechos_de(con: psycopg.Connection, avaliacao_id: str) -> list[tuple[str, str | None, str, int | None]]:
    return [
        (r["tipo"], r["valor"], r["trecho"], r["pagina"])
        for r in con.execute(
            "SELECT tipo, valor, trecho, pagina FROM relevancia.trecho_ia WHERE avaliacao_id = %s ORDER BY id",
            (avaliacao_id,),
        ).fetchall()
    ]


def _classificacao_mais_nova(con: psycopg.Connection, vigente: Any, nova: str | None) -> bool:
    """A classificação da avaliação vigente tem número maior que a da avaliação a gravar (mesmo item)?"""
    if vigente is None or nova is None or str(vigente) == str(nova):
        return False
    linhas = con.execute(
        "SELECT id::text AS id, numero FROM classificacao.classificacao WHERE id = ANY(%s::uuid[])",
        ([str(vigente), str(nova)],),
    ).fetchall()
    numeros = {r["id"]: r["numero"] for r in linhas}
    return numeros.get(str(vigente), 0) > numeros.get(str(nova), 0) > 0


def gravar(con: psycopg.Connection, a: NovaAvaliacao) -> Gravada:
    """Grava na transação de quem chamou."""
    if not a.motivos:
        raise ValueError("avaliação sem motivo (O2: o motivo é sempre registrado)")
    con.execute("SELECT pg_advisory_xact_lock(%s, hashtext(%s))", (TRAVA_ITEM, a.item_id))
    ultima = con.execute(
        "SELECT * FROM relevancia.avaliacao WHERE item_id = %s ORDER BY numero DESC LIMIT 1", (a.item_id,)
    ).fetchone()
    if a.numero_base is not None and (ultima["numero"] if ultima else 0) != a.numero_base:
        raise ConflitoDeVersao(
            f"Outra avaliação deste item foi gravada depois da versão {a.numero_base} "
            f"(versão atual: {ultima['numero'] if ultima else 0}). Recarregue e refaça a decisão."
        )
    if ultima is not None and ultima["camada"] == "humano" and a.camada != "humano":
        log.warning(
            "avaliação automática não grava por cima de decisão humana",
            extra={"item": a.item_id, "numero_humano": ultima["numero"], "gatilho": a.gatilho},
        )
        return Gravada(str(ultima["id"]), ultima["numero"], gravou=False, publicou=False)
    if ultima is not None and a.camada != "humano" and _classificacao_mais_nova(con, ultima["classificacao_id"],
                                                                               a.classificacao_id):  # fmt: skip
        # Fila `ia` com vários workers (ou nova tentativa atrasada): avaliação de uma classificação mais antiga
        # chegou depois da de uma mais nova; não grava por cima (a trava por item acima serializa a decisão).
        log.warning(
            "avaliação automática de classificação antiga descartada; já há avaliação de classificação mais nova",
            extra={"item": a.item_id, "numero_vigente": ultima["numero"], "gatilho": a.gatilho},
        )
        return Gravada(str(ultima["id"]), ultima["numero"], gravou=False, publicou=False)
    numero = (ultima["numero"] + 1) if ultima else 1
    d = a.data
    aid = con.execute(
        """INSERT INTO relevancia.avaliacao (item_id, numero, anterior_id, papel, linha_de_base, origem, gatilho,
             camada, relevancia_camada, relevancia_final, motivo_principal, justificativa, data_referencia,
             tipo_data_referencia, trecho_data, pagina_data, dias_ate_data, data_avaliacao, estrutural,
             classificacao_id, extracao_id, diff_nt_id, diff_tabela_id, camada2_origem_id, ia_chamada_id,
             prompt_versao, schema_versao, modelo, adaptador, regras_versao, perfil_versao, ator, criado_em)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                   %s, %s, %s, %s, %s, %s, %s, %s, coalesce(%s, now()))
           RETURNING id::text""",
        (
            a.item_id,
            numero,
            ultima["id"] if ultima else None,
            a.papel,
            a.linha_de_base,
            a.origem,
            a.gatilho,
            a.camada,
            a.relevancia_camada,
            a.relevancia_final,
            a.motivo_principal,
            a.justificativa,
            d.data if d else None,
            d.tipo_data if d else None,
            d.trecho if d else None,
            d.pagina if d else None,
            a.dias,
            a.data_avaliacao,
            a.estrutural,
            a.classificacao_id,
            a.extracao_id,
            a.diff_nt_id,
            a.diff_tabela_id,
            a.camada2_origem_id,
            a.ia_chamada_id,
            a.prompt_versao,
            a.schema_versao,
            a.modelo,
            a.adaptador,
            a.regras_versao,
            a.perfil_versao,
            a.ator,
            a.criado_em,
        ),
    ).fetchone()["id"]
    for ordem, m in enumerate(a.motivos, start=1):
        con.execute(
            """INSERT INTO relevancia.motivo (avaliacao_id, ordem, codigo, detalhe, regra, termo, trecho, pagina, data)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (aid, ordem, m.codigo, m.detalhe, m.regra, m.termo, m.trecho, m.pagina, m.data),
        )
    for tipo, valor, trecho, pagina in a.trechos_ia:
        con.execute(
            "INSERT INTO relevancia.trecho_ia (avaliacao_id, tipo, valor, trecho, pagina) VALUES (%s, %s, %s, %s, %s)",
            (aid, tipo, valor, trecho, pagina),
        )
    for x in a.descartes_ia:
        con.execute(
            """INSERT INTO relevancia.descarte_ia (ia_chamada_id, item_id, campo, valor, trecho, motivo)
               VALUES (%s, %s, %s, %s, %s, %s)""",
            (a.ia_chamada_id, a.item_id, x.campo, x.valor, x.trecho, x.motivo),
        )
    s = a.sinalizacao
    if s is not None:
        con.execute(
            """INSERT INTO relevancia.sinalizacao (avaliacao_id, regra, relevancia_indicada, data_referencia, tipo_data,
                 trecho_data, pagina, dias, motivo_descarte) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (aid, s.regra, s.relevancia_indicada, s.data_referencia, s.tipo_data, s.trecho_data, s.pagina, s.dias,
             s.motivo_descarte),
        )  # fmt: skip

    codigos = [m.rotulo for m in a.motivos]
    anteriores = [m.rotulo for m in motivos_de(con, ultima["id"])] if ultima else None
    mudou = ultima is None or ultima["relevancia_final"] != a.relevancia_final or anteriores != codigos
    if mudou:
        agrupamento = (
            f"relevancia:reavaliacao:{a.data_avaliacao.isoformat()}:{d.data.isoformat() if d else '-'}"
            if a.gatilho == "reavaliacao_diaria"
            else f"relevancia:{a.item_id}"
        )
        eventos.publicar(
            con,
            esquemas.RelevanciaAvaliada(
                item_id=a.item_id,
                avaliacao_id=aid,
                numero=numero,
                papel=a.papel,
                natureza=a.natureza,
                linha_de_base=a.linha_de_base,
                relevancia_final=a.relevancia_final,
                relevancia_anterior=ultima["relevancia_final"] if ultima else None,
                origem=a.origem,
                gatilho=a.gatilho,
                motivo_principal=a.motivo_principal,
                motivos=codigos,
                data_referencia=d.data if d else None,
                titulo=a.titulo,
            ),
            origem=ORIGEM_EVENTO,
            chave_agrupamento=agrupamento,
        )
    log.info(
        "avaliação de relevância gravada",
        extra={"item": a.item_id, "numero": numero, "relevancia": a.relevancia_final, "gatilho": a.gatilho},
    )
    return Gravada(aid, numero, gravou=True, publicou=mudou)
