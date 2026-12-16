"""Escalonamento de ação atrasada na caixa de entrada (spec 009 CA009-16, plano 009 §6.4, T17; spec 006 D006-03,
D006-16, D006-19).

- Quem decide **quais** ações escalam é a 006: `painel.revisao.consultas.acoes_para_escalonamento(con, hoje)`,
  em Python com o mesmo cálculo de dias úteis de `revisao.prazos` (sem segundo calendário no banco),
  devolve as ações abertas com mais de 5 dias úteis completos de atraso (dispara no 6º dia útil; fins de semana e
  feriados não contam), **uma linha por destinatária** (Bianca e Katiane, D006-16),
  com a responsável atual e a chave estável.
- Aqui só se grava o aviso: um alerta `escalonamento_acao` por linha, pessoal (`para_ator` = destinatária), na lista
  `fiscal`, com entrega pelo canal `caixa_entrada`. Idempotente pela chave
  `escalonamento:<acao_id>:<prazo>:<destinataria>`: rodar de novo não duplica; reprogramar o prazo gera chave nova.
- Sem responsável ativo, o aviso diz "Alguém precisa pegar essa atividade". E-mail fica fora do MVP.
- Falha de entrega fica `falha_temporaria` e o entregador tenta de novo sobre o mesmo alerta (não cria outro).

Se a função da 006 ainda não existir, nada é gerado e isso vai ao log (como os lembretes).
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, is_dataclass
from datetime import date, datetime
from typing import Any

import psycopg

from painel.alertas import corpo as c
from painel.alertas.canais.caixa_entrada import NOME as CANAL
from painel.alertas.motor import NovoAlerta, gravar, url_painel
from painel.nucleo import tempo

log = logging.getLogger(__name__)

TIPO = "escalonamento_acao"
SEM_RESPONSAVEL = "Alguém precisa pegar essa atividade"
FUNCAO_006 = "painel.revisao.consultas.acoes_para_escalonamento"

Fonte = Callable[[psycopg.Connection, date], Sequence[Mapping[str, Any]]]


def fonte_006(con: psycopg.Connection, hoje: date) -> list[Mapping[str, Any]]:
    """Linhas da 006, uma por destinatária (contrato combinado com a Ágatha em 16/12/2026): `acao_id`, `prazo`,
    `descricao`, `item_id`, `dias_uteis_atraso`, `destinataria_ator_id`, `responsavel_ator_id`, `responsavel_nome`
    e `chave` (`escalonamento:<ação>:<prazo>:<destinatária>`). Aceita dict ou dataclass."""
    from painel.revisao import consultas as consultas_006

    funcao = getattr(consultas_006, "acoes_para_escalonamento", None)
    if funcao is None:
        log.warning("função da 006 ausente; escalonamento de ações pulado", extra={"funcao": FUNCAO_006})
        return []
    return [asdict(x) if is_dataclass(x) and not isinstance(x, type) else x for x in funcao(con, hoje)]


def chave(linha: Mapping[str, Any]) -> str:
    """A da 006, se vier; senão a mesma forma (D006-16)."""
    return linha.get("chave") or (
        f"escalonamento:{linha['acao_id']}:{linha['prazo'].isoformat()}:{linha['destinataria_ator_id']}"
    )


def novo_alerta(linha: Mapping[str, Any]) -> NovoAlerta:
    acao_id, prazo = str(linha["acao_id"]), linha["prazo"]
    responsavel = linha.get("responsavel_nome") if linha.get("responsavel_ator_id") else None
    dias = linha.get("dias_uteis_atraso")
    atraso = f"atrasada há {dias} dias úteis" if dias else "atrasada"
    descricao = linha["descricao"]
    titulo = f"{SEM_RESPONSAVEL}: {descricao}" if responsavel is None else f"Ação {atraso}: {descricao}"
    link = f"/acoes/{acao_id}"
    campos: tuple[tuple[str, str], ...] = (
        ("Prazo", tempo.formatar_data(prazo)),
        ("Situação", atraso),
        ("Responsável", responsavel or "sem responsável ativo"),
    )
    corpo = c.renderizar(
        c.Dados(
            titulo=titulo[:300],
            introducao=SEM_RESPONSAVEL + "." if responsavel is None else None,
            campos=campos,
            link=url_painel(link),
            link_rotulo="Abrir a ação",
        )
    )
    return NovoAlerta(
        tipo_alerta=TIPO,
        categoria="conteudo",
        lista="fiscal",
        para_ator=str(linha["destinataria_ator_id"]),
        chave_dedup=chave(linha),
        titulo=titulo[:300],
        corpo=corpo,
        link=link,
        resumo=f"Prazo {tempo.formatar_data(prazo)}; {atraso}.",
        prioridade="urgente",
        item_id=str(linha["item_id"]) if linha.get("item_id") else None,
        marcas=("prazo_vencido",),
        conteudo={
            "acao_id": acao_id,
            "prazo": prazo.isoformat(),
            "responsavel_ator_id": linha.get("responsavel_ator_id"),
            "sem_responsavel": responsavel is None,
        },
    )


def gerar(con: psycopg.Connection, hoje: date, agora: datetime, *, fonte: Fonte = fonte_006) -> int:
    """Grava os avisos do dia (idempotente). Devolve quantos alertas novos foram criados."""
    novos = 0
    for linha in fonte(con, hoje):
        _, criado = gravar(con, novo_alerta(linha), agora, canais=(CANAL,))
        novos += int(criado)
    log.info("escalonamentos de ações gerados", extra={"novos": novos, "dia": hoje.isoformat()})
    return novos
