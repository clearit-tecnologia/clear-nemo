"""Vigia: regra das 24 h por fonte e batimento do `coletor`, em processo separado (ADR-04, RNF02).

Independente dos coletores: só lê o banco e publica eventos (não importa `painel.coleta.coletores`),
para detectar também o agendador parado. Limite por fonte = max(24 h, frequência) + 1 h (suposição
D001-16, em `coleta.limiar_vigilancia`). Um evento por episódio (fonte + último sucesso).
"""

from __future__ import annotations

import json
import logging
import threading
from datetime import datetime, timedelta
from datetime import time as dt_time

import psycopg

from painel.coleta import vigilancia
from painel.nucleo import batimento, eventos
from painel.nucleo.banco import conectar
from painel.nucleo.eventos import esquemas
from painel.nucleo.tempo import Relogio

log = logging.getLogger(__name__)
LACO_S = 300
LIMIAR_FILA_MIN = 45  # preserva o SLA de 1 h dos diagnósticos (005)
PROCESSOS_TRABALHADOR = ("trabalhador:consumidor", "trabalhador:geral", "trabalhador:ia")


def verificar_filas(con: psycopg.Connection, agora: datetime, limiar_min: float = LIMIAR_FILA_MIN) -> list[str]:
    """`fila.atrasada` uma vez por episódio (episódio = trabalho pendente mais antigo). Linha de base não conta."""
    publicadas = []
    for r in con.execute(
        """SELECT fila, count(*) AS pendentes, min(criado_em) AS mais_antigo,
                  (array_agg(id ORDER BY criado_em, id))[1] AS id_mais_antigo
           FROM nucleo.trabalho WHERE estado IN ('pendente', 'em_execucao') AND NOT linha_de_base
           GROUP BY fila"""
    ).fetchall():
        idade = (agora - r["mais_antigo"]).total_seconds() / 60
        if idade <= limiar_min:
            continue
        ja = con.execute(
            """SELECT 1 FROM nucleo.evento WHERE tipo = 'fila.atrasada' AND payload->>'fila' = %s
                 AND (payload->>'trabalho_mais_antigo_id')::bigint = %s LIMIT 1""",
            (r["fila"], r["id_mais_antigo"]),
        ).fetchone()
        if ja:
            continue
        eventos.publicar(
            con,
            esquemas.FilaAtrasada(
                fila=r["fila"],
                pendentes=r["pendentes"],
                idade_mais_antigo_min=round(idade, 1),
                limiar_min=limiar_min,
                trabalho_mais_antigo_id=r["id_mais_antigo"],
            ),
            origem="vigia",
            chave_agrupamento=f"fila:{r['fila']}",
        )
        log.error("fila atrasada", extra={"fila": r["fila"], "idade_min": round(idade, 1)})
        publicadas.append(r["fila"])
    return publicadas


TOLERANCIA_SILENCIO = 1.25  # D001-16: esperada + 25%
SILENCIO_MINIMO = timedelta(hours=1)


