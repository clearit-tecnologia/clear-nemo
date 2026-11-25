"""Registro de coletores por tipo. Tipo novo = módulo novo que implementa `Coletor` (RNF19)."""

from __future__ import annotations

from painel.coleta.contrato import Coletor


def registro() -> dict[str, Coletor]:
    from painel.coleta.coletores import html, inlabs, planalto_capitulos, rss

    coletores: list[Coletor] = [
        html.ColetorHtml(),
        rss.ColetorRss(),
        inlabs.ColetorInlabs(),
        planalto_capitulos.ColetorPlanalto(),
    ]
    return {c.tipo: c for c in coletores}
