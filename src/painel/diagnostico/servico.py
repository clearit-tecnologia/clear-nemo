"""Serviço do diagnóstico: tarefa `diagnostico.gerar` (fila `ia`), falha definitiva e execução síncrona
(plano 005 §4 e §7.3; CA005-01, 04, 05, 06, 12, 18, 19; D005-14).

`gerar(ctx, pedido_id, tentativa)` é a mesma função para a fila e para a semente da demo:
1. monta a entrada por código (`entrada.montar`);
2. chama o `ServicoIA` (schema `diagnostico` v1 especializado com os itens citáveis e o Mapa);
3. valida (P2). Saída descartada: grava `diagnostico.descarte` numa transação própria (sobrevive ao rollback do
   trabalho, como a `ia_chamada`) e levanta `FalhaTemporaria("saida_invalida", "descartado:<motivo>")`, que
   conta como tentativa;
4. aplica as regras por código (`registro.montar`) e devolve `gravar(con)`, que grava a versão 1, fundamentos,
   divergências, sugestões de benefício e o evento `diagnostico.gerado` na transação que conclui o trabalho.

Esgotadas as tentativas, `ao_falhar` publica `diagnostico.falhou` (categoria `conteudo`, só para o fiscal).
"""

from __future__ import annotations

import logging
import time
from pathlib import Path

import psycopg

from painel.diagnostico import configuracao, entrada, persistencia, registro, validacao
from painel.diagnostico.configuracao import ConfigDiagnostico
from painel.diagnostico.ia_modelos import SaidaDiagnostico
from painel.nucleo import fila, tempo

log = logging.getLogger(__name__)

TIPO_TRABALHO = "diagnostico.gerar"
CAUSAS = ("saida_invalida", "timeout", "indisponivel", "erro_interno")
MOTIVOS_REJEICAO = ("saida_invalida", "a_avaliar_sem_pendencia", "pendencia_sem_a_avaliar")


def _config(ctx: fila.ContextoTrabalho) -> ConfigDiagnostico:
    if "config_diagnostico" not in ctx.servicos:
        ctx.servicos["config_diagnostico"] = configuracao.carregar(Path("config/diagnostico.yaml"))
    return ctx.servicos["config_diagnostico"]


def prioridade_fila(relevancia: str, dias_ate_referencia: int | None) -> int:
    """`alta` 10 + subfaixa, `media` 20 + subfaixa; subfaixa 0 (≤ 30 dias), 1 (≤ 90), 2 (≤ 365), 3 (sem data)."""
    base = 10 if relevancia == "alta" else 20
    if dias_ate_referencia is None:
        return base + 3
    return base + (
        0 if dias_ate_referencia <= 30 else 1 if dias_ate_referencia <= 90 else 2 if dias_ate_referencia <= 365 else 3
    )


def _especializar(e: entrada.Entrada):
    def aplicar(schema: dict) -> dict:
        defs = schema["$defs"]
        defs["FundamentoIA"]["properties"]["item_id"] = {"enum": sorted(e.citaveis)}
        if e.mapa_codigos:
            defs["BeneficioAfetadoIA"]["properties"]["beneficio_id"] = {"enum": sorted(e.mapa_codigos)}
        else:
            schema["properties"]["beneficios_afetados"]["maxItems"] = 0
        if e.campos_diff:  # campos do briefing vêm do diff, por código (CA005-09)
            defs["BriefingIA"]["properties"]["campos_afetados"]["maxItems"] = 0
        return schema

    return aplicar


