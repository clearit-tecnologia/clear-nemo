"""Processo `trabalhador` (plano 002 ADR-14): três laços em threads.

- consumidor: lê eventos e os transforma em trabalhos (consumo transacional);
- fila `geral`: extração, regras e diffs determinísticos;
- fila `ia`: chamadas ao LLM, num processo só em todo o sistema; `ia_workers` laços nele (padrão 1 = um por vez).

Cada laço grava o próprio batimento; o `vigia` confere os três e a idade da fila.
As features registram consumidores com `registrar_consumidor` e tarefas com `@fila.tarefa`.
"""

from __future__ import annotations

import importlib
import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass

from painel.nucleo import batimento, eventos, fila
from painel.nucleo.banco import conectar

log = logging.getLogger(__name__)

CONSUMO_S = 30
# importados na subida para registrar tarefas e consumidores
MODULOS_FEATURES = ["painel.classificacao", "painel.relevancia.consumidor", "painel.chatbot.consumidor"]


@dataclass(frozen=True)
class Consumidor:
    nome: str
    tipos: list[str]
    tratar: Callable  # (con, evento, ctx) -> str | None


CONSUMIDORES: dict[str, Consumidor] = {}


def registrar_consumidor(nome: str, tipos: list[str]):
    def decorar(funcao):
        CONSUMIDORES[nome] = Consumidor(nome, tipos, funcao)
        return funcao

    return decorar


def carregar_features(modulos: list[str] | None = None) -> None:
    for nome in MODULOS_FEATURES if modulos is None else modulos:
        importlib.import_module(nome)


def _bater(ctx: fila.ContextoTrabalho, processo: str) -> Callable[[], None]:
    def bater() -> None:
        with conectar(ctx.url_banco) as con, con.transaction():
            batimento.registrar(con, processo, ctx.relogio.agora())

    return bater


def consumir_uma_vez(ctx: fila.ContextoTrabalho) -> int:
    total = 0
    for c in list(CONSUMIDORES.values()):
        ok, _ = eventos.consumir(ctx.url_banco, c.nome, c.tipos, lambda con, ev, c=c: c.tratar(con, ev, ctx))
        total += ok
    return total


def laco_consumidor(ctx: fila.ContextoTrabalho, parar: threading.Event, intervalo_s: float = CONSUMO_S) -> None:
    bater = _bater(ctx, "trabalhador:consumidor")
    while not parar.is_set():
        try:
            bater()
            consumir_uma_vez(ctx)
        except Exception:
            log.exception("laço consumidor falhou")
        parar.wait(intervalo_s)


def executar(
    ctx: fila.ContextoTrabalho,
    parar: threading.Event | None = None,
    *,
    ocioso_s: float = 2.0,
    consumo_s: float = CONSUMO_S,
    ia_workers: int = 1,
) -> None:
    parar = parar or threading.Event()
    threads = [
        threading.Thread(target=laco_consumidor, args=(ctx, parar, consumo_s), name="consumidor", daemon=True),
        threading.Thread(
            target=fila.executar_laco,
            args=(ctx, "geral", parar),
            kwargs={"ocioso_s": ocioso_s, "batimento": _bater(ctx, "trabalhador:geral")},
            name="fila-geral",
            daemon=True,
        ),
        threading.Thread(
            target=fila.executar_laco,
            args=(ctx, "ia", parar),
            kwargs={"ocioso_s": ocioso_s, "batimento": _bater(ctx, "trabalhador:ia"), "workers": ia_workers},
            name="fila-ia",
            daemon=True,
        ),
    ]
    for t in threads:
        t.start()
    log.info("trabalhador iniciado", extra={"laços": [t.name for t in threads]})
    while not parar.is_set():
        mortos = [t.name for t in threads if not t.is_alive()]
        if mortos:
            parar.set()
            raise RuntimeError(f"laço(s) do trabalhador encerrado(s): {', '.join(mortos)}")
        parar.wait(1.0)
    for t in threads:
        # a fila `ia` já limita a própria espera (maior timeout em curso + folga) antes de soltar a trava
        t.join(timeout=None if t.name == "fila-ia" else 10)
