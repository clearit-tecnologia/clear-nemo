"""Rajada de alertas `alta` (C2, D009-11 + D004-13). Funções puras; o motor consulta o banco e aplica.

Ordem das regras:
1. linha de base: sem alerta (D001-14);
2. trilha `zona_franca`: sempre individual;
3. `gatilho = reavaliacao_diaria`: um aviso agrupado por (dia em São Paulo, `data_referencia`);
4. demais: janela fixa de 15 min (pelo `ocorrido_em` do evento); os 10 primeiros alertas da janela saem
   individuais e o excedente vai num aviso agrupado, gravado quando a janela fecha.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Literal

from painel.nucleo import tempo

JANELA = timedelta(minutes=15)
LIMITE_INDIVIDUAIS = 10

ModoRajada = Literal["sem_alerta", "individual", "reavaliacao", "rajada"]


@dataclass(frozen=True)
class Classificacao:
    modo: ModoRajada
    chave_grupo: str | None = None
    janela_inicio: datetime | None = None
    janela_fim: datetime | None = None


def inicio_janela(momento: datetime) -> datetime:
    """Início da janela fixa de 15 min que contém `momento` (UTC)."""
    m = momento.astimezone(UTC)
    passo = int(JANELA.total_seconds())
    segundos = int(m.timestamp()) // passo * passo
    return datetime.fromtimestamp(segundos, UTC)


def classificar(
    *,
    linha_de_base: bool,
    trilha: str | None,
    gatilho: str | None,
    data_referencia: date | None,
    ocorrido_em: datetime,
    individuais_na_janela: int,
) -> Classificacao:
    inicio = inicio_janela(ocorrido_em)
    fim = inicio + JANELA
    if linha_de_base:
        return Classificacao("sem_alerta")
    if trilha == "zona_franca":
        return Classificacao("individual", janela_inicio=inicio, janela_fim=fim)
    if gatilho == "reavaliacao_diaria":
        dia = tempo.hoje_local_de(ocorrido_em)
        ref = data_referencia.isoformat() if data_referencia else "sem-data"
        return Classificacao("reavaliacao", f"reavaliacao:{dia.isoformat()}:{ref}")
    if individuais_na_janela < LIMITE_INDIVIDUAIS:
        return Classificacao("individual", janela_inicio=inicio, janela_fim=fim)
    return Classificacao("rajada", f"rajada:{inicio.isoformat()}", inicio, fim)


def janela_fechada(c: Classificacao, agora: datetime) -> bool:
    """O aviso agrupado da rajada só é gravado depois que a janela fecha (os demais modos não esperam)."""
    return c.modo != "rajada" or (c.janela_fim is not None and agora >= c.janela_fim)
