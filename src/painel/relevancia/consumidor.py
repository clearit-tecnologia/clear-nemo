"""Consumidor `relevancia` e tarefas da fila (plano 004 §4, ADR-40 e ADR-45).

| Evento | Ação |
| --- | --- |
| `classificacao.concluida` | NT com `diff_nt` pendente: espera o diff; senão, `relevancia.avaliar` (`classificacao`) |
| `classificacao.diff_nt_gerado`, `diff_nt_falhou`, `diff_tabela_gerado` | `relevancia.avaliar` (gatilho `diff`) |

`relevancia.avaliar` (fila `geral`): camada 1 e consolidação; se a camada 1 não decide, reaproveita a camada 2
vigente quando texto e perfil são os mesmos; senão enfileira `relevancia.camada2` (fila `ia`, prioridade 30 para
oficiais e 35 para complementares; linha de base 90). A camada 2 chama o LLM fora da transação e grava junto com a
conclusão do trabalho. Falha persistente → `relevancia.pendente` (P5).

O registro no `trabalhador` (lista `MODULOS_FEATURES`) e os serviços `perfil_vigente` e `resumo_referencia` do
contexto ficam para a fase 2.
"""

from __future__ import annotations

import logging
from typing import Any

import psycopg

from painel import trabalhador
from painel.nucleo import eventos, fila, tempo
from painel.nucleo.eventos import esquemas
from painel.relevancia import avaliacao, camada1, camada2, persistencia
from painel.relevancia import config as rconfig
from painel.relevancia.tipos import PerfilRelevancia

log = logging.getLogger(__name__)
CONSUMIDOR = "relevancia"
PRIORIDADE_GERAL = 50
TIPOS_CONSUMIDOS = [
    "classificacao.concluida",
    "classificacao.diff_nt_gerado",
    "classificacao.diff_nt_falhou",
    "classificacao.diff_tabela_gerado",
]


# ---- serviços (injetados no ContextoTrabalho pelo processo; fase 2) ----------------------------


def _cfg(ctx: fila.ContextoTrabalho) -> rconfig.ConfigRelevancia:
    if "relevancia_config" not in ctx.servicos:
        ctx.servicos["relevancia_config"] = rconfig.carregar()
    return ctx.servicos["relevancia_config"]


def _perfil(ctx: fila.ContextoTrabalho, con: psycopg.Connection) -> PerfilRelevancia:
    """Serviço `perfil_vigente` (callable → `PerfilVigente`); sem ele, lê pelo `LeitorPerfil` na conexão dada."""
    from painel.referencia.perfil import LeitorPerfil, PerfilAusente, PerfilCorrompido

    servico = ctx.servicos.get("perfil_vigente")
    try:
        vigente = servico() if callable(servico) else LeitorPerfil().vigente(con)
    except PerfilAusente:
        log.error("Perfil Fiscal não gravado; avaliação de relevância adiada")
        raise fila.Adiar("perfil_ausente", "rode `painel referencia semear`", segundos=3600) from None
    except PerfilCorrompido as erro:
        raise fila.FalhaDefinitiva("perfil_corrompido", str(erro)) from None
    return PerfilRelevancia.de_vigente(vigente)


def _resumo_referencia(ctx: fila.ContextoTrabalho, con: psycopg.Connection) -> str:
    """Resumo agregado das tabelas de referência (Princípio 4). Serviço `resumo_referencia(con) -> str` ou a porta
    padrão da 003."""
    servico = ctx.servicos.get("resumo_referencia")
    if callable(servico):
        return servico(con)
    from painel.nucleo import config
    from painel.referencia import resumo
    from painel.referencia.fontes import criar_fonte

    cfg = ctx.servicos.get("config")
    ambiente = cfg.ambiente if cfg is not None else config.carregar_ambiente()
    return resumo.resumo_agregado(con, criar_fonte(ambiente=ambiente), resumo.k_minimo_configurado()).como_texto()


# ---- consumidor ------------------------------------------------------------------------------


def _diff_nt_pendente(con: psycopg.Connection, item_id: str) -> bool:
    return (
        con.execute(
            """SELECT 1 FROM nucleo.trabalho WHERE tipo = 'classificacao.diff_nt'
                AND estado IN ('pendente', 'em_execucao') AND payload->>'item_id' = %s LIMIT 1""",
            (item_id,),
        ).fetchone()
        is not None
    )


