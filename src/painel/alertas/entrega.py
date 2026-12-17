"""Entregador: envia os alertas com entrega vencida (`agendada` ou `falha_temporaria` com `agendada_para <= agora`)
pelo canal correspondente e grava o resultado como nova linha de `alertas.entrega` (só inserção).

- Destinatários: os ativos da lista do alerta (ou só a pessoa de `para_ator`), lidos na hora do envio; lista vazia
  → `recusado_lista` (o painel mostra a falha, Princípio 5).
- O corpo passa de novo pela guarda de privacidade antes de sair (`bloqueado_privacidade`).
- Falha temporária: novas tentativas em 1, 2 e 4 min; depois `falha_definitiva`.
"""

from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Mapping
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any

import psycopg

from painel.alertas import corpo as c
from painel.alertas import listas
from painel.alertas.canais.base import Canal, Envio, Mensagem
from painel.nucleo import eventos, logs
from painel.nucleo.eventos import esquemas

log = logging.getLogger(__name__)

ESPERAS = (timedelta(minutes=1), timedelta(minutes=2), timedelta(minutes=4))
DOMINIO_MENSAGEM = "painel-tributario.invalid"
PREFIXO_ASSUNTO = "[Nemo]"


def id_mensagem(alerta_id: str) -> str:
    return f"<alerta-{alerta_id}@{DOMINIO_MENSAGEM}>"


def assunto(alerta: Mapping[str, Any], titulo_pai: str | None) -> str:
    if titulo_pai:  # continuação: mesmo assunto do alerta pai, para o cliente de e-mail agrupar a conversa
        return f"Re: {PREFIXO_ASSUNTO} {titulo_pai}"
    return f"{PREFIXO_ASSUNTO} {alerta['titulo']}"


def destinatarios(con: psycopg.Connection, lista: str, para_ator: str | None) -> tuple[str, ...]:
    linhas = con.execute(
        """SELECT endereco FROM alertas.destinatario
            WHERE lista = %s AND ativo AND (%s::text IS NULL OR ator_id = %s) ORDER BY endereco""",
        (lista, para_ator, para_ator),
    ).fetchall()
    return tuple(r["endereco"] for r in linhas)


def _pendentes(
    con: psycopg.Connection, agora: datetime, canal: str, limite: int, alerta_id: str | None = None
) -> list[dict[str, Any]]:
    return con.execute(
        """SELECT s.id AS entrega_id, s.canal, s.tentativa, s.resultado AS ultimo, a.*,
                  (SELECT destino FROM alertas.entrega x WHERE x.alerta_id=a.id AND x.canal=s.canal
                   AND x.tentativa=0 ORDER BY id LIMIT 1) AS assinatura,
                  p.titulo AS titulo_pai, p.id AS pai_id
             FROM alertas.situacao_entrega s
             JOIN alertas.alerta a ON a.id = s.alerta_id
             LEFT JOIN alertas.alerta p ON p.id = a.alerta_pai_id
            WHERE s.canal = %s AND s.resultado IN ('agendada', 'falha_temporaria') AND s.agendada_para <= %s
            AND (%s::uuid IS NULL OR a.id=%s)
            ORDER BY s.agendada_para, s.id
            LIMIT %s""",
        (canal, agora, alerta_id, alerta_id, limite),
    ).fetchall()


