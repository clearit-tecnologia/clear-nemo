"""Etapa 009 da semente da demo: alertas com dados fictícios, sem Teams e sem e-mail reais.

1. Destinatários fictícios (`@demo.invalid`): lista `fiscal` ligada aos logins de teste (`teste:admin.demo`,
   `teste:leitura.demo`) e um endereço da `equipe_clearai`.
2. Publica (uma vez) um `coleta.sem_sucesso_24h` e um `seguranca.acesso_bloqueado` de uma fonte do catálogo, com
   origem `semente-demo-009` (não grava captura nem suspensão: a saúde real das fontes não muda).
3. Roda o motor sobre os eventos pendentes (relevância e diagnósticos das etapas 004/005 incluídos), os lembretes
   e os escalonamentos da 006 e as prévias dos resumos diário e semanal; entrega pelo canal `arquivo` (.eml) e,
   para o escalonamento, pela caixa de entrada.
4. Confere as contagens; divergência desfaz a semente inteira. Idempotente: rodar de novo não duplica nada
   (destinatário por (lista, endereço), evento pela origem, alerta pela `chave_dedup`).
Os .eml gravados ficam no disco mesmo se a transação da semente for desfeita (como os arquivos da 005).
"""

from __future__ import annotations

import logging
import os
from datetime import timedelta
from pathlib import Path
from typing import Any

import psycopg

from painel.alertas import entrega, escalonamento, lembretes, motor, resumos
from painel.alertas.canais.arquivo import CanalArquivo
from painel.alertas.canais.caixa_entrada import CanalCaixaEntrada
from painel.demo import ContextoSemente, SementeDemoRecusada, etapa
from painel.nucleo import eventos
from painel.nucleo.eventos import esquemas

log = logging.getLogger(__name__)

ORIGEM = "semente-demo-009"
FONTE = "cgibs-resolucoes"
DESTINATARIOS = (  # fictícios; nunca e-mail de pessoa real
    ("fiscal", "admin.demo@demo.invalid", "Administradora da demonstração", "teste:admin.demo"),
    ("fiscal", "leitura.demo@demo.invalid", "Leitura da demonstração", "teste:leitura.demo"),
    ("equipe_clearai", "equipe-clearai@demo.invalid", "Equipe ClearAI (demonstração)", None),
)


def _destinatarios(con: psycopg.Connection, ator: str) -> int:
    novos = 0
    for lista, endereco, nome, ator_id in DESTINATARIOS:
        novos += con.execute(
            """INSERT INTO alertas.destinatario (lista, endereco, nome, ator_id, criado_por)
               VALUES (%s, %s, %s, %s, %s) ON CONFLICT (lista, endereco) DO NOTHING""",
            (lista, endereco, nome, ator_id, ator),
        ).rowcount
    return novos


def _publicar(con: psycopg.Connection, agora) -> int:
    fonte = con.execute(
        "SELECT fonte_codigo, nome, url FROM coleta.fonte_vigente WHERE fonte_codigo = %s", (FONTE,)
    ).fetchone()
    if fonte is None:
        raise SementeDemoRecusada(f"fonte {FONTE} ausente no banco. Rode `painel fontes sincronizar` antes da semente.")
    ja = {
        r["tipo"]
        for r in con.execute("SELECT DISTINCT tipo FROM nucleo.evento WHERE origem = %s", (ORIGEM,)).fetchall()
    }
    novos = 0
    if "coleta.sem_sucesso_24h" not in ja:
        evento = esquemas.SemSucesso24h(
            fonte_codigo=FONTE,
            fonte_nome=fonte["nome"],
            ultimo_sucesso_em=agora - timedelta(hours=30),
            limiar_horas=24.0,
        )
        eventos.publicar(con, evento, origem=ORIGEM, chave_agrupamento=f"falha:{FONTE}")
        novos += 1
    if "seguranca.acesso_bloqueado" not in ja:
        evento = esquemas.AcessoBloqueado(
            fonte_codigo=FONTE,
            dominio="demo.invalid",
            ocorrido_em=agora,
            motivo="Página de bloqueio do site (demonstração, dado fictício)",
            url="https://demo.invalid/009/bloqueio",
            status=403,
            tipo_falha="bloqueio_site",
            fonte_suspensa=False,
        )
        eventos.publicar(con, evento, origem=ORIGEM, chave_agrupamento=f"seguranca.acesso_bloqueado:{FONTE}")
        novos += 1
    return novos