def _enfileirar_avaliar(con, ctx, *, item_id: str, chave: str, gatilho: str, evento_id: int, **extra) -> None:
    c = con.execute(
        "SELECT id::text, linha_de_base FROM classificacao.vigente WHERE item_id = %s", (item_id,)
    ).fetchone()
    if c is None:
        return
    fila.enfileirar(
        con,
        fila="geral",
        tipo="relevancia.avaliar",
        chave=f"relevancia:{item_id}:{c['id']}:{chave}",
        payload={"item_id": item_id, "classificacao_id": c["id"], "gatilho": gatilho} | extra,
        prioridade=PRIORIDADE_GERAL,
        agora=ctx.relogio.agora(),
        linha_de_base=c["linha_de_base"],
        evento_origem_id=evento_id,
    )


@trabalhador.registrar_consumidor(CONSUMIDOR, TIPOS_CONSUMIDOS)
def tratar_evento(con: psycopg.Connection, evento: dict[str, Any], ctx: fila.ContextoTrabalho) -> str:
    p, tipo, eid = evento["payload"], evento["tipo"], evento["id"]
    item_id = p["item_id"]
    if tipo == "classificacao.concluida":
        if p.get("tipo_item") == "nota_tecnica" and _diff_nt_pendente(con, item_id):
            return "aguardando o diff da NT"  # ADR-45: avaliar duas vezes geraria dois eventos
        _enfileirar_avaliar(con, ctx, item_id=item_id, chave="0", gatilho="classificacao", evento_id=eid)
        return "avaliar"
    if tipo == "classificacao.diff_nt_gerado":
        _enfileirar_avaliar(
            con, ctx, item_id=item_id, chave=f"nt{p['diff_id']}", gatilho="diff", evento_id=eid, diff_nt_id=p["diff_id"]
        )
        return "avaliar após diff de NT"
    if tipo == "classificacao.diff_nt_falhou":
        _enfileirar_avaliar(con, ctx, item_id=item_id, chave=f"ntfalhou{eid}", gatilho="diff", evento_id=eid)
        return "avaliar sem diff (diff falhou)"
    if tipo == "classificacao.diff_tabela_gerado":
        _enfileirar_avaliar(
            con, ctx, item_id=item_id, chave=f"tab{p['diff_id']}", gatilho="diff", evento_id=eid,
            diff_tabela_id=p["diff_id"],
        )  # fmt: skip
        return "avaliar após diff de tabela"
    return "ignorado"


# ---- tarefa relevancia.avaliar (geral) ---------------------------------------------------------


def _ja_avaliado(v: dict[str, Any] | None, e: avaliacao.EntradaItem) -> bool:
    """Idempotência: a vigente já parte desta classificação e destes diffs (ex.: semente da demo, evento repetido)."""
    return (
        v is not None
        and str(v["classificacao_id"]) == e.classificacao_id
        and v["diff_nt_id"] == e.diff_nt_id
        and v["diff_tabela_id"] == e.diff_tabela_id
    )


def _prioridade_camada2(cfg_ia, papel: str) -> int:
    """30 para oficiais e 35 para complementares (D004-15); a linha de base sobe para 90 em `fila.enfileirar`."""
    if cfg_ia is None:
        return 30 if papel == "oficial" else 35
    if papel == "oficial":
        return cfg_ia.prioridade
    return int((cfg_ia.model_extra or {}).get("prioridade_complementar", cfg_ia.prioridade + 5))