def _registrar(
    con: psycopg.Connection, linha: Mapping[str, Any], envio: Envio, tentativa: int, agora: datetime, id_msg: str | None
) -> str:
    resultado: str = envio.resultado
    agendada = agora
    if resultado == "falha_temporaria":
        if tentativa <= len(ESPERAS):
            agendada = agora + ESPERAS[tentativa - 1]
        else:
            resultado = "falha_definitiva"
    con.execute(
        """INSERT INTO alertas.entrega (alerta_id, canal, destino, tentativa, agendada_para, resultado, codigo, detalhe,
                                        id_mensagem)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
        (
            linha["id"],
            linha["canal"],
            logs.higienizar(envio.destino),
            tentativa,
            agendada,
            resultado,
            logs.higienizar(envio.codigo),
            logs.higienizar(envio.detalhe or "")[:2000] or None,
            logs.higienizar(id_msg) if resultado in ("sucesso", "aceito") else None,
        ),
    )
    return resultado


def _estado_canal(con, linha, agora, resultado, tentativa, codigo):
    canal, lista = linha["canal"], linha["lista"]
    if canal == "caixa_entrada" or (linha["chave_agrupamento"] or "").startswith("canal:"):
        return
    if resultado == "falha_definitiva":
        evento = esquemas.CanalFalhou(canal=canal, lista=lista, codigo=codigo, tentativas=tentativa, falhou_em=agora)
        # O outro transporte pode já ter sido agendado ou entregue em paralelo.
        outro = {"teams_workflows": "email_graph", "email_graph": "teams_workflows"}.get(canal)
        if outro and lista == "fiscal":
            con.execute(
                """INSERT INTO alertas.entrega(alerta_id,canal,destino,tentativa,agendada_para,resultado)
                SELECT %s,%s,%s,0,%s,'agendada' WHERE NOT EXISTS
                (SELECT 1 FROM alertas.entrega WHERE alerta_id=%s AND canal=%s)""",
                (linha["id"], outro, linha["assinatura"], agora, linha["id"], outro),
            )
    elif resultado in ("aceito", "sucesso"):
        anterior = con.execute(
            """SELECT tipo,payload FROM nucleo.evento
          WHERE tipo IN ('alertas.canal_falhou','alertas.canal_normalizado')
          AND payload->>'canal'=%s AND payload->>'lista'=%s ORDER BY id DESC LIMIT 1""",
            (canal, lista),
        ).fetchone()
        if not anterior or anterior["tipo"] != "alertas.canal_falhou":
            return
        evento = esquemas.CanalNormalizado(
            canal=canal, lista=lista, falhou_desde=anterior["payload"]["falhou_em"], voltou_em=agora
        )
    else:
        return
    eventos.publicar(con, evento, origem="alertas", chave_agrupamento=f"canal:{canal}:{lista}")


def _assunto_resposta(linha: Mapping[str, Any], responder_a: str | None) -> str:
    if linha["titulo_pai"] and not responder_a:
        return f"Continuação de {linha['titulo_pai']}"
    return assunto(linha, linha["titulo_pai"])


def entregar(
    con: psycopg.Connection, agora: datetime, canal: Canal, *, limite: int = 200, alerta_id: str | None = None
) -> Counter:
    """Envia o que venceu no `canal`. Cada alerta num savepoint: um envio que falha não impede os demais."""
    contagem: Counter = Counter()
    for linha in _pendentes(con, agora, canal.nome, limite, alerta_id):
        tentativa = linha["tentativa"] + 1
        try:
            with con.transaction():
                dest = destinatarios(con, linha["lista"], linha["para_ator"])
                atual = listas.assinatura(con, linha["lista"])
                if not dest or atual == "invalida" or (atual or linha["lista"]) != linha["assinatura"]:
                    envio = Envio(
                        "falha_definitiva",
                        linha["lista"],
                        detalhe="Lista alterada, sem destinatários ou fora dos permitidos.",
                    )
                    con.execute(
                        """INSERT INTO alertas.entrega (alerta_id, canal, destino, tentativa, agendada_para, resultado,
                                                        detalhe)
                           VALUES (%s, %s, %s, %s, %s, 'recusado_lista', %s)""",
                        (linha["id"], canal.nome, envio.destino, tentativa, agora, envio.detalhe),
                    )
                    contagem["recusado_lista"] += 1
                    continue
                try:
                    c.conferir(linha["corpo_texto"])
                    c.conferir(linha["corpo_html"])
                except c.AlertaBloqueado as erro:
                    con.execute(
                        """INSERT INTO alertas.entrega (alerta_id, canal, destino, tentativa, agendada_para, resultado,
                                                        detalhe)
                           VALUES (%s, %s, %s, %s, %s, 'bloqueado_privacidade', %s)""",
                        (linha["id"], canal.nome, linha["lista"], tentativa, agora, str(erro)),
                    )
                    log.error("entrega bloqueada pela guarda de privacidade", extra={"alerta": str(linha["id"])})
                    contagem["bloqueado_privacidade"] += 1
                    continue
                id_msg = id_mensagem(str(linha["id"]))
                responder_a = None
                if linha["pai_id"] and getattr(canal, "aceita_resposta", False):
                    pai = con.execute(
                        """SELECT id_mensagem FROM alertas.situacao_entrega
                         WHERE alerta_id=%s AND canal=%s AND resultado IN ('sucesso','aceito')""",
                        (linha["pai_id"], canal.nome),
                    ).fetchone()
                    responder_a = pai["id_mensagem"] if pai else None
                texto = linha["corpo_texto"]
                if canal.nome == "teams_workflows" and linha["link"]:
                    texto = c.texto_cartao(texto, linha["link"])
                mensagem = Mensagem(
                    alerta_id=str(linha["id"]),
                    lista=linha["lista"],
                    assunto=_assunto_resposta(linha, responder_a),
                    texto=texto,
                    html=linha["corpo_html"],
                    destinatarios=dest,
                    criado_em=linha["criado_em"],
                    id_mensagem=id_msg,
                    em_resposta_a=responder_a,
                )
                try:
                    envio = canal.enviar(mensagem, responder_a=responder_a)
                    if linha["pai_id"] and not responder_a:
                        envio = replace(envio, detalhe="Continuação enviada como mensagem nova.")
                except Exception as erro:  # o canal não pode derrubar o entregador; fica registrado e tenta de novo
                    # O traceback passa pelo FormatadorJson, que mascara os segredos registrados (URL do Teams, sig).
                    log.exception("falha no canal de entrega", extra={"alerta": str(linha["id"]), "canal": canal.nome})
                    envio = Envio("falha_temporaria", linha["lista"], codigo=type(erro).__name__)
                resultado = _registrar(con, linha, envio, tentativa, agora, envio.id_mensagem)
                _estado_canal(con, linha, agora, resultado, tentativa, envio.codigo)
                contagem[resultado] += 1
                if resultado == "falha_definitiva":
                    log.error("entrega falhou de vez", extra={"alerta": str(linha["id"]), "canal": canal.nome})
        except Exception:
            contagem["erro"] += 1
            log.exception("falha ao registrar a entrega", extra={"alerta": str(linha["id"]), "canal": canal.nome})
    if contagem:
        log.info("entregas processadas", extra={"canal": canal.nome, "resultados": dict(contagem)})
    return contagem
