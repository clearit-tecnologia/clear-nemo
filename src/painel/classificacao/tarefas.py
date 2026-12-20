"""Consumidor `classificacao` e tarefas da fila (plano 002 §4 e §6; tarefas 002-T09, T11, T13, T16, T17).

Fluxo por evento da coleta:
- `documento_nova_versao` → `extrair` (geral) → `classificar_regras` (geral) → `classificar_llm` (ia) só se
  faltar algo e o item for oficial → se NT de fonte do escopo: `diff_nt` (geral). Versão de documento que é
  o texto compilado por capítulo (Planalto) não é extraída inteira: os capítulos alterados já viram itens, e cada
  capítulo cujo conteúdo (rótulo + hash) ainda não tem extração é extraído só para a base do chatbot
  (`so_indexar`, no item do documento: sem classificação, sem item, sem alerta; linha de base incluída).
- `item_criado` sem documento (manchete, proposição, versão da Calculadora, página sem anexo) → `classificar_regras`.
- `capitulo_alterado` → `extrair` do texto do capítulo → `classificar_regras`.
- `tabela_nova_versao` → `classificar_regras` (+ `diff_tabela` se houver versão anterior).
A marca de linha de base vem do evento (captura), não do item (revisão I1). Cada tarefa devolve uma função
`gravar(con)` que roda na transação que conclui o trabalho (resultado, próximo trabalho e eventos juntos).
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import psycopg

from painel import trabalhador
from painel.classificacao import nt as nt_mod
from painel.classificacao import persistencia, tabela_diff
from painel.classificacao.extracao import documento as extr_doc
from painel.classificacao.extracao.pdf import LimitesPdf, extrair_pdf
from painel.classificacao.extracao.tipos import Pagina, ResultadoExtracao
from painel.classificacao.regras import ItemParaClassificar, Perfil, Regras
from painel.nucleo import eventos, fila, tempo
from painel.nucleo.eventos import esquemas

log = logging.getLogger(__name__)
PRIORIDADE_GERAL = 50
PRIORIDADE_LLM = 40
LIMITES_PDF_PADRAO = LimitesPdf()


# ---- serviços (injetados no ContextoTrabalho pelo processo) ----------------------------------


def _regras(ctx: fila.ContextoTrabalho) -> Regras:
    if "regras" not in ctx.servicos:
        ctx.servicos["regras"] = Regras(Path("config/classificacao.yaml"))
    return ctx.servicos["regras"]


def _perfil(ctx: fila.ContextoTrabalho) -> Perfil:
    leitor = ctx.servicos.get("perfil")
    if leitor is None:
        # Risco R9: sem o Perfil Fiscal (spec 003) os temas não podem ser validados. O trabalho espera o perfil
        # (adiado sem consumir tentativa) em vez de se perder; o log ERROR deixa a pendência visível.
        log.error("Perfil Fiscal não carregado (spec 003); classificação adiada")
        raise fila.Adiar("perfil_ausente", "Perfil Fiscal não carregado (spec 003)", segundos=3600)
    return leitor() if callable(leitor) else leitor


def _llm_ligado(ctx: fila.ContextoTrabalho) -> bool:
    return bool(ctx.servicos.get("ia"))


# ---- consumidor ------------------------------------------------------------------------------

TIPOS_CONSUMIDOS = [
    "coleta.documento_nova_versao",
    "coleta.item_criado",
    "coleta.capitulo_alterado",
    "coleta.tabela_nova_versao",
]


def timeout_extrair(ctx) -> int:
    """Prazo do trabalho `extrair` cobre o pior caso do PDF com OCR (revisões de 26/11)."""
    return _timeout_limites(ctx.servicos.get("limites_pdf", LIMITES_PDF_PADRAO))


def _timeout_limites(lim: LimitesPdf) -> int:
    return int(lim.timeout_s + lim.ocr_max_paginas * lim.ocr_timeout_pagina_s + 120)


# Capítulos de uma versão do texto compilado ainda sem extração do mesmo conteúdo. Equivalência igual à da visão
# `chatbot.trecho_buscavel` (0031): mesmo documento, mesmo rótulo e mesmo `hash_normalizado`. Capítulo com item
# `alteracao_capitulo` fica com o fluxo `capitulo_alterado` (extrai e classifica no item da alteração).
SQL_CAPITULOS_SEM_EXTRACAO = """
SELECT cv.id, d.item_id::text AS item_id
  FROM coleta.capitulo_versao cv
  JOIN coleta.documento_versao dv ON dv.id = cv.documento_versao_id
  JOIN coleta.documento d ON d.id = dv.documento_id
 WHERE cv.documento_versao_id = %(dv)s
   AND NOT EXISTS (SELECT 1 FROM coleta.item_capitulo ic WHERE ic.capitulo_novo_id = cv.id)
   AND NOT EXISTS (SELECT 1 FROM classificacao.extracao e
                     JOIN coleta.capitulo_versao c2 ON c2.id = e.capitulo_versao_id
                     JOIN coleta.documento_versao d2 ON d2.id = c2.documento_versao_id
                    WHERE e.resultado = 'sucesso' AND e.texto_sha256 IS NOT NULL
                      AND d2.documento_id = dv.documento_id AND c2.rotulo = cv.rotulo
                      AND c2.hash_normalizado = cv.hash_normalizado)
 ORDER BY cv.ordem"""


def enfileirar_capitulos_sem_extracao(
    con,
    *,
    documento_versao_id: int,
    agora,
    timeout_s: int,
    linha_de_base: bool,
    evento_id: int | None = None,
) -> tuple[int, int]:
    """Enfileira `extrair` (só indexação) para os capítulos da versão sem extração equivalente.

    Chave por capítulo (`extrair:capbase:<capitulo_versao_id>`): evento reentregue ou reprocessamento não cria
    outro trabalho. Devolve (capítulos pendentes, trabalhos novos)."""
    pendentes = con.execute(SQL_CAPITULOS_SEM_EXTRACAO, {"dv": documento_versao_id}).fetchall()
    novos = 0
    for c in pendentes:
        criado = fila.enfileirar(
            con,
            fila="geral",
            tipo="classificacao.extrair",
            chave=f"extrair:capbase:{c['id']}",
            payload={"item_id": c["item_id"], "capitulo_versao_id": c["id"], "so_indexar": True},
            prioridade=PRIORIDADE_GERAL,
            agora=agora,
            linha_de_base=linha_de_base,
            evento_origem_id=evento_id,
            timeout_s=timeout_s,
        )
        novos += criado is not None
    return len(pendentes), novos


def reprocessar_capitulos(
    con: psycopg.Connection, *, ator: str, justificativa: str, agora, fonte: str | None = None
) -> list[dict[str, Any]]:
    """Enfileira a extração (só indexação) dos capítulos sem extração na ÚLTIMA versão de cada texto compilado
    (`painel classificacao reprocessar-capitulos`). Para bases coletadas antes desta regra: a linha de base da LC 214
    ficou sem capítulos no chatbot. Idempotente (mesmas chaves do consumidor); auditado. Não cria item nem alerta.
    Devolve, por versão: documento_versao_id, numero, capitulos_pendentes, trabalhos_novos."""
    from painel.nucleo import auditoria

    if not justificativa or not justificativa.strip():
        raise ValueError("Reprocessar capítulos exige justificativa")
    resumo: list[dict[str, Any]] = []
    with con.transaction():
        versoes = con.execute(
            """SELECT DISTINCT ON (dv.documento_id) dv.id, dv.numero, dv.documento_id
                 FROM coleta.documento_versao dv JOIN coleta.documento d ON d.id = dv.documento_id
                WHERE EXISTS (SELECT 1 FROM coleta.capitulo_versao c WHERE c.documento_versao_id = dv.id)
                  AND (%(fonte)s::text IS NULL OR EXISTS (SELECT 1 FROM coleta.ocorrencia o
                                                           WHERE o.item_id = d.item_id AND o.fonte_codigo = %(fonte)s))
                ORDER BY dv.documento_id, dv.numero DESC""",
            {"fonte": fonte},
        ).fetchall()
        if fonte is not None and not versoes:
            raise ValueError(f"Nenhum texto compilado por capítulo coletado da fonte {fonte}")
        for v in versoes:
            pendentes, novos = enfileirar_capitulos_sem_extracao(
                con,
                documento_versao_id=v["id"],
                agora=agora,
                timeout_s=_timeout_limites(LIMITES_PDF_PADRAO),
                linha_de_base=True,
            )
            resumo.append(
                {"documento_versao_id": v["id"], "numero": v["numero"], "capitulos_pendentes": pendentes,
                 "trabalhos_novos": novos}
            )  # fmt: skip
        auditoria.registrar(
            con,
            ator=ator,
            tipo_ator="pessoa",
            entidade="classificacao.extracao",
            entidade_id=fonte or "*",
            operacao="reprocessar_capitulos",
            antes=None,
            depois={"versoes": resumo},
            justificativa=justificativa,
            origem="cli",
        )
    log.info("capítulos reprocessados para a base do chatbot",
             extra={"versoes": len(resumo), "trabalhos_novos": sum(r["trabalhos_novos"] for r in resumo)})  # fmt: skip
    return resumo


# Última versão de cada documento HTML já extraído por uma versão ANTERIOR do extrator e ainda sem extração da atual.
# Mesma regra de tipo de `_extrair_documento` (HTML = tipo com "html", extensão .htm/.html ou sem tipo; fora PDF/XML).
SQL_HTML_A_REEXTRAIR = """
SELECT DISTINCT ON (dv.documento_id) dv.id, d.item_id::text AS item_id, i.titulo, d.url, a.tipo_mime
  FROM coleta.documento_versao dv
  JOIN coleta.documento d ON d.id = dv.documento_id
  JOIN coleta.item i ON i.id = d.item_id
  JOIN nucleo.arquivo a ON a.sha256 = dv.sha256
 WHERE (%(fontes)s::text[] IS NULL OR EXISTS (SELECT 1 FROM coleta.ocorrencia o
                                              WHERE o.item_id = d.item_id AND o.fonte_codigo = ANY(%(fontes)s)))
 ORDER BY dv.documento_id, dv.numero DESC"""


def reextrair_documentos_html(
    con: psycopg.Connection,
    *,
    ator: str,
    justificativa: str,
    agora,
    fontes: list[str] | None = None,
    simular: bool = False,
) -> list[dict[str, Any]]:
    """Refaz com o extrator atual (`extracao.documento.VERSAO`) o texto das páginas HTML já extraídas por versão
    anterior (`painel classificacao reextrair-html`), só para a base do chatbot: sem classificação, item ou alerta.

    Para a última versão de cada documento HTML cuja extração mais recente é de outra versão do extrator. Idempotente:
    chave por versão do documento e do extrator; a extração é única por (versão do documento, extrator). Auditado.
    O título do item não muda (`coleta.item` é imutável). `simular` só lista. Devolve, por documento:
    documento_versao_id, item_id, titulo, url, trabalho_novo."""
    from painel.nucleo import auditoria

    if not justificativa or not justificativa.strip():
        raise ValueError("Reextrair documentos HTML exige justificativa")
    resumo: list[dict[str, Any]] = []
    with con.transaction():
        if fontes:
            conhecidas = {r["fonte_codigo"] for r in con.execute(
                "SELECT fonte_codigo FROM coleta.fonte_vigente WHERE fonte_codigo = ANY(%s)", (fontes,))}  # fmt: skip
            if faltam := sorted(set(fontes) - conhecidas):
                raise ValueError(f"Fonte(s) desconhecida(s): {', '.join(faltam)}")
        for v in con.execute(SQL_HTML_A_REEXTRAIR, {"fontes": fontes or None}).fetchall():
            if not _eh_html(v["tipo_mime"], v["url"]):
                continue
            ext = con.execute(
                "SELECT extrator_versao FROM classificacao.extracao WHERE documento_versao_id = %s ORDER BY id DESC "
                "LIMIT 1",
                (v["id"],),
            ).fetchone()
            if ext is None or ext["extrator_versao"] == extr_doc.VERSAO:
                continue
            novo = None
            if not simular:
                novo = fila.enfileirar(
                    con,
                    fila="geral",
                    tipo="classificacao.extrair",
                    chave=f"extrair:rehtml:{v['id']}:{extr_doc.VERSAO}",
                    payload={"item_id": v["item_id"], "documento_versao_id": v["id"], "so_indexar": True},
                    prioridade=PRIORIDADE_GERAL,
                    agora=agora,
                    linha_de_base=True,
                    timeout_s=_timeout_limites(LIMITES_PDF_PADRAO),
                )
            resumo.append(
                {"documento_versao_id": v["id"], "item_id": v["item_id"], "titulo": v["titulo"], "url": v["url"],
                 "trabalho_novo": novo is not None}
            )  # fmt: skip
        if not simular:
            auditoria.registrar(
                con,
                ator=ator,
                tipo_ator="pessoa",
                entidade="classificacao.extracao",
                entidade_id=",".join(fontes) if fontes else "*",
                operacao="reextrair_html",
                antes=None,
                depois={"extrator_versao": extr_doc.VERSAO,
                        "documentos": [r["documento_versao_id"] for r in resumo]},
                justificativa=justificativa,
                origem="cli",
            )  # fmt: skip
    log.info("documentos HTML reenfileirados para extração", extra={"documentos": len(resumo), "simular": simular,
             "trabalhos_novos": sum(r["trabalho_novo"] for r in resumo)})  # fmt: skip
    return resumo


def _eh_html(tipo_mime: str | None, url: str) -> bool:
    mime, url = (tipo_mime or "").lower(), url.lower()
    if url.startswith("inlabs://") or (url.endswith(".xml") and "xml" in mime):
        return False
    if mime == "application/pdf" or url.endswith(".pdf"):
        return False
    return "html" in mime or url.endswith((".htm", ".html")) or not mime


def _enfileirar(
    con,
    ctx,
    *,
    tipo: str,
    chave: str,
    payload: dict,
    linha_de_base: bool,
    evento_id: int | None,
    fila_: str = "geral",
    prioridade: int = PRIORIDADE_GERAL,
) -> None:
    fila.enfileirar(
        con,
        fila=fila_,
        tipo=tipo,
        chave=chave,
        payload=payload,
        prioridade=prioridade,
        agora=ctx.relogio.agora(),
        linha_de_base=linha_de_base,
        evento_origem_id=evento_id,
        timeout_s=timeout_extrair(ctx) if tipo == "classificacao.extrair" else 300,
    )


@trabalhador.registrar_consumidor("classificacao", TIPOS_CONSUMIDOS)
def tratar_evento(con: psycopg.Connection, evento: dict[str, Any], ctx: fila.ContextoTrabalho) -> str:
    p, tipo, eid = evento["payload"], evento["tipo"], evento["id"]
    if tipo == "coleta.documento_nova_versao":
        tem_capitulos = con.execute(
            "SELECT 1 FROM coleta.capitulo_versao WHERE documento_versao_id = %s LIMIT 1", (p["documento_versao_id"],)
        ).fetchone()
        if tem_capitulos:
            _enfileirar(
                con,
                ctx,
                tipo="classificacao.classificar_regras",
                chave=f"regras:{p['item_id']}:doc:{p['documento_versao_id']}",
                payload={"item_id": p["item_id"]},
                linha_de_base=p.get("linha_de_base", False),
                evento_id=eid,
            )
            _, novos = enfileirar_capitulos_sem_extracao(
                con,
                documento_versao_id=p["documento_versao_id"],
                agora=ctx.relogio.agora(),
                timeout_s=timeout_extrair(ctx),
                linha_de_base=p.get("linha_de_base", False),
                evento_id=eid,
            )
            return f"texto compilado: só regras; {novos} capítulo(s) para a base do chatbot"
        _enfileirar(
            con,
            ctx,
            tipo="classificacao.extrair",
            chave=f"extrair:dv:{p['documento_versao_id']}",
            payload={"item_id": p["item_id"], "documento_versao_id": p["documento_versao_id"]},
            linha_de_base=p.get("linha_de_base", False),
            evento_id=eid,
        )
        return "extrair"
    if tipo == "coleta.item_criado":
        tem_doc = con.execute("SELECT 1 FROM coleta.documento WHERE item_id = %s LIMIT 1", (p["item_id"],)).fetchone()
        if tem_doc or p["natureza"] == "alteracao_capitulo":
            return "ignorado: o documento ou o capítulo dispara o fluxo"
        _enfileirar(
            con,
            ctx,
            tipo="classificacao.classificar_regras",
            chave=f"regras:{p['item_id']}:item",
            payload={"item_id": p["item_id"]},
            linha_de_base=p["linha_de_base"],
            evento_id=eid,
        )
        return "classificar_regras"
    if tipo == "coleta.capitulo_alterado":
        capitulo = p["capitulo_novo_id"] or p["capitulo_anterior_id"]
        _enfileirar(
            con,
            ctx,
            tipo="classificacao.extrair",
            chave=f"extrair:cap:{capitulo}:{p['item_id']}",
            payload={"item_id": p["item_id"], "capitulo_versao_id": capitulo},
            linha_de_base=False,
            evento_id=eid,
        )
        return "extrair capítulo"
    if tipo == "coleta.tabela_nova_versao":
        lb = p.get("linha_de_base", False)
        _enfileirar(
            con,
            ctx,
            tipo="classificacao.classificar_regras",
            chave=f"regras:{p['item_id']}:tab:{p['documento_versao_id']}",
            payload={"item_id": p["item_id"], "documento_versao_id": p["documento_versao_id"]},
            linha_de_base=lb,
            evento_id=eid,
        )
        if p.get("versao_anterior_id"):
            _enfileirar(
                con,
                ctx,
                tipo="classificacao.diff_tabela",
                chave=f"diff_tabela:{p['documento_versao_id']}",
                payload={
                    "item_id": p["item_id"],
                    "anterior_id": p["versao_anterior_id"],
                    "nova_id": p["documento_versao_id"],
                },
                linha_de_base=lb,
                evento_id=eid,
            )
        return "tabela"
    return "ignorado"


# ---- extrair ---------------------------------------------------------------------------------


def _extrair_documento(ctx, con, dv: dict[str, Any], com_tabelas: bool) -> ResultadoExtracao:
    arm = ctx.servicos["armazenamento"]
    mime = (dv["tipo_mime"] or "").lower()
    url = dv["url"].lower()
    if dv["url"].startswith("inlabs://") or (url.endswith(".xml") and "xml" in mime):
        return extr_doc.extrair_xml_inlabs(arm.abrir(dv["sha256"]))
    if mime == "application/pdf" or url.endswith(".pdf"):
        return extrair_pdf(
            arm.caminho(dv["sha256"]), ctx.servicos.get("limites_pdf", LIMITES_PDF_PADRAO), com_tabelas=com_tabelas
        )
    if "html" in mime or url.endswith((".htm", ".html")) or not mime:
        return extr_doc.extrair_html(arm.abrir(dv["sha256"]), seletor=dv.get("seletor_documento"))
    if mime.startswith("text/") or url.endswith(".csv"):
        return extr_doc.extrair_texto(arm.abrir(dv["sha256"]))
    return ResultadoExtracao("texto", extr_doc.VERSAO, (), "formato_nao_suportado", f"tipo {mime or 'desconhecido'}")


@fila.tarefa("classificacao.extrair", "geral")
def tarefa_extrair(ctx: fila.ContextoTrabalho, t: fila.Trabalho):
    p = t.payload
    with ctx.conectar() as con:
        item = con.execute(
            "SELECT id::text, papel, titulo, chave_canonica FROM coleta.item WHERE id = %s", (p["item_id"],)
        ).fetchone()
        if p.get("capitulo_versao_id"):
            cap = con.execute(
                "SELECT texto_sha256 FROM coleta.capitulo_versao WHERE id = %s", (p["capitulo_versao_id"],)
            ).fetchone()
            res = extr_doc.extrair_texto(ctx.servicos["armazenamento"].abrir(cap["texto_sha256"]))
            dv_id, origem = None, "capitulo"
        else:
            # seletor_documento: parâmetro da versão VIGENTE da fonte que capturou (ajuste vale no reprocessamento)
            dv = con.execute(
                """SELECT dv.id, dv.sha256, d.url, a.tipo_mime, fv.parametros->>'seletor_documento' AS seletor_documento
                     FROM coleta.documento_versao dv
                     JOIN coleta.documento d ON d.id = dv.documento_id JOIN nucleo.arquivo a ON a.sha256 = dv.sha256
                     LEFT JOIN coleta.captura c ON c.id = dv.captura_id
                     LEFT JOIN coleta.fonte_vigente fv ON fv.fonte_codigo = c.fonte_codigo
                    WHERE dv.id = %s""",
                (p["documento_versao_id"],),
            ).fetchone()
            com_tabelas = "nt-" in (item["chave_canonica"] or "") or "nota técnica" in item["titulo"].lower()
            res = _extrair_documento(ctx, con, dv, com_tabelas)
            dv_id, origem = dv["id"], "documento"
    if res.tipo_falha in ("limite_excedido", "erro_interno") and t.tentativas < t.max_tentativas:
        raise fila.FalhaTemporaria("erro_interno", res.detalhe or "limite excedido na extração")

    so_indexar = bool(p.get("so_indexar"))

    def gravar(con: psycopg.Connection) -> None:
        arm = ctx.servicos["armazenamento"]
        if so_indexar and p.get("capitulo_versao_id") and _capitulo_ja_extraido(con, p["capitulo_versao_id"]):
            return  # mesmo conteúdo já extraído por outro trabalho (corrida entre versões): não duplica trechos
        texto_sha = None
        if res.ok:
            corpo = {
                "paginas": [
                    {"n": pg.n, "texto": pg.texto, "tabelas": [list(map(list, tb)) for tb in pg.tabelas]}
                    for pg in res.paginas
                ]
            }
            texto_sha = arm.salvar(con, json.dumps(corpo, ensure_ascii=False).encode(), tipo_mime="application/json")
        eid = con.execute(
            """INSERT INTO classificacao.extracao (item_id, documento_versao_id, capitulo_versao_id, origem_texto,
                 metodo, extrator_versao, resultado, tipo_falha, detalhe, texto_sha256, paginas, caracteres)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
               ON CONFLICT DO NOTHING RETURNING id""",
            (
                p["item_id"],
                dv_id,
                p.get("capitulo_versao_id"),
                origem,
                res.metodo,
                res.extrator_versao,
                "sucesso" if res.ok else "falha",
                res.tipo_falha,
                res.detalhe,
                texto_sha,
                len(res.paginas),
                sum(len(pg.texto) for pg in res.paginas),
            ),
        ).fetchone()
        if eid is None:  # já extraído por esta versão do extrator (idempotente)
            if p.get("capitulo_versao_id") and not so_indexar:
                _classificar_com_extracao_existente(con, ctx, t, p["item_id"], p["capitulo_versao_id"])
            return
        if res.ok:
            eventos.publicar(
                con,
                esquemas.TextoExtraido(
                    item_id=p["item_id"],
                    extracao_id=eid["id"],
                    documento_versao_id=dv_id,
                    capitulo_versao_id=p.get("capitulo_versao_id"),
                    papel=item["papel"],
                    paginas=len(res.paginas),
                    metodo=res.metodo,
                ),
                origem=persistencia.ORIGEM_EVENTO,
            )
            if so_indexar:
                return  # só para a base do chatbot: sem classificação (nem relevância, item ou alerta)
            fila.enfileirar(
                con,
                fila="geral",
                tipo="classificacao.classificar_regras",
                chave=f"regras:{p['item_id']}:ext:{eid['id']}",
                payload={"item_id": p["item_id"], "extracao_id": eid["id"]},
                prioridade=PRIORIDADE_GERAL,
                agora=ctx.relogio.agora(),
                linha_de_base=t.linha_de_base,
            )
        elif so_indexar and not p.get("capitulo_versao_id"):
            # reprocessamento só para o chatbot: a falha fica registrada na extração, sem alerta nem pendência;
            # o chatbot continua com a última extração com sucesso
            log.warning(
                "reextração sem texto", extra={"item_id": p["item_id"], "tipo_falha": res.tipo_falha, "dv": dv_id}
            )
        else:
            eventos.publicar(
                con,
                esquemas.ExtracaoFalhou(
                    item_id=p["item_id"], documento_versao_id=dv_id, tipo_falha=res.tipo_falha, titulo=item["titulo"]
                ),
                origem=persistencia.ORIGEM_EVENTO,
                chave_agrupamento=f"extracao:{p['item_id']}",
            )

    return gravar


def _capitulo_ja_extraido(con, capitulo_versao_id: int) -> bool:
    """Há extração com sucesso de capítulo equivalente (mesmo documento, rótulo e hash)?"""
    return (
        con.execute(
            """SELECT 1 FROM coleta.capitulo_versao cv
                 JOIN coleta.documento_versao dv ON dv.id = cv.documento_versao_id
                WHERE cv.id = %s
                  AND EXISTS (SELECT 1 FROM classificacao.extracao e
                                JOIN coleta.capitulo_versao c2 ON c2.id = e.capitulo_versao_id
                                JOIN coleta.documento_versao d2 ON d2.id = c2.documento_versao_id
                               WHERE e.resultado = 'sucesso' AND e.texto_sha256 IS NOT NULL
                                 AND d2.documento_id = dv.documento_id AND c2.rotulo = cv.rotulo
                                 AND c2.hash_normalizado = cv.hash_normalizado)""",
            (capitulo_versao_id,),
        ).fetchone()
        is not None
    )


def _classificar_com_extracao_existente(con, ctx, t: fila.Trabalho, item_id: str, capitulo_versao_id: int) -> None:
    """Capítulo já extraído por outro item (ex.: capítulo removido, extraído antes na linha de base no item do
    documento): o item da alteração é classificado com essa extração, em vez de ficar sem classificação."""
    e = con.execute(
        """SELECT id, item_id::text FROM classificacao.extracao
            WHERE capitulo_versao_id = %s AND resultado = 'sucesso' ORDER BY id DESC LIMIT 1""",
        (capitulo_versao_id,),
    ).fetchone()
    if e is None or e["item_id"] == item_id:
        return  # reexecução do próprio trabalho: a classificação já foi enfileirada na primeira vez
    fila.enfileirar(
        con,
        fila="geral",
        tipo="classificacao.classificar_regras",
        chave=f"regras:{item_id}:ext:{e['id']}",
        payload={"item_id": item_id, "extracao_id": e["id"]},
        prioridade=PRIORIDADE_GERAL,
        agora=ctx.relogio.agora(),
        linha_de_base=t.linha_de_base,
    )


# ---- classificar por regras -------------------------------------------------------------------


def carregar_item(
    con, armazenamento, item_id: str, extracao_id: int | None = None
) -> tuple[ItemParaClassificar, int | None]:
    i = con.execute(
        """SELECT i.id::text, i.papel, i.natureza, i.titulo, i.chave_canonica, i.publicado_em,
                  o.fonte_codigo, o.metadados
           FROM coleta.item i JOIN LATERAL (SELECT fonte_codigo, metadados FROM coleta.ocorrencia
                                            WHERE item_id = i.id ORDER BY id LIMIT 1) o ON true
           WHERE i.id = %s""",
        (item_id,),
    ).fetchone()
    if extracao_id is None:
        e = persistencia.extracao_do_item(con, item_id)
    else:
        e = con.execute("SELECT id, texto_sha256 FROM classificacao.extracao WHERE id = %s", (extracao_id,)).fetchone()
    paginas: tuple[str, ...] = ()
    if e:
        paginas = tuple(pg["texto"] for pg in json.loads(armazenamento.abrir(e["texto_sha256"]))["paginas"])
    publicado = tempo.hoje_local_de(i["publicado_em"]) if i["publicado_em"] else None
    return ItemParaClassificar(
        item_id=i["id"],
        papel=i["papel"],
        natureza=i["natureza"],
        titulo=i["titulo"],
        fonte_codigo=i["fonte_codigo"],
        chave_canonica=i["chave_canonica"],
        publicado_em=publicado,
        metadados=dict(i["metadados"] or {}),
        paginas=paginas,
    ), (e["id"] if e else None)


@fila.tarefa("classificacao.classificar_regras", "geral")
def tarefa_classificar_regras(ctx: fila.ContextoTrabalho, t: fila.Trabalho):
    regras, perfil = _regras(ctx), _perfil(ctx)
    with ctx.conectar() as con:
        item, extracao_id = carregar_item(
            con, ctx.servicos["armazenamento"], t.payload["item_id"], t.payload.get("extracao_id")
        )
    r = regras.aplicar(item, perfil)
    vai_ao_llm = bool(r.faltando) and _llm_ligado(ctx)

    def gravar(con: psycopg.Connection) -> None:
        if vai_ao_llm:
            fila.enfileirar(
                con,
                fila="ia",
                tipo="classificacao.classificar_llm",
                chave=f"llm:{item.item_id}:{extracao_id}:{r.regras_versao}",
                payload={"item_id": item.item_id, "extracao_id": extracao_id},
                prioridade=PRIORIDADE_LLM,
                agora=ctx.relogio.agora(),
                linha_de_base=t.linha_de_base,
            )
            return
        persistencia.gravar(
            con,
            persistencia.NovaClassificacao(
                item_id=item.item_id,
                tipo=r.tipo,
                tipo_detalhe=r.tipo_detalhe,
                tributos=r.tributos,
                temas=r.temas,
                datas=r.datas,
                vigencia_estado=r.vigencia_estado,
                regras_versao=r.regras_versao,
                extracao_id=extracao_id,
                perfil_versao=perfil.versao,
                nt_portal=r.nt_portal,
                nt_numero=r.nt_numero,
                nt_versao=r.nt_versao,
                linha_de_base=t.linha_de_base,
            ),
        )
        enfileirar_diff_nt(con, ctx, item, r, extracao_id, t.linha_de_base)

    return gravar


def enfileirar_diff_nt(con, ctx, item: ItemParaClassificar, r, extracao_id: int | None, linha_de_base: bool) -> None:
    if (
        r.tipo is None
        or r.tipo.valor != "nota_tecnica"
        or not r.nt_numero
        or extracao_id is None
        or item.fonte_codigo not in _regras(ctx).fontes_diff_nt
    ):
        return
    fila.enfileirar(
        con,
        fila="geral",
        tipo="classificacao.diff_nt",
        chave=f"diff_nt:{extracao_id}",
        payload={
            "item_id": item.item_id,
            "extracao_id": extracao_id,
            "nt_portal": r.nt_portal,
            "nt_numero": r.nt_numero,
            "nt_versao": r.nt_versao,
        },
        prioridade=PRIORIDADE_GERAL,
        agora=ctx.relogio.agora(),
        linha_de_base=linha_de_base,
    )


# ---- diff de NT --------------------------------------------------------------------------------


def _paginas(armazenamento, texto_sha256: str) -> list[Pagina]:
    dados = json.loads(armazenamento.abrir(texto_sha256))
    return [
        Pagina(
            pg["n"], pg["texto"], tuple(tuple(tuple(c for c in linha) for linha in tb) for tb in pg.get("tabelas", []))
        )
        for pg in dados["paginas"]
    ]


@fila.tarefa("classificacao.diff_nt", "geral")
def tarefa_diff_nt(ctx: fila.ContextoTrabalho, t: fila.Trabalho):
    p = t.payload
    arm = ctx.servicos["armazenamento"]
    with ctx.conectar() as con:
        nova = con.execute("SELECT * FROM classificacao.extracao WHERE id = %s", (p["extracao_id"],)).fetchone()
        # versão anterior da mesma NT (mesmo portal e número), classificada antes desta (D002-12)
        ant = con.execute(
            """SELECT c.item_id::text AS item_id, c.nt_versao, e.id AS extracao_id, e.texto_sha256
               FROM classificacao.vigente c JOIN classificacao.extracao e ON e.id = c.extracao_id
               WHERE c.nt_portal = %s AND c.nt_numero = %s AND e.id < %s AND e.resultado = 'sucesso'
               ORDER BY e.id DESC LIMIT 1""",
            (p["nt_portal"], p["nt_numero"], p["extracao_id"]),
        ).fetchone()
    if ant is None:
        return None  # primeira versão conhecida desta NT: nada a comparar
    parser = ctx.servicos.get("parser_nt") or nt_mod.ParserNT(Path("config/classificacao.yaml"), _regras(ctx))
    pag_a, pag_n = _paginas(arm, ant["texto_sha256"]), _paginas(arm, nova["texto_sha256"])
    est_a, est_n = parser.analisar(pag_a), parser.analisar(pag_n)
    entradas = nt_mod.comparar(est_a, est_n)
    textual = nt_mod.diff_textual(pag_a, pag_n)

    def gravar(con: psycopg.Connection) -> None:
        sha_txt = arm.salvar(con, textual.encode(), tipo_mime="text/plain; charset=utf-8")
        qtd = {s: sum(1 for e in entradas if e.secao == s) for s in ("campo", "regra", "data")}
        diff = con.execute(
            """INSERT INTO classificacao.diff_nt (item_id, item_anterior_id, extracao_anterior_id, extracao_nova_id,
                 nt_portal, nt_numero, versao_anterior, versao_nova, diff_versao, qtd_campos, qtd_regras, qtd_datas,
                 sem_alteracao_estrutural, estrutura_parcial, diff_textual_sha256, linha_de_base)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
               ON CONFLICT DO NOTHING RETURNING id""",
            (
                p["item_id"],
                ant["item_id"],
                ant["extracao_id"],
                p["extracao_id"],
                p["nt_portal"],
                p["nt_numero"],
                ant["nt_versao"],
                p.get("nt_versao"),
                parser.versao,
                qtd["campo"],
                qtd["regra"],
                qtd["data"],
                not entradas,
                est_a.estrutura_parcial or est_n.estrutura_parcial,
                sha_txt,
                t.linha_de_base,
            ),
        ).fetchone()
        if diff is None:
            return
        for e in entradas:
            con.execute(
                """INSERT INTO classificacao.diff_nt_entrada (diff_id, secao, operacao, chave, atributo, valor_anterior,
                     valor_novo, pagina_anterior, pagina_nova, trecho_anterior, trecho_novo, origem)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'regra')""",
                (
                    diff["id"],
                    e.secao,
                    e.operacao,
                    e.chave,
                    e.atributo,
                    e.valor_anterior,
                    e.valor_novo,
                    e.pagina_anterior,
                    e.pagina_nova,
                    e.trecho_anterior,
                    e.trecho_novo,
                ),
            )
        producao = est_n.datas.get("producao")
        eventos.publicar(
            con,
            esquemas.DiffNtGerado(
                item_id=p["item_id"],
                item_anterior_id=ant["item_id"],
                diff_id=diff["id"],
                nt_numero=p["nt_numero"],
                versao_anterior=ant["nt_versao"],
                versao_nova=p.get("nt_versao"),
                qtd_campos=qtd["campo"],
                qtd_regras=qtd["regra"],
                qtd_datas=qtd["data"],
                sem_alteracao_estrutural=not entradas,
                producao_nova=producao.data if producao else None,
                linha_de_base=t.linha_de_base,
            ),
            origem=persistencia.ORIGEM_EVENTO,
        )

    return gravar


@fila.ao_falhar("classificacao.diff_nt")
def diff_nt_falhou(con, ctx, t: fila.Trabalho, causa: str) -> None:
    eventos.publicar(
        con, esquemas.DiffNtFalhou(item_id=t.payload["item_id"], motivo=causa), origem=persistencia.ORIGEM_EVENTO
    )


# ---- diff de tabela ----------------------------------------------------------------------------


@fila.tarefa("classificacao.diff_tabela", "geral")
def tarefa_diff_tabela(ctx: fila.ContextoTrabalho, t: fila.Trabalho):
    p = t.payload
    arm = ctx.servicos["armazenamento"]
    with ctx.conectar() as con:
        versoes = {
            r["id"]: r
            for r in con.execute(
                """SELECT dv.id, dv.sha256, f.parametros FROM coleta.documento_versao dv
               JOIN coleta.captura c ON c.id = dv.captura_id JOIN coleta.fonte_versao f ON f.id = c.fonte_versao_id
               WHERE dv.id = ANY(%s)""",
                ([p["anterior_id"], p["nova_id"]],),
            )
        }
    params = versoes[p["nova_id"]]["parametros"]
    if params.get("formato", "csv") not in ("csv", "desconhecido"):
        raise fila.FalhaDefinitiva("erro_interno", f"diff de tabela {params.get('formato')} depende da D001-12")
    try:
        chave, a = tabela_diff.ler_csv(
            arm.abrir(versoes[p["anterior_id"]]["sha256"]),
            separador=params.get("separador_csv", ";"),
            codificacao=params.get("codificacao_csv", "utf-8-sig"),
            coluna_chave=params.get("coluna_chave"),
        )
        _, n = tabela_diff.ler_csv(
            arm.abrir(versoes[p["nova_id"]]["sha256"]),
            separador=params.get("separador_csv", ";"),
            codificacao=params.get("codificacao_csv", "utf-8-sig"),
            coluna_chave=params.get("coluna_chave"),
        )
    except tabela_diff.TabelaIlegivel as erro:
        raise fila.FalhaDefinitiva("erro_interno", str(erro)) from None
    entradas = tabela_diff.comparar(a, n, chave)

    def gravar(con: psycopg.Connection) -> None:
        qtd = {op: sum(1 for e in entradas if e.operacao == op) for op in ("incluido", "removido", "alterado")}
        diff = con.execute(
            """INSERT INTO classificacao.diff_tabela (item_id, documento_versao_anterior_id, documento_versao_nova_id,
                 qtd_incluidos, qtd_removidos, qtd_alterados, diff_versao) VALUES (%s, %s, %s, %s, %s, %s, %s)
               ON CONFLICT DO NOTHING RETURNING id""",
            (
                p["item_id"],
                p["anterior_id"],
                p["nova_id"],
                qtd["incluido"],
                qtd["removido"],
                qtd["alterado"],
                tabela_diff.VERSAO,
            ),
        ).fetchone()
        if diff is None:
            return
        for e in entradas:
            con.execute(
                """INSERT INTO classificacao.diff_tabela_entrada (diff_id, codigo, operacao, coluna,
                             valor_anterior, valor_novo) VALUES (%s, %s, %s, %s, %s, %s)""",
                (diff["id"], e.codigo, e.operacao, e.coluna, e.valor_anterior, e.valor_novo),
            )
        eventos.publicar(
            con,
            esquemas.DiffTabelaGerado(
                item_id=p["item_id"],
                diff_id=diff["id"],
                qtd_incluidos=qtd["incluido"],
                qtd_removidos=qtd["removido"],
                qtd_alterados=qtd["alterado"],
            ),
            origem=persistencia.ORIGEM_EVENTO,
        )

    return gravar


# ---- classificar por LLM (002-T13) -------------------------------------------------------------

JANELA_PALAVRAS = (
    "vigor",
    "vigência",
    "vigencia",
    "produção",
    "producao",
    "homologação",
    "homologacao",
    "a partir de",
    "prazo",
    "efeitos",
)


def janela_de_texto(item: ItemParaClassificar, max_caracteres: int) -> str:
    """Título, ementa, início do texto e janelas em torno das palavras de data (plano §7.3)."""
    texto = item.texto
    partes = [texto[: max_caracteres // 2]]
    baixo = texto.lower()
    for palavra in JANELA_PALAVRAS:
        inicio = 0
        while (i := baixo.find(palavra, inicio)) != -1 and sum(map(len, partes)) < max_caracteres:
            partes.append(texto[max(0, i - 400) : i + 400])
            inicio = i + len(palavra)
    janela, vistos = [], set()
    for p in partes:
        p = p.strip()
        if p and p not in vistos:
            vistos.add(p)
            janela.append(p)
    return "\n[...]\n".join(janela)[:max_caracteres]


def _especializar(r, perfil: Perfil):
    def aplicar(schema: dict) -> dict:
        props = schema["properties"]
        if "tipo" not in r.faltando:  # só fica aberto o que as regras declararam faltando
            props["tipo"] = {"type": "null"}
            props["tipo_trecho"] = {"type": "null"}
        if "tributos" not in r.faltando:
            props["tributos"]["maxItems"] = 0
        if "temas" not in r.faltando or not perfil.temas:
            props["temas"]["maxItems"] = 0
        else:
            schema["$defs"]["TemaIA"]["properties"]["codigo"] = {"enum": sorted(perfil.codigos)}
        if "datas" not in r.faltando:
            props["datas"]["maxItems"] = 0
        return schema

    return aplicar


@fila.tarefa("classificacao.classificar_llm", "ia")
def tarefa_classificar_llm(ctx: fila.ContextoTrabalho, t: fila.Trabalho):
    from datetime import date as _date

    from painel.classificacao.ia_modelos import SaidaClassificacao
    from painel.classificacao.regras import Atributo, DataRegra
    from painel.nucleo import texto as ntexto

    servico = ctx.servicos.get("ia")
    if servico is None:
        raise fila.FalhaDefinitiva("erro_interno", "serviço de IA não configurado no trabalhador")
    regras, perfil = _regras(ctx), _perfil(ctx)
    with ctx.conectar() as con:
        item, extracao_id = carregar_item(
            con, ctx.servicos["armazenamento"], t.payload["item_id"], t.payload.get("extracao_id")
        )
    r = regras.aplicar(item, perfil)
    cfg = servico.tarefas.tarefa("classificacao")
    janela = janela_de_texto(item, cfg.max_tokens_entrada * 4)
    resolvido = {
        "tipo": r.tipo.valor if r.tipo else None,
        "tributos": [a.valor for a in r.tributos],
        "temas": [a.valor for a in r.temas],
        "vigencia": r.vigencia_estado,
    }
    saida = servico.executar(
        "classificacao",
        texto_norma={"titulo": item.titulo, "texto": janela},
        contexto={
            "temas": "; ".join(f"{tm.codigo}: {', '.join(tm.palavras_chave)}" for tm in perfil.temas),
            "resolvido": json.dumps(resolvido, ensure_ascii=False),
        },
        Modelo=SaidaClassificacao,
        especializar=_especializar(r, perfil),
        tentativa=t.tentativas,
    )
    d = saida.dados
    texto_prova = saida.texto_enviado.get("titulo", "") + "\n" + saida.texto_enviado.get("texto", "")  # janela enviada
    descartes: list[tuple[str, str | None, str]] = []
    divergencias: list[tuple[str, str, str | None, str | None]] = []

    def provado(trecho: str | None) -> bool:
        return bool(trecho) and ntexto.contem_trecho(texto_prova, trecho)

    tipo = r.tipo
    if d.tipo is not None:
        if r.tipo is not None:
            if d.tipo != r.tipo.valor:  # vale a regra (P2)
                divergencias.append(("tipo", r.tipo.valor, d.tipo, d.tipo_trecho))
            else:
                descartes.append(("tipo", d.tipo, "campo_resolvido_por_regra"))
        elif "tipo" in r.faltando and provado(d.tipo_trecho):
            tipo = Atributo(
                "tipo", d.tipo, "llm", trecho=d.tipo_trecho, pagina=ntexto.pagina_do_trecho(item.paginas, d.tipo_trecho)
            )
        else:
            descartes.append(("tipo", d.tipo, "trecho_nao_encontrado"))
    tributos = list(r.tributos)
    for tb in d.tributos:
        if "tributos" not in r.faltando:
            descartes.append(("tributo", tb.codigo, "campo_resolvido_por_regra"))
        elif provado(tb.trecho):
            tributos.append(
                Atributo(
                    "tributo",
                    tb.codigo,
                    "llm",
                    trecho=tb.trecho,
                    pagina=ntexto.pagina_do_trecho(item.paginas, tb.trecho),
                )
            )
        else:
            descartes.append(("tributo", tb.codigo, "trecho_nao_encontrado"))
    temas = list(r.temas)
    for tm in d.temas:
        if tm.codigo not in perfil.codigos:
            log.warning("tema fora do perfil descartado", extra={"item": item.item_id, "tema": tm.codigo})
            descartes.append(("tema", tm.codigo, "tema_inexistente"))
        elif "temas" not in r.faltando:
            descartes.append(("tema", tm.codigo, "campo_resolvido_por_regra"))
        elif provado(tm.trecho):
            temas.append(
                Atributo(
                    "tema", tm.codigo, "llm", trecho=tm.trecho, pagina=ntexto.pagina_do_trecho(item.paginas, tm.trecho)
                )
            )
        else:
            descartes.append(("tema", tm.codigo, "trecho_nao_encontrado"))
    datas = list(r.datas)
    for dt in d.datas:
        if "datas" not in r.faltando:
            descartes.append(("data", dt.data, "campo_resolvido_por_regra"))
            continue
        if not provado(dt.trecho):
            descartes.append(("data", dt.data, "trecho_nao_encontrado"))
            continue
        if dt.expressao_relativa:  # ADR-22: relativa calculada por código; a data do LLM é ignorada
            calculadas = ntexto.datas_relativas(dt.trecho, publicado_em=item.publicado_em)
            if calculadas:
                datas.append(
                    DataRegra(
                        dt.tipo,
                        calculadas[0].data,
                        dt.trecho,
                        "llm_relativa_por_codigo",
                        ntexto.pagina_do_trecho(item.paginas, dt.trecho),
                        dt.expressao_relativa,
                    )
                )
            else:
                descartes.append(("data", dt.expressao_relativa, "data_nao_literal"))
            continue
        try:
            valor = _date.fromisoformat(dt.data) if dt.data else None
        except ValueError:
            valor = None
        if valor is None or not ntexto.data_no_trecho(valor, dt.trecho):
            descartes.append(("data", dt.data, "data_nao_literal"))  # CA002-07
            continue
        datas.append(DataRegra(dt.tipo, valor, dt.trecho, "llm", ntexto.pagina_do_trecho(item.paginas, dt.trecho)))
    if r.vigencia_estado == "nao_aplicavel":
        vigencia = "nao_aplicavel"
    else:
        vigencia = "identificada" if any(x.tipo_data == "vigencia" for x in datas) else "nao_identificada"

    def gravar(con: psycopg.Connection) -> None:
        cid, _ = persistencia.gravar(
            con,
            persistencia.NovaClassificacao(
                item_id=item.item_id,
                tipo=tipo,
                tipo_detalhe=r.tipo_detalhe,
                tributos=tributos,
                temas=temas,
                datas=datas,
                vigencia_estado=vigencia,
                regras_versao=r.regras_versao,
                extracao_id=extracao_id,
                perfil_versao=perfil.versao,
                nt_portal=r.nt_portal,
                nt_numero=r.nt_numero,
                nt_versao=r.nt_versao,
                prompt_versao=saida.prompt_versao,
                schema_versao=saida.schema_versao,
                modelo=saida.modelo,
                adaptador=saida.adaptador,
                ia_chamada_id=saida.ia_chamada_id,
                linha_de_base=t.linha_de_base,
            ),
        )
        for campo, valor, motivo in descartes:
            con.execute(
                """INSERT INTO classificacao.descarte_ia (ia_chamada_id, item_id, campo, valor, motivo)
                           VALUES (%s, %s, %s, %s, %s)""",
                (saida.ia_chamada_id, item.item_id, campo, None if valor is None else str(valor), motivo),
            )
        for campo, v_regra, v_llm, trecho in divergencias:
            con.execute(
                """INSERT INTO classificacao.divergencia (classificacao_id, campo, valor_regra, valor_llm,
                             trecho_llm) VALUES (%s, %s, %s, %s, %s)""",
                (cid, campo, v_regra, v_llm, trecho),
            )
        enfileirar_diff_nt(con, ctx, item, r, extracao_id, t.linha_de_base)

    return gravar


@fila.ao_falhar("classificacao.classificar_llm")
def classificar_llm_falhou(con, ctx, t: fila.Trabalho, causa: str) -> None:
    titulo = con.execute("SELECT titulo FROM coleta.item WHERE id = %s", (t.payload["item_id"],)).fetchone()
    eventos.publicar(
        con,
        esquemas.ClassificacaoPendente(
            item_id=t.payload["item_id"],
            motivo=causa,
            tentativas=t.tentativas,
            titulo=titulo["titulo"] if titulo else "",
        ),
        origem=persistencia.ORIGEM_EVENTO,
        chave_agrupamento=f"pendente:{t.payload['item_id']}",
    )


@fila.ao_falhar("classificacao.extrair")
def extrair_falhou(con, ctx, t: fila.Trabalho, causa: str) -> None:
    """Extração que esgotou as tentativas (ex.: OCR além do prazo) vira falha visível, nunca 'aguardando'."""
    p = t.payload
    item = con.execute("SELECT titulo FROM coleta.item WHERE id = %s", (p["item_id"],)).fetchone()
    tipo = "limite_excedido" if causa in ("timeout", "arrendamento_vencido") else "erro_interno"
    con.execute(
        """INSERT INTO classificacao.extracao (item_id, documento_versao_id, capitulo_versao_id, origem_texto, metodo,
             extrator_versao, resultado, tipo_falha, detalhe) VALUES (%s, %s, %s, %s, 'texto', %s, 'falha', %s, %s)""",
        (
            p["item_id"],
            p.get("documento_versao_id"),
            p.get("capitulo_versao_id"),
            "capitulo" if p.get("capitulo_versao_id") else "documento",
            extr_doc.VERSAO,
            tipo,
            f"extração não concluída após {t.tentativas} tentativa(s) ({causa})",
        ),
    )
    eventos.publicar(
        con,
        esquemas.ExtracaoFalhou(
            item_id=p["item_id"],
            documento_versao_id=p.get("documento_versao_id"),
            tipo_falha=tipo,
            titulo=item["titulo"] if item else "",
        ),
        origem=persistencia.ORIGEM_EVENTO,
        chave_agrupamento=f"extracao:{p['item_id']}",
    )
