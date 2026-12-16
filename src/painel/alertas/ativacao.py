"""Ativação transacional sem despachar eventos históricos."""

from datetime import timedelta

from painel.alertas import corpo, motor
from painel.coleta import vigia, vigilancia
from painel.nucleo.config import ConfiguracaoInvalida


def _abertos(con, agora):
    # A IA não tem tabela de estado: vale o último evento do adaptador.
    for ev in con.execute("""SELECT DISTINCT ON (payload->>'adaptador') * FROM nucleo.evento
             WHERE tipo IN ('ia.indisponivel','ia.normalizada')
             ORDER BY payload->>'adaptador',ocorrido_em DESC,id DESC""").fetchall():
        if ev["tipo"] == "ia.indisponivel":
            yield (
                "ia:" + ev["payload"]["adaptador"],
                ev["tipo"],
                "IA indisponível: " + ev["payload"]["adaptador"],
                ev["id"],
            )
    for r in con.execute(
        """SELECT codigo,nome FROM coleta.saude_em(%s)
                WHERE ativa AND limiar_estourado""",
        (agora,),
    ).fetchall():
        yield "falha:" + r["codigo"], "coleta.sem_sucesso_24h", "Falha de coleta: " + r["nome"], None
    for ev in con.execute(
        """SELECT DISTINCT ON (s.codigo) e.* FROM coleta.saude_em(%s) s
            JOIN nucleo.evento e ON e.payload->>'fonte_codigo'=s.codigo
            WHERE s.ativa AND s.suspensa_desde IS NULL AND e.tipo='coleta.fonte_em_silencio'
              AND (s.ultimo_item_novo_em IS NULL
                  OR s.ultimo_item_novo_em<=(e.payload->>'ultimo_item_novo_em')::timestamptz)
              AND NOT EXISTS (SELECT 1 FROM nucleo.evento n WHERE n.tipo='coleta.item_criado'
                AND n.payload->>'fonte_codigo'=s.codigo AND (n.ocorrido_em,n.id)>(e.ocorrido_em,e.id))
            ORDER BY s.codigo,e.id DESC""",
        (agora,),
    ).fetchall():
        info = motor._episodio(con, ev)
        yield info.chave, ev["tipo"], info.titulo, ev["id"]
    for r in con.execute(
        """SELECT DISTINCT fila FROM nucleo.trabalho WHERE estado IN ('pendente','em_execucao')
            AND NOT linha_de_base AND fila IN ('ia','geral') AND criado_em<%s""",
        (agora - timedelta(minutes=vigia.LIMIAR_FILA_MIN),),
    ).fetchall():
        yield "fila:" + r["fila"], "fila.atrasada", "Fila atrasada: " + r["fila"], None
    for r in con.execute(
        """SELECT processo FROM nucleo.batimento WHERE ultimo_em<%s AND processo=ANY(%s)""",
        (agora - vigilancia.LIMITE_BATIMENTO, ["coletor", "vigia", *vigia.PROCESSOS_TRABALHADOR]),
    ).fetchall():
        yield "processo:" + r["processo"], "coleta.processo_parado", "Processo parado: " + r["processo"], None


def ativar(con, agora, ator, justificativa):
    if not ator.strip() or not justificativa.strip():
        raise ConfiguracaoInvalida("Informe ator e justificativa da ativação.")
    with con.transaction():
        con.execute("SELECT pg_advisory_xact_lock(727009,10)")
        if con.execute("SELECT 1 FROM alertas.ativacao").fetchone():
            raise ConfiguracaoInvalida("Alertas já ativados.")
        ignorados = con.execute("""INSERT INTO nucleo.evento_consumo(consumidor,evento_id,resultado)
             SELECT 'alertas',id,'ignorado_ativacao' FROM nucleo.evento ON CONFLICT DO NOTHING""").rowcount
        total = 0
        for chave, tipo, texto, eid in _abertos(con, agora):
            if con.execute("SELECT 1 FROM alertas.episodio_aberto WHERE chave=%s", (chave,)).fetchone():
                continue
            ep = con.execute(
                """INSERT INTO alertas.episodio(chave,tipo_abertura,evento_abertura_id,aberto_em)
                VALUES (%s,%s,%s,%s) RETURNING id""",
                (chave, tipo, eid, agora),
            ).fetchone()["id"]
            titulo = "Situação na ativação — " + texto
            motor.gravar(
                con,
                motor.NovoAlerta(
                    "situacao_ativacao",
                    "operacional",
                    "fiscal",
                    f"ep:{ep}:abertura:fiscal",
                    titulo,
                    corpo.renderizar(corpo.Dados(titulo)),
                    chave_agrupamento=chave,
                ),
                agora,
                evento_ids=[eid] if eid else [],
                canais=(),
            )
            total += 1
        con.execute(
            """INSERT INTO alertas.ativacao(ativado_em,eventos_ignorados,episodios_abertos,ator,justificativa)
                VALUES (%s,%s,%s,%s,%s)""",
            (agora, ignorados, total, ator, justificativa),
        )
        return ignorados, total