def verificar_silencio(con: psycopg.Connection, agora: datetime) -> list[str]:
    """Silêncio da fonte (D001-16): tempo desde o último item novo além de `publicacao_esperada` × 1,25.
    Um evento por episódio (fonte + último item novo). Fonte suspensa ou com silêncio suspenso não conta."""
    from painel.coleta.parametros import ParametrosComuns, duracao
    from painel.nucleo import calendario, tempo

    publicadas = []
    for s in con.execute(
        """SELECT s.*, f.parametros, f.tipo_coletor AS tipo,
                  (SELECT max(e.criado_em) FROM coleta.inlabs_edicao e JOIN coleta.captura c ON c.id = e.captura_id
                    WHERE c.fonte_codigo = s.codigo AND e.origem = 'coleta') AS ultima_edicao_em,
                  (SELECT max(r.criada_em) FROM coleta.retomada r JOIN coleta.suspensao x ON x.id = r.suspensao_id
                    WHERE x.fonte_codigo = s.codigo) AS retomada_em
           FROM coleta.saude_em(%s) s
           JOIN coleta.fonte_vigente f ON f.fonte_codigo = s.codigo
           WHERE s.ativa AND s.suspensa_desde IS NULL
             AND f.parametros->>'publicacao_esperada' IS NOT NULL""",
        (agora,),
    ).fetchall():
        p = ParametrosComuns.model_validate(
            {k: v for k, v in s["parametros"].items() if k in ParametrosComuns.model_fields}
        )
        if p.silencio_suspenso_ate is not None and tempo.hoje_local_de(agora) <= p.silencio_suspenso_ate:
            continue
        # DOU: o que importa é a edição sair, não haver matéria que passe no filtro (revisão de 25/11)
        ultimo = s["ultima_edicao_em"] if s["tipo"] == "inlabs" else s["ultimo_item_novo_em"]
        marcos = [ultimo or s["ativada_em"], s["retomada_em"]]
        if p.silencio_suspenso_ate is not None:  # a contagem recomeça no fim da suspensão manual
            marcos.append(tempo.local_para_utc(p.silencio_suspenso_ate + timedelta(days=1), dt_time(0)))
        marcos = [m for m in marcos if m is not None]
        if not marcos:
            continue
        base = max(marcos)
        limite = max(duracao(p.publicacao_esperada) * TOLERANCIA_SILENCIO, SILENCIO_MINIMO)
        decorrido = calendario.tempo_util(base, agora, set(p.feriados)) if p.dias_uteis else agora - base
        if decorrido <= limite:
            continue
        evento = esquemas.FonteEmSilencio(
            fonte_codigo=s["codigo"],
            fonte_nome=s["nome"],
            ultimo_item_novo_em=base,
            publicacao_esperada=p.publicacao_esperada,
            limite_horas=round(limite.total_seconds() / 3600, 1),
            decorrido_horas=round(decorrido.total_seconds() / 3600, 1),
            dias_uteis=p.dias_uteis,
        )
        marca = json.dumps(evento.model_dump(mode="json")["ultimo_item_novo_em"])
        if con.execute(
            """SELECT 1 FROM nucleo.evento WHERE tipo = 'coleta.fonte_em_silencio' AND payload->>'fonte_codigo' = %s
                 AND payload->'ultimo_item_novo_em' = %s::jsonb LIMIT 1""",
            (s["codigo"], marca),
        ).fetchone():
            continue
        eventos.publicar(con, evento, origem="vigia", chave_agrupamento=f"silencio:{s['codigo']}")
        log.warning(
            "fonte em silêncio além do esperado", extra={"fonte": s["codigo"], "decorrido_h": evento.decorrido_horas}
        )
        publicadas.append(s["codigo"])
    return publicadas


def verificar_silencio_url(url_banco: str, agora: datetime) -> list[str]:
    with conectar(url_banco) as con, con.transaction():
        return verificar_silencio(con, agora)


def verificar_fontes(con: psycopg.Connection, agora: datetime) -> list[str]:
    publicadas = []
    for s in con.execute("SELECT * FROM coleta.saude_em(%s) WHERE ativa AND limiar_estourado", (agora,)).fetchall():
        evento = esquemas.SemSucesso24h(
            fonte_codigo=s["codigo"],
            fonte_nome=s["nome"],
            ultimo_sucesso_em=s["ultimo_sucesso_em"],
            limiar_horas=s["limiar_vigilancia"].total_seconds() / 3600,
        )
        marca = json.dumps(evento.model_dump(mode="json")["ultimo_sucesso_em"])
        ja = con.execute(
            """SELECT 1 FROM nucleo.evento WHERE tipo = 'coleta.sem_sucesso_24h'
                 AND payload->>'fonte_codigo' = %s AND payload->'ultimo_sucesso_em' = %s::jsonb LIMIT 1""",
            (s["codigo"], marca),
        ).fetchone()
        if ja:
            continue
        eventos.publicar(con, evento, origem="vigia", chave_agrupamento=f"falha:{s['codigo']}")
        log.error(
            "fonte sem coleta bem-sucedida além do limite",
            extra={
                "fonte": s["codigo"],
                "ultimo_sucesso_em": s["ultimo_sucesso_em"],
                "limiar_horas": evento.limiar_horas,
            },
        )
        publicadas.append(s["codigo"])
    return publicadas


def passada(url_banco: str, relogio: Relogio) -> list[str]:
    agora = relogio.agora()
    with conectar(url_banco) as con, con.transaction():
        batimento.registrar(con, "vigia", agora)
        vigilancia.conferir_batimento(con, "coletor", agora, origem="vigia")
        verificar_silencio(con, agora)
        for processo in PROCESSOS_TRABALHADOR:
            vigilancia.conferir_batimento(con, processo, agora, origem="vigia")
        verificar_filas(con, agora)
        return verificar_fontes(con, agora)


def executar_laco(
    url_banco: str, relogio: Relogio, parar: threading.Event | None = None, laco_s: float = LACO_S
) -> None:
    parar = parar or threading.Event()
    log.info("vigia iniciado", extra={"laco_s": laco_s})
    while not parar.is_set():
        try:
            passada(url_banco, relogio)
        except Exception:
            log.exception("passada do vigia falhou")
        parar.wait(laco_s)
