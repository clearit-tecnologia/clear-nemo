"""Lembretes das ações do plano (spec 006 → 009; D006-01, D006-03), a partir do estado da 006.

Fonte: `painel.revisao.consultas.acoes_para_alertas(con, hoje)` com a situação de `prazos.situacao_prazo`. Se a 006
não estiver instalada (módulo ou função ausente), os lembretes são pulados e isso vai ao log.
- `lembrete_d3` e `vence_hoje` → ao acompanhante fiscal da ação;
- `escalar` (atrasada há mais de 2 dias úteis) → à outra administradora;
- `atrasada` → sem alerta individual (fica em destaque nos resumos).
Um alerta por (ação, prazo, situação): `lembrete:<acao_id>:<prazo>:<situacao>`.

O acompanhante é o `ator` da sessão (ex.: `admin.demo`); o destinatário é achado pelo `ator_id` (`teste:admin.demo`
no login de teste). Sem destinatário cadastrado para ele, o lembrete vai à lista fiscal inteira (e fica no log).
"""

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

SITUACOES_ALERTA = frozenset({"lembrete_d3", "vence_hoje", "escalar"})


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


def _ator_do_acompanhante(con: psycopg.Connection, acompanhante: str | None) -> str | None:
    if not acompanhante:
        return None
    alvo = acompanhante.strip().casefold()
    linha = con.execute(
        """SELECT ator_id FROM alertas.destinatario
            WHERE lista = 'fiscal' AND ativo AND ator_id IS NOT NULL
              AND (lower(ator_id) = %(a)s OR lower(split_part(ator_id, ':', 2)) = %(a)s)
            ORDER BY id LIMIT 1""",
        {"a": alvo},
    ).fetchone()
    return linha["ator_id"] if linha else None


def _outra_administradora(con: psycopg.Connection, ator_id: str | None) -> str | None:
    linha = con.execute(
        """SELECT ator_id FROM alertas.destinatario
            WHERE lista = 'fiscal' AND ativo AND ator_id IS NOT NULL AND ator_id IS DISTINCT FROM %s
            ORDER BY id LIMIT 1""",
        (ator_id,),
    ).fetchone()
    return linha["ator_id"] if linha else None


def _titulo(a: AcaoPrazo) -> str:
    if a.situacao == "vence_hoje":
        return f"Ação vence hoje: {a.descricao}"
    if a.situacao == "escalar":
        return f"Ação atrasada há {a.dias_uteis_atraso} dias úteis: {a.descricao}"
    return f"Lembrete: ação vence em {tempo.formatar_data(a.prazo)}: {a.descricao}"


def gerar(con: psycopg.Connection, hoje: date, agora: datetime) -> int:
    """Grava os lembretes do dia (idempotente pela chave). Devolve quantos alertas novos foram criados."""
    novos = 0
    for a in acoes_com_prazo(con, hoje):
        if a.situacao not in SITUACOES_ALERTA:
            continue
        acomp = _ator_do_acompanhante(con, a.acompanhante)
        if acomp is None:
            log.warning(
                "acompanhante da ação sem destinatário cadastrado; lembrete vai à lista fiscal",
                extra={"acao": a.acao_id},
            )
        para = _outra_administradora(con, acomp) if a.situacao == "escalar" else acomp
        titulo = _titulo(a)[:300]
        campos = [
            ("Prazo", tempo.formatar_data(a.prazo)),
            (
                "Situação",
                {
                    "lembrete_d3": "vence em até 3 dias",
                    "vence_hoje": "vence hoje",
                    "escalar": "atrasada; escalada à outra administradora",
                }[a.situacao],
            ),
        ]
        if a.acompanhante:
            campos.append(("Acompanhante", a.acompanhante))
        corpo = c.renderizar(
            c.Dados(titulo=titulo, campos=tuple(campos), link=url_painel(a.link), link_rotulo="Abrir a ação")
        )
        marcas = ("prazo_vencido",) if a.situacao == "escalar" else ()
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
                prioridade="urgente" if a.situacao == "escalar" else "media",
                item_id=a.item_id,
                marcas=marcas,
                conteudo={"acao_id": a.acao_id, "situacao": a.situacao},
            ),
            agora,
        )
        novos += int(criado)
    log.info("lembretes de ações gerados", extra={"novos": novos, "dia": hoje.isoformat()})
    return novos
