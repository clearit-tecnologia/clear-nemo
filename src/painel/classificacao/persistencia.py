"""Gravação de classificações versionadas (plano 002 §5.2). Imutável: correção = versão N+1.

A numeração usa trava transacional por item (revisão R11): trabalhos do mesmo item e a correção humana
não disputam o mesmo número. Eventos `classificacao.concluida` (e `vigencia_nao_identificada`) saem na
mesma transação.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date
from typing import Literal

import psycopg

from painel.classificacao.regras import Atributo, DataRegra
from painel.nucleo import eventos
from painel.nucleo.eventos import esquemas

ORIGEM_EVENTO = "trabalhador"
log = logging.getLogger(__name__)


@dataclass
class NovaClassificacao:
    item_id: str
    tipo: Atributo | None
    tipo_detalhe: str | None
    tributos: list[Atributo]
    temas: list[Atributo]
    datas: list[DataRegra]
    vigencia_estado: Literal["identificada", "nao_identificada", "nao_aplicavel"]
    regras_versao: str
    origem: Literal["automatica", "humano"] = "automatica"
    extracao_id: int | None = None
    perfil_versao: str | None = None
    nt_portal: str | None = None
    nt_numero: str | None = None
    nt_versao: str | None = None
    prompt_versao: int | None = None
    schema_versao: int | None = None
    modelo: str | None = None
    adaptador: str | None = None
    ia_chamada_id: int | None = None
    linha_de_base: bool = False
    ator: str = "sistema"
    justificativa: str | None = None
    # atributos e datas vindos do LLM: origem 'llm' (os de regra já trazem `regra`)
    origem_atributos: dict[int, str] = field(default_factory=dict)
    datas_humanas: list[tuple[str, date, str, str | None]] = field(default_factory=list)  # tipo, data, trecho, obs


def extracao_do_item(con: psycopg.Connection, item_id: str) -> dict | None:
    """Extração com sucesso mais recente que é o texto do PRÓPRIO item (id, texto_sha256).

    Capítulos do texto compilado (LC 214) extraídos só para a base do chatbot ficam no item do documento, mas não
    são o texto dele: o documento inteiro não é extraído. Para item `alteracao_capitulo`, vale a extração do seu
    capítulo, mesmo que ela tenha sido feita antes, na linha de base, no item do documento (capítulo removido)."""
    return con.execute(
        """SELECT e.id, e.texto_sha256 FROM classificacao.extracao e
            WHERE e.resultado = 'sucesso'
              AND ((e.item_id = %(item)s AND e.capitulo_versao_id IS NULL)
                   OR e.capitulo_versao_id = (SELECT coalesce(ic.capitulo_novo_id, ic.capitulo_anterior_id)
                                                FROM coleta.item_capitulo ic WHERE ic.item_id = %(item)s))
            ORDER BY e.id DESC LIMIT 1""",
        {"item": str(item_id)},
    ).fetchone()


def _origem(a: Atributo) -> str:
    if a.regra.startswith("llm"):
        return "llm"
    if a.regra.startswith("humano"):
        return "humano"
    return "regra"


def gravar(con: psycopg.Connection, c: NovaClassificacao) -> tuple[str, int]:
    """Grava a classificação na transação de quem chamou. Devolve (id, número)."""
    con.execute("SELECT pg_advisory_xact_lock(727030, hashtext(%s))", (c.item_id,))
    ultima = con.execute(
        """SELECT id, numero, extracao_id FROM classificacao.classificacao WHERE item_id = %s
           ORDER BY numero DESC LIMIT 1""",
        (c.item_id,),
    ).fetchone()
    if (
        ultima is not None
        and c.origem == "automatica"
        and c.extracao_id is not None
        and ultima["extracao_id"] is not None
        and ultima["extracao_id"] > c.extracao_id
    ):
        # Fila `ia` com vários workers (ou nova tentativa atrasada): o resultado de uma extração mais antiga chegou
        # depois do de uma mais nova; não grava por cima (a trava por item acima serializa a decisão).
        log.warning(
            "classificação automática de extração antiga descartada; já há classificação de extração mais nova",
            extra={"item": c.item_id, "extracao": c.extracao_id, "extracao_vigente": ultima["extracao_id"]},
        )
        return str(ultima["id"]), ultima["numero"]
    if ultima is not None and c.origem == "automatica":
        humano = con.execute(
            "SELECT origem FROM classificacao.classificacao WHERE id = %s", (ultima["id"],)
        ).fetchone()["origem"]
        if humano == "humano":
            # P3: a decisão do fiscal prevalece; o resultado automático fica só no log (e nos descartes da IA)
            log.warning(
                "classificação automática não grava por cima de correção humana",
                extra={"item": c.item_id, "numero_humano": ultima["numero"]},
            )
            return str(ultima["id"]), ultima["numero"]
    numero = (ultima["numero"] + 1) if ultima else 1
    linha = con.execute(
        """INSERT INTO classificacao.classificacao (item_id, numero, anterior_id, extracao_id, tipo, tipo_detalhe,
             tributos, temas, vigencia_estado, nt_portal, nt_numero, nt_versao, origem, regras_versao, perfil_versao,
             prompt_versao, schema_versao, modelo, adaptador, ia_chamada_id, linha_de_base, ator, justificativa)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
           RETURNING id::text""",
        (
            c.item_id,
            numero,
            ultima["id"] if ultima else None,
            c.extracao_id,
            c.tipo.valor if c.tipo else None,
            c.tipo_detalhe,
            sorted({t.valor for t in c.tributos}),
            sorted({t.valor for t in c.temas}),
            c.vigencia_estado,
            c.nt_portal,
            c.nt_numero,
            c.nt_versao,
            c.origem,
            c.regras_versao,
            c.perfil_versao,
            c.prompt_versao,
            c.schema_versao,
            c.modelo,
            c.adaptador,
            c.ia_chamada_id,
            c.linha_de_base,
            c.ator,
            c.justificativa,
        ),
    ).fetchone()["id"]
    for a in ([c.tipo] if c.tipo else []) + c.tributos + c.temas:
        origem = _origem(a)
        con.execute(
            """INSERT INTO classificacao.atributo (classificacao_id, campo, valor, origem, regra, trecho, pagina)
               VALUES (%s, %s, %s, %s, %s, %s, %s)""",
            (linha, a.campo, a.valor, origem, a.regra if origem == "regra" else None, a.trecho, a.pagina),
        )
    for d in c.datas:
        origem = "llm" if d.regra.startswith("llm") else ("humano" if d.regra.startswith("humano") else "regra")
        con.execute(
            """INSERT INTO classificacao.data (classificacao_id, tipo_data, data, trecho, pagina, expressao_relativa,
                 origem, regra) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
            (
                linha,
                d.tipo_data,
                d.data,
                d.trecho,
                d.pagina,
                d.expressao_relativa,
                origem,
                d.regra if origem == "regra" else None,
            ),
        )
    eventos.publicar(
        con,
        esquemas.ClassificacaoConcluida(
            item_id=c.item_id,
            classificacao_id=linha,
            numero=numero,
            origem=c.origem,
            tipo_item=c.tipo.valor if c.tipo else "indefinido",
            tributos=sorted({t.valor for t in c.tributos}),
            temas=sorted({t.valor for t in c.temas}),
            vigencia_estado=c.vigencia_estado,
            datas=[esquemas.DataClassificada(tipo=d.tipo_data, data=d.data) for d in c.datas],
            nt_numero=c.nt_numero,
            nt_versao=c.nt_versao,
            linha_de_base=c.linha_de_base,
        ),
        origem=ORIGEM_EVENTO,
    )
    if c.vigencia_estado == "nao_identificada":
        eventos.publicar(
            con,
            esquemas.VigenciaNaoIdentificada(item_id=c.item_id, classificacao_id=linha, linha_de_base=c.linha_de_base),
            origem=ORIGEM_EVENTO,
        )
    return linha, numero
