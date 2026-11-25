"""Registro de coletores por tipo. Tipo novo = módulo novo que implementa `Coletor` (RNF19)."""

from __future__ import annotations

from painel.coleta.contrato import Coletor


def registro() -> dict[str, Coletor]:
    from painel.coleta.coletores import (
        api_legislativo,
        calculadora_versao,
        html,
        inlabs,
        planalto_capitulos,
        rss,
        tabela,
    )

    coletores: list[Coletor] = [
        html.ColetorHtml(),
        rss.ColetorRss(),
        inlabs.ColetorInlabs(),
        planalto_capitulos.ColetorPlanalto(),
        calculadora_versao.ColetorCalculadora(),
        tabela.ColetorTabela(),
        api_legislativo.ColetorLegislativo(),
    ]
    return {c.tipo: c for c in coletores}
