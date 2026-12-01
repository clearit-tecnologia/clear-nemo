"""Reavaliação diária das regras de prazo (spec 004 §5.3, plano 004 §7.5, ADR-46). **Só regras, sem LLM.**

Candidatos: itens cuja avaliação vigente se apoia na classificação vigente e que têm data de vigência (ou de
produção) entre hoje e `hoje + limite_365`. Reaproveita a camada da vigente e grava uma versão nova
(`origem = regra`, `gatilho = reavaliacao_diaria`) só quando a relevância final, os motivos, a data de referência
ou a sinalização mudam. Nada rebaixa (D004-11). Rodar duas vezes no mesmo dia não duplica nada.

A periódica (M3) e o comando `painel relevancia reavaliar` chamam `reavaliar_prazos` numa transação.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, timedelta

import psycopg

from painel.relevancia import avaliacao, persistencia
from painel.relevancia import config as rconfig
from painel.relevancia.config import ConfigRelevancia
from painel.relevancia.tipos import nivel

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class ResumoReavaliacao:
    candidatos: int
    novas: int
    elevadas: int
    sinalizadas: int


def _sinal(con: psycopg.Connection, avaliacao_id: str) -> tuple | None:
    s = con.execute(
        "SELECT regra, data_referencia FROM relevancia.sinalizacao WHERE avaliacao_id = %s", (avaliacao_id,)
    ).fetchone()
    return (s["regra"], s["data_referencia"]) if s else None


def reavaliar_prazos(
    con: psycopg.Connection, hoje: date, *, cfg: ConfigRelevancia | None = None, ator: str = "sistema"
) -> ResumoReavaliacao:
    cfg = cfg or rconfig.carregar()
    limite = hoje + timedelta(days=cfg.limites_dias.vigencia_365)
    candidatos = con.execute(
        """SELECT v.* FROM relevancia.vigente v
             JOIN classificacao.vigente c ON c.item_id = v.item_id AND c.id = v.classificacao_id
            WHERE EXISTS (SELECT 1 FROM classificacao.datas_vigentes d
                           WHERE d.item_id = v.item_id AND d.tipo_data IN ('vigencia', 'producao')
                             AND d.data BETWEEN %s AND %s)
            ORDER BY v.item_id""",
        (hoje, limite),
    ).fetchall()
    novas = elevadas = sinalizadas = 0
    for v in candidatos:
        item_id = str(v["item_id"])
        with con.transaction():
            e = avaliacao.carregar_entrada(
                con, None, item_id, diff_nt_id=v["diff_nt_id"], diff_tabela_id=v["diff_tabela_id"]
            )
            if e is None:
                continue
            motivos_v = persistencia.motivos_de(con, v["id"])
            base = avaliacao.base_da_vigente(v, motivos_v, persistencia.trechos_de(con, v["id"]))
            nova, cons = avaliacao.montar(
                e,
                base,
                cfg,
                hoje,
                "reavaliacao_diaria",
                perfil_versao=v["perfil_versao"],
                origem="regra",
                confirmadas=avaliacao.datas_confirmadas(con, item_id),
                relevancia_anterior=v["relevancia_final"],
                ator=ator,
            )
            if nova.relevancia_final == v["relevancia_final"] and not cons.motivos:
                nova.motivos = motivos_v  # mantida pela monotonicidade: os motivos de antes continuam valendo
            sinal_novo = (nova.sinalizacao.regra, nova.sinalizacao.data_referencia) if nova.sinalizacao else None
            mudou = (
                nova.relevancia_final != v["relevancia_final"]
                or [m.rotulo for m in nova.motivos] != [m.rotulo for m in motivos_v]
                or (nova.data.data if nova.data else None) != v["data_referencia"]
                or sinal_novo != _sinal(con, v["id"])
            )
            if not mudou:
                continue
            g = persistencia.gravar(con, nova)
            if not g.gravou:
                continue
            novas += 1
            elevadas += nivel(nova.relevancia_final) > nivel(v["relevancia_final"])
            sinalizadas += sinal_novo is not None and _sinal(con, v["id"]) is None
    resumo = ResumoReavaliacao(len(candidatos), novas, elevadas, sinalizadas)
    log.info(
        "reavaliação diária de prazos concluída",
        extra={"dia": hoje.isoformat(), **resumo.__dict__},
    )
    return resumo