@fila.tarefa("relevancia.avaliar", "geral")
def tarefa_avaliar(ctx: fila.ContextoTrabalho, t: fila.Trabalho):
    p = t.payload
    cfg = _cfg(ctx)
    hoje = tempo.hoje_local(ctx.relogio)
    with ctx.conectar() as con:
        perfil = _perfil(ctx, con)
        e = avaliacao.carregar_entrada(
            con,
            ctx.servicos["armazenamento"],
            p["item_id"],
            diff_nt_id=p.get("diff_nt_id"),
            diff_tabela_id=p.get("diff_tabela_id"),
        )
        if e is None or e.classificacao_id != p["classificacao_id"]:
            return None  # classificação mais nova já gerou o próprio trabalho
        v = persistencia.vigente(con, e.item_id)
        if _ja_avaliado(v, e) and p["gatilho"] != "reprocessamento":
            return None
        r1 = camada1.avaliar(e.para_camada1(), perfil, cfg)
        reaproveitar = (
            not r1.decidiu
            and v is not None
            and v["camada"] == "2"
            and v["extracao_id"] == e.extracao_id
            and v["perfil_versao"] == perfil.versao
        )
        base = None
        if r1.decidiu:
            base = avaliacao.base_camada1(e, r1)
        elif reaproveitar:
            assert v is not None
            base = avaliacao.base_da_vigente(
                v, persistencia.motivos_de(con, v["id"]), persistencia.trechos_de(con, v["id"]), e.leiaute_resolvido
            )

    def gravar(con: psycopg.Connection) -> None:
        if base is None:  # camada 2 no LLM (fila ia)
            cfg_ia = ctx.servicos["ia"].tarefas.tarefa(camada2.TAREFA) if ctx.servicos.get("ia") else None
            fila.enfileirar(
                con,
                fila="ia",
                tipo="relevancia.camada2",
                chave=f"relevancia2:{e.item_id}:{e.classificacao_id}:{e.diff_nt_id or 0}:{e.diff_tabela_id or 0}",
                payload=p,
                prioridade=_prioridade_camada2(cfg_ia, e.papel),
                agora=ctx.relogio.agora(),
                linha_de_base=e.linha_de_base,
                max_tentativas=cfg_ia.max_tentativas if cfg_ia else 3,
                timeout_s=int(cfg_ia.timeout_s) + 60 if cfg_ia else 300,
            )
            return
        nova, _ = avaliacao.montar(
            e,
            base,
            cfg,
            hoje,
            p["gatilho"],
            perfil_versao=perfil.versao,
            confirmadas=avaliacao.datas_confirmadas(con, e.item_id),
        )
        persistencia.gravar(con, nova)

    return gravar


# ---- tarefa relevancia.camada2 (ia) ------------------------------------------------------------


@fila.tarefa("relevancia.camada2", "ia")
def tarefa_camada2(ctx: fila.ContextoTrabalho, t: fila.Trabalho):
    servico = ctx.servicos.get("ia")
    if servico is None:
        raise fila.FalhaDefinitiva("erro_interno", "serviço de IA não configurado no trabalhador")
    p = t.payload
    cfg = _cfg(ctx)
    with ctx.conectar() as con:
        perfil = _perfil(ctx, con)
        resumo = _resumo_referencia(ctx, con)
        e = avaliacao.carregar_entrada(
            con,
            ctx.servicos["armazenamento"],
            p["item_id"],
            diff_nt_id=p.get("diff_nt_id"),
            diff_tabela_id=p.get("diff_tabela_id"),
        )
    if e is None or e.classificacao_id != p["classificacao_id"]:
        return None
    r1 = camada1.avaliar(e.para_camada1(), perfil, cfg)  # reforços recalculados (mesma regra, mesmo texto)
    r2 = camada2.executar(servico, e.para_camada2(r1.reforcos), perfil, cfg, resumo_referencia=resumo,
                          tentativa=t.tentativas)  # fmt: skip
    base = avaliacao.base_camada2(e, r2, r1.reforcos, cfg)
    hoje = tempo.hoje_local(ctx.relogio)

    def gravar(con: psycopg.Connection) -> None:
        nova, _ = avaliacao.montar(
            e,
            base,
            cfg,
            hoje,
            p["gatilho"],
            perfil_versao=perfil.versao,
            confirmadas=avaliacao.datas_confirmadas(con, e.item_id),
        )
        persistencia.gravar(con, nova)

    return gravar


@fila.ao_falhar("relevancia.camada2")
def camada2_falhou(con, ctx, t: fila.Trabalho, causa: str) -> None:
    item = con.execute("SELECT titulo FROM coleta.item WHERE id = %s", (t.payload["item_id"],)).fetchone()
    desde = con.execute("SELECT criado_em FROM nucleo.trabalho WHERE id = %s", (t.id,)).fetchone()
    eventos.publicar(
        con,
        esquemas.RelevanciaPendente(
            item_id=t.payload["item_id"],
            motivo=causa,
            tentativas=t.tentativas,
            titulo=item["titulo"] if item else "",
            desde=desde["criado_em"] if desde else ctx.relogio.agora(),
        ),
        origem=persistencia.ORIGEM_EVENTO,
        chave_agrupamento=f"relevancia:{t.payload['item_id']}",
    )
