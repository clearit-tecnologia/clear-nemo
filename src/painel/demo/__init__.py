"""Semente da demonstração: dados **fictícios** por feature, em etapas com dependência (`@etapa`).

- Só roda com `PAINEL_AMBIENTE` `dev` ou `demo` (falha fechada: ausente, inválido ou outro ambiente → recusa).
- Idempotente: ids determinísticos (`uuid5("demo:<etapa>:<id>")`); rodar de novo não duplica nada.
- Tudo numa transação: dado divergente do esperado desfaz a semente inteira (a demo não sobe com dado errado).
- Itens com `url=https://demo.invalid/...` e `metadados {"demo": true}`; as capturas usam `disparo = 'refiltragem'`,
  que não conta como coleta (a saúde das fontes continua real).

Uso (fase 2, CLI): `painel demo semear [--etapas 004]`.
"""

from __future__ import annotations

import importlib
import logging
import os
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid5

import psycopg

from painel.nucleo import config

log = logging.getLogger(__name__)

AMBIENTES_DEMO = frozenset({"dev", "demo"})
ATOR = "semente-demo"
MODULOS = (
    "painel.demo.etapa_003",
    "painel.demo.etapa_004",
    "painel.demo.etapa_005",
    "painel.demo.etapa_006",
    "painel.demo.etapa_007",
    "painel.demo.etapa_008",
    "painel.demo.etapa_009",
)


class SementeDemoRecusada(RuntimeError):
    """Ambiente não permitido, fonte ausente ou dado divergente do esperado. Nada foi gravado."""


@dataclass
class ContextoSemente:
    con: psycopg.Connection
    hoje: date
    ambiente: str
    armazenamento: Any
    ator: str = ATOR
    resultados: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Etapa:
    codigo: str
    depende: tuple[str, ...]
    executar: Callable[[ContextoSemente], dict[str, Any]]


ETAPAS: dict[str, Etapa] = {}


def etapa(codigo: str, *, depende: Iterable[str] = ()):
    """Registra a função `executar(ctx) -> resumo` da etapa `codigo` (ex.: "004")."""

    def decorar(funcao):
        atual = ETAPAS.get(codigo)
        if atual is not None and atual.executar is not funcao:
            raise ValueError(f"etapa da semente {codigo!r} registrada duas vezes")
        ETAPAS[codigo] = Etapa(codigo, tuple(depende), funcao)
        return funcao

    return decorar


def id_demo(etapa_: str, id_: str) -> UUID:
    return uuid5(NAMESPACE_URL, f"demo:{etapa_}:{id_}")


def ambiente() -> str:
    """`PAINEL_AMBIENTE` pelo `config.carregar_ambiente()`; aceita `demo` mesmo antes de o Literal ter o valor."""
    try:
        valor = config.carregar_ambiente()
    except config.ConfiguracaoInvalida:
        if os.environ.get("PAINEL_AMBIENTE", "").strip() == "demo":
            return "demo"
        raise
    if valor not in AMBIENTES_DEMO:
        raise SementeDemoRecusada(
            f"A semente da demo só roda em dev ou demo (PAINEL_AMBIENTE={valor}); nada foi gravado."
        )
    return valor


def _carregar_modulos() -> None:
    for nome in MODULOS:
        importlib.import_module(nome)


def ordem(pedidas: Iterable[str] | None) -> list[str]:
    """Etapas pedidas + dependências, em ordem topológica. Etapa desconhecida ou ciclo → `SementeDemoRecusada`."""
    _carregar_modulos()
    alvo = list(pedidas) if pedidas else sorted(ETAPAS)
    saida: list[str] = []
    visitando: set[str] = set()

    def visitar(codigo: str) -> None:
        if codigo in saida:
            return
        if codigo not in ETAPAS:
            raise SementeDemoRecusada(f"etapa da semente desconhecida: {codigo!r} (conhecidas: {sorted(ETAPAS)})")
        if codigo in visitando:
            raise SementeDemoRecusada(f"dependência circular na etapa {codigo!r}")
        visitando.add(codigo)
        for dep in ETAPAS[codigo].depende:
            visitar(dep)
        visitando.discard(codigo)
        saida.append(codigo)

    for codigo in alvo:
        visitar(codigo)
    return saida


def semear(
    con: psycopg.Connection, etapas: Iterable[str] | None, hoje: date, *, armazenamento: Any = None
) -> dict[str, Any]:
    """Roda as etapas pedidas (e as dependências) numa transação única. Devolve o resumo por etapa."""
    amb = ambiente()
    if armazenamento is None:
        from painel.nucleo.arquivos import Armazenamento

        raiz = os.environ.get("PAINEL_ARQUIVOS_DIR", "").strip()
        if not raiz:
            raise config.ConfiguracaoInvalida("PAINEL_ARQUIVOS_DIR é obrigatória para a semente da demo")
        armazenamento = Armazenamento(Path(raiz))
    sequencia = ordem(etapas)
    ctx = ContextoSemente(con=con, hoje=hoje, ambiente=amb, armazenamento=armazenamento)
    with con.transaction():
        for codigo in sequencia:
            log.info("semente da demo: etapa", extra={"etapa": codigo, "dia": hoje.isoformat()})
            ctx.resultados[codigo] = ETAPAS[codigo].executar(ctx)
    return ctx.resultados
