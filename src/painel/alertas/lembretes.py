"""Lembrete pessoal D-3 pelo contrato da 006. A consulta de atrasos alimenta apenas os resumos."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

import psycopg

from painel.alertas import corpo as c
from painel.alertas.motor import NovoAlerta, gravar, url_painel
from painel.nucleo import tempo

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class AcaoPrazo:
    acao_id: str
    descricao: str
    prazo: date
    situacao: str
    acompanhante: str | None
    item_id: str | None
    dias_uteis_atraso: int = 0

    @property
    def link(self) -> str:
        return f"/acoes/{self.acao_id}"


def _fonte_006() -> Callable[[psycopg.Connection, date], list[Mapping[str, Any]]] | None:
    try:
        from painel.revisao import consultas, prazos
    except ImportError:
        return None
    funcao = getattr(consultas, "acoes_para_alertas", None)
    if funcao is None or getattr(prazos, "situacao_prazo", None) is None:
        return None
    return funcao


def acoes_com_prazo(con: psycopg.Connection, hoje: date) -> list[AcaoPrazo]:
    """Ações abertas com situação de prazo que interessa aos alertas; [] (com log) se a 006 não existir."""
    fonte = _fonte_006()
    if fonte is None:
        log.info("lembretes da 006 indisponíveis (painel.revisao.consultas.acoes_para_alertas ausente); pulados")
        return []
    if not con.execute("SELECT to_regclass('revisao.acao_vigente') IS NOT NULL AS ok").fetchone()["ok"]:
        log.info("lembretes da 006 indisponíveis (schema revisao ausente no banco); pulados")
        return []
    from painel.revisao import prazos

    saida = []
    for a in fonte(con, hoje):
        situacao = a.get("situacao") or prazos.situacao_prazo(a, hoje)
        if situacao in (None, "no_prazo"):
            continue
        saida.append(
            AcaoPrazo(
                acao_id=str(a["acao_id"]),
                descricao=str(a.get("descricao") or "Ação do plano"),
                prazo=a["prazo"],
                situacao=situacao,
                acompanhante=(a.get("acompanhante") or None),
                item_id=str(a["item_id"]) if a.get("item_id") else None,
                dias_uteis_atraso=int(a.get("dias_uteis_atraso") or 0),
            )
        )
    return saida


def fonte_lembrete(con: psycopg.Connection, hoje: date) -> list[Mapping[str, Any]]:
    if not con.execute("SELECT to_regprocedure('revisao.acoes_para_lembrete(date,integer)') AS funcao").fetchone()[
        "funcao"
    ]:
        log.warning("Função revisao.acoes_para_lembrete ausente; lembretes pulados")
        return []
    return con.execute("SELECT * FROM revisao.acoes_para_lembrete(%s, 3)", (hoje,)).fetchall()


def _titulo(a: AcaoPrazo) -> str:
    return f"Lembrete: ação vence em {tempo.formatar_data(a.prazo)}: {a.descricao}"


def gerar(con: psycopg.Connection, hoje: date, agora: datetime) -> int:
    """Grava os lembretes do dia (idempotente pela chave). Devolve quantos alertas novos foram criados."""
    novos = 0
    for linha in fonte_lembrete(con, hoje):
        para = linha["responsavel_ator_id"]
        if not para:
            log.warning("Ação sem responsável ativa; lembrete pulado")
            continue
        a = AcaoPrazo(
            str(linha["acao_id"]),
            linha["descricao"],
            linha["prazo"],
            "lembrete_d3",
            linha["responsavel_nome"],
            str(linha["item_id"]) if linha["item_id"] else None,
        )
        titulo = _titulo(a)[:300]
        campos = [
            ("Prazo", tempo.formatar_data(a.prazo)),
            ("Ação", a.descricao),
        ]
        if a.item_id:
            campos.append(("Item", url_painel(f"/itens/{a.item_id}") or ""))
        if a.acompanhante:
            campos.append(("Responsável", a.acompanhante))
        corpo = c.renderizar(
            c.Dados(titulo=titulo, campos=tuple(campos), link=url_painel(a.link), link_rotulo="Abrir a ação")
        )
        _, criado = gravar(
            con,
            NovoAlerta(
                tipo_alerta="lembrete_acao",
                categoria="conteudo",
                lista="fiscal",
                para_ator=para,
                chave_dedup=f"lembrete:{a.acao_id}:{a.prazo.isoformat()}:{a.situacao}",
                titulo=titulo,
                corpo=corpo,
                link=a.link,
                resumo=f"Prazo {tempo.formatar_data(a.prazo)}.",
                prioridade="media",
                item_id=a.item_id,
                conteudo={"acao_id": a.acao_id, "situacao": a.situacao},
            ),
            agora,
            canais=("caixa_entrada",),
        )
        novos += int(criado)
    log.info("lembretes de ações gerados", extra={"novos": novos, "dia": hoje.isoformat()})
    return novos