def gerar(ctx: fila.ContextoTrabalho, pedido_id: str, tentativa: int) -> fila.Gravar | None:
    from painel.referencia.perfil import PerfilAusente

    servico = ctx.servicos.get("ia")
    if servico is None:
        raise fila.FalhaDefinitiva("erro_interno", "serviço de IA não configurado no trabalhador")
    cfg = _config(ctx)
    cfg_ia = servico.tarefas.tarefa("diagnostico")
    with ctx.conectar() as con:
        try:
            e = entrada.montar(
                con,
                pedido_id=pedido_id,
                armazenamento=ctx.servicos["armazenamento"],
                guarda=servico.guarda,
                cfg=cfg,
                max_caracteres=cfg_ia.max_tokens_entrada * 2,  # cerca de metade da entrada para o texto (§7.1)
                leitor_perfil=ctx.servicos.get("leitor_perfil"),
                resumo=ctx.servicos.get("resumo_referencia"),
            )
        except PerfilAusente as erro:
            log.error("Perfil Fiscal não carregado; diagnóstico adiado", extra={"pedido": pedido_id})
            raise fila.Adiar("perfil_ausente", str(erro), segundos=3600) from None
        except entrada.EntradaIndisponivel as erro:
            raise fila.FalhaDefinitiva("erro_interno", str(erro)) from None
    if e.pedido["diagnostico_id"] is not None:
        log.info("pedido já atendido; nada a fazer", extra={"pedido": pedido_id})
        return None

    texto_norma, contexto = e.variaveis()
    t0 = time.monotonic()
    saida = servico.executar(
        "diagnostico",
        texto_norma=texto_norma,
        contexto=contexto,
        Modelo=SaidaDiagnostico,
        especializar=_especializar(e),
        tentativa=tentativa,
    )
    resultado = validacao.validar(saida.dados, e.citaveis, beneficios_validos=e.mapa_codigos)
    agora = ctx.relogio.agora()
    if not resultado.valida:
        with ctx.conectar() as con, con.transaction():
            persistencia.registrar_descartes(
                con,
                pedido_id=pedido_id,
                ia_chamada_id=saida.ia_chamada_id,
                tentativa=tentativa,
                descartes=resultado.descartes,
                agora=agora,
            )
        log.warning(
            "saída do diagnóstico descartada",
            extra={
                "pedido": pedido_id,
                "motivo": resultado.motivo,
                "tentativa": tentativa,
                "ia_chamada": saida.ia_chamada_id,
            },
        )
        falha = fila.FalhaTemporaria("saida_invalida", f"descartado:{resultado.motivo}")
        falha.ia_chamada_id = saida.ia_chamada_id  # type: ignore[attr-defined]
        raise falha

    reg = registro.montar(
        resultado,
        registro.ContextoRegras(
            tipo_item=e.tipo_item,
            titulo=e.titulo,
            nt_numero=e.nt_numero,
            nt_versao=e.nt_versao,
            datas=e.datas,
            hoje=tempo.hoje_local(ctx.relogio),
            campos_diff=e.campos_diff,
        ),
        cfg,
    )
    duracao = int((time.monotonic() - t0) * 1000)
    parciais = [d for d in resultado.descartes if d.escopo != "saida"]

    def gravar(con: psycopg.Connection) -> None:
        persistencia.registrar_descartes(
            con,
            pedido_id=pedido_id,
            ia_chamada_id=saida.ia_chamada_id,
            tentativa=tentativa,
            descartes=parciais,
            agora=agora,
        )
        diag_id, versao_id = persistencia.gravar_versao_ia(
            con,
            persistencia.NovaVersaoIA(
                pedido_id=pedido_id,
                item_id=e.item_id,
                registro=reg,
                fundamentos=resultado.fundamentos,
                prompt_versao=saida.prompt_versao,
                schema_versao=saida.schema_versao,
                modelo=saida.modelo,
                adaptador=saida.adaptador,
                ia_chamada_id=saida.ia_chamada_id,
                perfil_versao=e.perfil_versao,
                mapa_versao=e.mapa_versao,
                regras_versao=cfg.regras_versao,
                duracao_ms=duracao,
                tentativas=tentativa,
                agora=agora,
            ),
        )
        persistencia.publicar_gerado(con, pedido=e.pedido, diagnostico_id=diag_id, versao_id=versao_id, registro=reg)
        log.info(
            "diagnóstico gerado",
            extra={"pedido": pedido_id, "diagnostico": diag_id, "nivel": reg.colunas["nivel"], "tentativa": tentativa},
        )

    return gravar


@fila.tarefa(TIPO_TRABALHO, "ia")
def tarefa_gerar(ctx: fila.ContextoTrabalho, t: fila.Trabalho):
    return gerar(ctx, t.payload["pedido_id"], t.tentativas)


def motivo_falha(con: psycopg.Connection, pedido_id: str, causa: str, tentativa: int) -> str:
    """Motivo do `diagnostico.falhou`: o descarte da última tentativa, quando houver, senão a causa da fila."""
    if causa == "saida_invalida":
        d = con.execute(
            """SELECT motivo FROM diagnostico.descarte WHERE pedido_id = %s AND escopo = 'saida' AND tentativa = %s
               ORDER BY id DESC LIMIT 1""",
            (pedido_id, tentativa),
        ).fetchone()
        if d is not None and d["motivo"] not in MOTIVOS_REJEICAO:
            return f"descartado:{d['motivo']}"
        return "saida_invalida"
    return causa if causa in CAUSAS else "erro_interno"


@fila.ao_falhar(TIPO_TRABALHO)
def gerar_falhou(con: psycopg.Connection, ctx: fila.ContextoTrabalho, t: fila.Trabalho, causa: str) -> None:
    pedido = persistencia.carregar_pedido(con, t.payload["pedido_id"])
    if pedido is None:
        log.error("diagnóstico falhou para pedido inexistente", extra={"trabalho": t.id})
        return
    motivo = motivo_falha(con, str(pedido["id"]), causa, t.tentativas)
    persistencia.publicar_falhou(con, pedido=pedido, motivo=motivo, tentativas=t.tentativas)
    log.error("diagnóstico falhou de vez", extra={"pedido": str(pedido["id"]), "motivo": motivo})


def executar_ate_concluir(
    ctx: fila.ContextoTrabalho, con: psycopg.Connection, pedido_id: str, *, max_tentativas: int
) -> tuple[bool, int]:
    """Execução síncrona (semente da demo e testes): até `max_tentativas` chamadas de `gerar`, gravando em `con`.

    Devolve (gerado, tentativas). Sem sucesso, publica `diagnostico.falhou` como o `ao_falhar` da fila.
    `Adiar` e `FalhaDefinitiva` sobem para quem chamou (falhar alto). Isso inclui o gateway ocupado (HTTP 429 ou teto
    `PAINEL_LLM_SIMULTANEAS`, que o `ServicoIA` transforma em `Adiar`): aqui não há fila para reagendar, então a
    semente/teste aborta em vez de esperar; rode de novo quando o gateway liberar.
    """
    causa = "erro_interno"
    for tentativa in range(1, max_tentativas + 1):
        try:
            gravar = gerar(ctx, pedido_id, tentativa)
        except fila.Adiar:
            raise
        except fila.FalhaDefinitiva:
            raise
        except fila.FalhaTemporaria as f:
            causa = f.causa
            log.warning(
                "tentativa de diagnóstico falhou", extra={"pedido": pedido_id, "causa": f.causa, "tentativa": tentativa}
            )
            continue
        if gravar is not None:
            with con.transaction():
                gravar(con)
        return True, tentativa
    pedido = persistencia.carregar_pedido(con, pedido_id)
    assert pedido is not None
    with con.transaction():
        motivo = motivo_falha(con, pedido_id, causa, max_tentativas)
        persistencia.publicar_falhou(con, pedido=pedido, motivo=motivo, tentativas=max_tentativas)
    return False, max_tentativas
