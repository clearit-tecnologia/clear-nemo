"""Agenda em São Paulo. A chave por período impede novo envio no mesmo dia ou semana."""

import logging
from datetime import time, timedelta

from painel.alertas import corpo, escalonamento, lembretes, motor, resumos
from painel.nucleo import calendario, tempo

log = logging.getLogger(__name__)

ESPERA_BASE = timedelta(hours=24)  # depois disso o resumo da linha de base sai com o que já foi avaliado


def _bases(con, agora, janela_dias):
    pendentes = con.execute("""SELECT e.id,e.payload,e.ocorrido_em FROM nucleo.evento e
        JOIN nucleo.evento_consumo c ON c.evento_id=e.id AND c.consumidor='alertas'
        WHERE e.tipo='coleta.linha_de_base_concluida' AND c.resultado<>'ignorado_ativacao'
        AND NOT EXISTS (SELECT 1 FROM alertas.alerta a
              WHERE a.chave_dedup='linha_de_base:'||(e.payload->>'fonte_codigo')) ORDER BY e.id""").fetchall()
    for ev in pendentes:
        p = ev["payload"]
        itens = con.execute(
            """SELECT i.id AS item_id,i.titulo,i.publicado_em,v.relevancia_final
            FROM coleta.item i JOIN relevancia.vigente v ON v.item_id=i.id
            WHERE i.captura_id=%s AND i.linha_de_base ORDER BY i.publicado_em DESC,i.id""",
            (p["captura_id"],),
        ).fetchall()
        parcial = len(itens) < p["itens"]
        if parcial and agora - ev["ocorrido_em"] < ESPERA_BASE:
            continue  # a coleta termina antes da classificação e da relevância
        if parcial:
            log.warning(
                "Linha de base com avaliações incompletas; resumo enviado com o que há",
                extra={"fonte": p["fonte_codigo"], "avaliados": len(itens), "itens": p["itens"]},
            )
        altas = tuple(
            resumos._item(i)
            for i in itens
            if i["relevancia_final"] == "alta"
            and i["publicado_em"]
            and agora - timedelta(days=janela_dias) <= i["publicado_em"] <= agora
        )
        titulo = f"Linha de base de {p['fonte_codigo']}"
        secoes = (corpo.Secao(f"Relevância alta nos últimos {janela_dias} dias ({len(altas)})", itens=altas),)
        if parcial:
            secoes += (corpo.Secao("Avaliação incompleta", (f"Avaliados {len(itens)} de {p['itens']} itens.",)),)
        dados = corpo.Dados(titulo, secoes=secoes)
        motor.gravar(
            con,
            motor.NovoAlerta(
                "resumo_linha_de_base",
                "conteudo",
                "fiscal",
                f"linha_de_base:{p['fonte_codigo']}",
                titulo,
                corpo.renderizar(dados),
            ),
            agora,
            evento_ids=[ev["id"]],
        )


def _periodo(con, tipo, chave, inicio):
    if con.execute("SELECT 1 FROM alertas.alerta WHERE chave_dedup=%s", (chave,)).fetchone():
        return None
    ultimo = con.execute(
        "SELECT max(janela_fim) fim FROM alertas.alerta WHERE tipo_alerta=%s AND NOT previa", (tipo,)
    ).fetchone()["fim"]
    return ultimo + timedelta(microseconds=1) if ultimo else inicio


def executar(con, agora, janela_dias=30):
    local = tempo.para_local(agora)
    hoje = local.date()
    if local.time() >= time(7):
        lembretes.gerar(con, hoje, agora)
        escalonamento.gerar(con, hoje, agora)
    # Segunda a partir das 7h. Se o despachante perdeu a segunda (já havia semanal antes), sai no primeiro dia em que
    # voltar, com a mesma chave da semana; sem semanal anterior (ativação no meio da semana), espera a segunda.
    if (hoje.weekday() == 0 and local.time() >= time(7)) or (
        hoje.weekday() > 0
        and con.execute("SELECT 1 FROM alertas.alerta WHERE tipo_alerta='resumo_semanal' AND NOT previa").fetchone()
    ):
        inicio = _periodo(con, "resumo_semanal", hoje.strftime("semanal:%G-W%V"), agora - timedelta(days=7))
        if inicio:
            resumos.gerar_previa_semanal(con, hoje, agora, previa=False, desde=inicio)
            if hoje.weekday() > 0 or local.time() >= time(9):
                log.warning("Resumo semanal gerado com atraso")
    if calendario.dia_util(hoje) and local.time() >= time(17):
        meia_noite = tempo.local_para_utc(hoje, time())
        inicio = _periodo(con, "resumo_diario", f"diario:{hoje}", meia_noite)
        if inicio and hoje.weekday() == 0:
            # D009-02: o fim de semana (e a sexta depois das 17h) vai no semanal; o diário de segunda só tem a segunda.
            inicio = max(inicio, meia_noite)
        if inicio:
            resumos.gerar_previa_diaria(con, hoje, agora, previa=False, desde=inicio)
    _bases(con, agora, janela_dias)
