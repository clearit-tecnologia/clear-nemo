"""Consumidor `classificacao` e tarefas da fila (plano 002 §4 e §6; tarefas 002-T09, T11, T13, T16, T17).

Fluxo por evento da coleta:
- `documento_nova_versao` → `extrair` (geral) → `classificar_regras` (geral) → `classificar_llm` (ia) só se
  faltar algo e o item for oficial → se NT de fonte do escopo: `diff_nt` (geral). Versão de documento que é
  o texto compilado por capítulo (Planalto) não é extraída inteira: os capítulos alterados já viram itens.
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
        # Princípio 5 / risco R9: sem o Perfil Fiscal (spec 003) os temas não podem ser validados.
        raise fila.FalhaDefinitiva("erro_interno", "Perfil Fiscal não carregado (spec 003); classificação suspensa")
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
                chave=f"regras:{p['item_id']}:doc",
                payload={"item_id": p["item_id"]},
                linha_de_base=p.get("linha_de_base", False),
                evento_id=eid,
            )
            return "texto compilado: só regras"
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
        return extr_doc.extrair_html(arm.abrir(dv["sha256"]))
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
            dv = con.execute(
                """SELECT dv.id, dv.sha256, d.url, a.tipo_mime FROM coleta.documento_versao dv
                   JOIN coleta.documento d ON d.id = dv.documento_id JOIN nucleo.arquivo a ON a.sha256 = dv.sha256
                   WHERE dv.id = %s""",
                (p["documento_versao_id"],),
            ).fetchone()
            com_tabelas = "nt-" in (item["chave_canonica"] or "") or "nota técnica" in item["titulo"].lower()
            res = _extrair_documento(ctx, con, dv, com_tabelas)
            dv_id, origem = dv["id"], "documento"
    if res.tipo_falha in ("limite_excedido",) and t.tentativas < t.max_tentativas:
        raise fila.FalhaTemporaria("erro_interno", res.detalhe or "limite excedido na extração")

    def gravar(con: psycopg.Connection) -> None:
        arm = ctx.servicos["armazenamento"]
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
        if eid is None:
            return  # já extraído por esta versão do extrator (idempotente)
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
        e = con.execute(
            """SELECT id, texto_sha256 FROM classificacao.extracao WHERE item_id = %s AND resultado = 'sucesso'
                           ORDER BY id DESC LIMIT 1""",
            (item_id,),
        ).fetchone()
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
