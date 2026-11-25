"""Registro de coletores por tipo. Tipo novo = módulo novo que implementa `Coletor` (RNF19)."""

from __future__ import annotations

from painel.coleta.contrato import Coletor


def registro() -> dict[str, Coletor]:
    from painel.coleta.coletores import html, rss

    coletores: list[Coletor] = [
        html.ColetorHtml(),
        rss.ColetorRss(),
    ]
    return {c.tipo: c for c in coletores}
