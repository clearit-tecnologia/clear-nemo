"""Consumidor `chatbot` e tarefas de indexação incremental (spec 007 §5.1; CA007-08).

| Evento | Ação |
| --- | --- |
| `classificacao.texto_extraido` de item oficial | `chatbot.indexar_extracao` |
| `classificacao.texto_extraido` de item complementar | nada (`ignorado/complementar`; D007-02, Princípio 1) |
| `revisao.decidida` aprovado ou ajustado | `chatbot.indexar_diagnostico` (versão decidida) |
| `revisao.decidida` descartado | nada (`ignorado`) |

Trabalhos na fila `geral`, prioridade 50, com chave que inclui a versão do fatiador: evento repetido não cria outro
trabalho (`ON CONFLICT DO NOTHING`), e a indexação em si também é idempotente. Falha persistente fica só no log e no
trabalho `falhou` (não há evento próprio: um evento novo sem rota viraria alerta `alertas.sem_rota` na 009).

Embeddings (lote 2): serviço fora do ar ou ocupado → `FalhaTemporaria("indisponivel")` (adiado sem consumir
tentativa); dimensão divergente ou resposta fora do protocolo → falha definitiva com log (tentar de novo não resolve).
`chatbot.vetorizar` (de `painel chatbot revetorizar`) só acrescenta os vetores que faltam na geração atual.
"""

from __future__ import annotations

import logging
from typing import Any

import psycopg

from painel import chatbot, trabalhador
from painel.chatbot import embeddings, indice, privacidade
from painel.nucleo import fila
from painel.referencia.fontes import criar_fonte

log = logging.getLogger(__name__)
CONSUMIDOR = "chatbot"
PRIORIDADE = 50
TIPOS_CONSUMIDOS = ["classificacao.texto_extraido", "revisao.decidida"]


def _cfg(ctx: fila.ContextoTrabalho) -> chatbot.ConfigChatbot:
    if "chatbot_config" not in ctx.servicos:
        ctx.servicos["chatbot_config"] = chatbot.carregar()
    return ctx.servicos["chatbot_config"]


def _embedder(ctx: fila.ContextoTrabalho) -> embeddings.Embedder | None:
    if "chatbot_embedder" not in ctx.servicos:
        ctx.servicos["chatbot_embedder"] = embeddings.carregar(ambiente=_ambiente(ctx))
    return ctx.servicos["chatbot_embedder"]


def _com_embeddings(gravar_):
    """Traduz as falhas do serviço de embeddings para a fila (ver docstring do módulo)."""

    def gravar(con: psycopg.Connection) -> None:
        try:
            gravar_(con)
        except embeddings.EmbeddingIndisponivel as erro:
            raise fila.FalhaTemporaria("indisponivel", str(erro)[:300]) from None
        except embeddings.EmbeddingErro as erro:
            log.error("indexação do chatbot sem vetores: falha definitiva de embeddings",
                      extra={"erro": type(erro).__name__, "detalhe": str(erro)[:300]})  # fmt: skip
            raise fila.FalhaDefinitiva("erro_interno", f"embeddings: {str(erro)[:300]}") from None

    return gravar


@trabalhador.registrar_consumidor(CONSUMIDOR, TIPOS_CONSUMIDOS)
def tratar_evento(con: psycopg.Connection, evento: dict[str, Any], ctx: fila.ContextoTrabalho) -> str:
    p, tipo, eid = evento["payload"], evento["tipo"], evento["id"]
    versao_fatiador = _cfg(ctx).fatiador.versao
    if tipo == "classificacao.texto_extraido":
        if p.get("papel") != "oficial":
            return "ignorado/complementar"
        fila.enfileirar(
            con,
            fila="geral",
            tipo="chatbot.indexar_extracao",
            chave=f"chatbot:ext:{p['extracao_id']}:f{versao_fatiador}",
            payload={"extracao_id": p["extracao_id"], "item_id": p["item_id"]},
            prioridade=PRIORIDADE,
            agora=ctx.relogio.agora(),
            evento_origem_id=eid,
        )
        return "indexar extração"
    if tipo == "revisao.decidida":
        if p.get("decisao") not in ("aprovado", "ajustado"):
            return "ignorado"
        fila.enfileirar(
            con,
            fila="geral",
            tipo="chatbot.indexar_diagnostico",
            chave=f"chatbot:diag:{p['versao_id']}:f{versao_fatiador}",
            payload={"versao_id": p["versao_id"], "diagnostico_id": p["diagnostico_id"], "item_id": p["item_id"]},
            prioridade=PRIORIDADE,
            agora=ctx.relogio.agora(),
            evento_origem_id=eid,
        )
        return "indexar diagnóstico"
    return "ignorado"