def _canal(ctx: ContextoSemente) -> CanalArquivo:
    saida = os.environ.get("PAINEL_ALERTAS_SAIDA_DIR", "").strip()
    if saida:
        return CanalArquivo(Path(saida))
    if ctx.armazenamento is None or not hasattr(ctx.armazenamento, "raiz"):
        raise SementeDemoRecusada("defina PAINEL_ALERTAS_SAIDA_DIR ou PAINEL_ARQUIVOS_DIR para o canal arquivo")
    return CanalArquivo(Path(ctx.armazenamento.raiz) / "alertas")


def conferir(con: psycopg.Connection) -> list[str]:
    erros = []
    n = {
        r["chave"]: r["n"]
        for r in con.execute(
            """SELECT lista || ':' || tipo_alerta AS chave, count(*) AS n FROM alertas.alerta GROUP BY 1"""
        ).fetchall()
    }
    if n.get("fiscal:relevancia_alta", 0) < 1:
        erros.append("nenhum alerta de relevância alta na lista fiscal")
    for lista in ("fiscal", "equipe_clearai"):
        if n.get(f"{lista}:falha_coleta", 0) < 1:
            erros.append(f"falha de coleta sem alerta para a lista {lista}")
    if n.get("equipe_clearai:seguranca", 0) < 1:
        erros.append("acesso bloqueado sem alerta de segurança para a equipe ClearAI")
    if n.get("fiscal:seguranca", 0) or any(
        k.startswith("equipe_clearai:")
        and k.split(":")[1] in ("relevancia_alta", "continuacao_diagnostico", "falha_processamento", "resumo_diario")
        for k in n
    ):
        erros.append("trava de destino violada")
    if n.get("fiscal:resumo_semanal", 0) < 1:
        erros.append("prévia do resumo semanal ausente")
    pendentes = [e for e in eventos.pendentes(con, motor.CONSUMIDOR, None, 1)]
    if pendentes:
        erros.append(f"evento ainda pendente para os alertas: {pendentes[0]['tipo']}")
    entregues = con.execute(
        """SELECT count(*) AS n FROM alertas.situacao_entrega s JOIN alertas.alerta a ON a.id = s.alerta_id
            WHERE a.lista = 'fiscal' AND s.canal = 'arquivo' AND s.resultado = 'sucesso'"""
    ).fetchone()["n"]
    if entregues < 1:
        erros.append("nenhum .eml gerado para a lista fiscal")
    return erros


@etapa("009", depende=("004", "005", "006"))
def semear_009(ctx: ContextoSemente) -> dict[str, Any]:
    con = ctx.con
    agora = con.execute("SELECT now() AS agora").fetchone()["agora"]
    destinatarios = _destinatarios(con, ctx.ator)
    publicados = _publicar(con, agora)
    resultados: dict[str, int] = {}
    while True:
        r = motor.processar(con, agora, fechar_janelas=True)
        if r.falhas:
            raise SementeDemoRecusada(f"motor de alertas falhou em {r.falhas} evento(s): {r.falhas_ids[:5]}")
        for k, v in r.resultados.items():
            resultados[k] = resultados.get(k, 0) + v
        if r.eventos == 0:
            break
    lembretes_novos = lembretes.gerar(con, ctx.hoje, agora)
    escalonamentos_novos = escalonamento.gerar(con, ctx.hoje, agora)  # vazio enquanto a função da 006 não existir
    diario = resumos.gerar_previa_diaria(con, ctx.hoje, agora)
    semanal = resumos.gerar_previa_semanal(con, ctx.hoje, agora)
    entregas = entrega.entregar(con, agora, _canal(ctx))
    entregas.update(entrega.entregar(con, agora, CanalCaixaEntrada()))
    erros = conferir(con)
    if erros:
        raise SementeDemoRecusada("semente da 009 diverge do esperado; nada foi gravado:\n- " + "\n- ".join(erros))
    return {
        "destinatarios_novos": destinatarios,
        "eventos_publicados": publicados,
        "consumo": resultados,
        "lembretes_novos": lembretes_novos,
        "escalonamentos_novos": escalonamentos_novos,
        "previa_diaria": diario is not None,
        "previa_semanal": semanal is not None,
        "entregas": dict(entregas),
    }
