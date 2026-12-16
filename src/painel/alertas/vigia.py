"""Extensão da 009 para o vigia. Funciona mesmo com os três laços do despachante parados."""

import logging
import os
import threading
from datetime import timedelta

from painel.alertas import corpo, entrega, motor
from painel.alertas.canais.arquivo import CanalArquivo
from painel.coleta import vigia, vigilancia
from painel.nucleo import batimento, eventos
from painel.nucleo.banco import conectar
from painel.nucleo.eventos import esquemas

LACOS = ("motor", "agenda", "entregador")
log = logging.getLogger(__name__)


def ultimo_despachante(con):
    marcas = [batimento.ultimo(con, f"despachante:{laco}") for laco in LACOS]
    return min(marcas) if all(marcas) else None


def _ultimo(con, tipos, campo, nome):
    return con.execute(
        """SELECT tipo,ocorrido_em,payload FROM nucleo.evento
        WHERE tipo=ANY(%s) AND payload->>%s=%s ORDER BY id DESC LIMIT 1""",
        (tipos, campo, nome),
    ).fetchone()


def verificar(con, agora, canal):
    con.execute("SELECT pg_advisory_xact_lock(727009,7)")
    for fila in ("ia", "geral"):
        ev = _ultimo(con, ["fila.atrasada", "fila.normalizada"], "fila", fila)
        if not ev or ev["tipo"] != "fila.atrasada":
            continue
        r = con.execute(
            """SELECT min(criado_em) AS inicio,count(*) AS n FROM nucleo.trabalho
           WHERE fila=%s AND estado IN ('pendente','em_execucao') AND NOT linha_de_base""",
            (fila,),
        ).fetchone()
        if not r["inicio"] or agora - r["inicio"] <= timedelta(minutes=vigia.LIMIAR_FILA_MIN):
            eventos.publicar(
                con,
                esquemas.FilaNormalizada(
                    fila=fila, pendentes=r["n"], atrasada_desde=ev["ocorrido_em"], voltou_em=agora
                ),
                origem="vigia",
            )
    for nome in ("coletor", "vigia", *vigia.PROCESSOS_TRABALHADOR, "despachante"):
        ev = _ultimo(con, ["coleta.processo_parado", "coleta.processo_retomado"], "processo", nome)
        parado = ev and ev["tipo"] == "coleta.processo_parado"
        ultimo = ultimo_despachante(con) if nome == "despachante" else batimento.ultimo(con, nome)
        if ultimo and agora - ultimo <= vigilancia.LIMITE_BATIMENTO:
            if parado:
                eventos.publicar(
                    con,
                    esquemas.ProcessoRetomado(processo=nome, parado_desde=ev["ocorrido_em"], voltou_em=agora),
                    origem="vigia",
                )
        elif nome == "despachante" and not parado:
            evento = esquemas.ProcessoParado(processo=nome, ultimo_batimento_em=ultimo)
            eid = eventos.publicar(con, evento, origem="vigia")
            titulo = "Despachante de alertas parado"
            aid, _ = motor.gravar(
                con,
                motor.NovoAlerta(
                    "despachante_parado",
                    "operacional",
                    "equipe_clearai",
                    f"despachante_parado:{ultimo.isoformat() if ultimo else 'ausente'}",
                    titulo,
                    corpo.renderizar(corpo.Dados(titulo)),
                    prioridade="urgente",
                ),
                agora,
                evento_ids=[eid],
                canais=(canal.nome,),
            )
            entrega.entregar(con, agora, canal, alerta_id=aid)


def executar_laco(url, relogio, parar=None):
    parar = parar or threading.Event()
    while not parar.is_set():
        try:
            vigia.passada(url, relogio)
        except Exception:
            log.exception("Falha na passagem do vigia")
        if os.getenv("PAINEL_ALERTAS_ATIVO", "false").lower() == "true":
            try:
                with conectar(url) as con:
                    verificar(con, relogio.agora(), CanalArquivo())
            except Exception:
                log.exception("Falha na verificação de alertas do vigia")
        parar.wait(vigia.LACO_S)