@fila.tarefa("chatbot.indexar_extracao", "geral")
def tarefa_indexar_extracao(ctx: fila.ContextoTrabalho, t: fila.Trabalho):
    armazenamento = ctx.servicos.get("armazenamento")
    if armazenamento is None:
        raise fila.FalhaDefinitiva("erro_interno", "armazenamento de arquivos não configurado no trabalhador")
    cfg, embedder = _cfg(ctx), _embedder(ctx)
    extracao_id = int(t.payload["extracao_id"])

    def gravar(con: psycopg.Connection) -> None:
        novos, vetores = indice.indexar_extracao(con, armazenamento, extracao_id, cfg, embedder)
        log.info("extração indexada no chatbot", extra={"extracao_id": extracao_id, "trechos_novos": novos,
                                                         "vetores_novos": vetores})  # fmt: skip

    return _com_embeddings(gravar)


def _ambiente(ctx: fila.ContextoTrabalho) -> str:
    from painel.nucleo import config

    cfg = ctx.servicos.get("config")
    return cfg.ambiente if cfg is not None else config.carregar_ambiente()


@fila.tarefa("chatbot.indexar_diagnostico", "geral")
def tarefa_indexar_diagnostico(ctx: fila.ContextoTrabalho, t: fila.Trabalho):
    cfg, embedder = _cfg(ctx), _embedder(ctx)
    versao_id = str(t.payload["versao_id"])
    ambiente = _ambiente(ctx)

    def gravar(con: psycopg.Connection) -> None:
        # nomes de clientes e fornecedores saem do texto indexado (D007-18); fonte fora → falha temporária (retenta)
        catalogo = privacidade.catalogo(con, criar_fonte(ambiente=ambiente), cfg.privacidade, ambiente=ambiente)
        novos, vetores = indice.indexar_diagnostico(con, versao_id, cfg, embedder, catalogo=catalogo)
        log.info("diagnóstico indexado no chatbot", extra={"versao_id": versao_id, "trechos_novos": novos,
                                                            "vetores_novos": vetores})  # fmt: skip

    return _com_embeddings(gravar)


@fila.tarefa("chatbot.vetorizar", "geral")
def tarefa_vetorizar(ctx: fila.ContextoTrabalho, t: fila.Trabalho):
    """Vetores que faltam na geração atual para uma extração (`ext`) ou versão de diagnóstico (`diag`)."""
    cfg, embedder = _cfg(ctx), _embedder(ctx)
    origem, ref = str(t.payload["origem"]), str(t.payload["id"])
    if origem not in ("ext", "diag"):
        raise fila.FalhaDefinitiva("erro_interno", f"origem de vetorização inválida: {origem!r}")

    def gravar(con: psycopg.Connection) -> None:
        coluna = "extracao_id" if origem == "ext" else "diagnostico_versao_id"
        n = indice.vetorizar(con, cfg, embedder, coluna, int(ref) if origem == "ext" else ref)
        log.info("trechos revetorizados no chatbot", extra={"origem": origem, "vetores_novos": n})

    return _com_embeddings(gravar)


def _falhou(con: psycopg.Connection, ctx: fila.ContextoTrabalho, t: fila.Trabalho, causa: str) -> None:
    log.error("indexação do chatbot falhou", extra={"trabalho_id": t.id, "tipo": t.tipo, "causa": causa})


fila.ao_falhar("chatbot.indexar_extracao")(_falhou)
fila.ao_falhar("chatbot.indexar_diagnostico")(_falhou)
fila.ao_falhar("chatbot.vetorizar")(_falhou)
