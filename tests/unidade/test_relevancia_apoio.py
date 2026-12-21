"""Apoio dos testes unitários do filtro de relevância: configuração real e Perfil Fiscal v0, sem banco."""

from __future__ import annotations

from functools import cache
from pathlib import Path

from painel.referencia.semente import carregar_perfil
from painel.relevancia import config
from painel.relevancia.tipos import PerfilRelevancia

RAIZ = Path(__file__).resolve().parents[2]


@cache
def cfg() -> config.ConfigRelevancia:
    return config.carregar(RAIZ / "config" / "relevancia.yaml")


@cache
def perfil() -> PerfilRelevancia:
    return PerfilRelevancia.de_documento(carregar_perfil(RAIZ / "config"), "perfil-0/teste")


def test_configuracao_real_carrega():
    c = cfg()
    assert c.limites_dias.vigencia_proxima == 30
    assert c.exigir_estrutural_365 is True
    assert c.avaliacao_conjunto.cobertura_minima_alta == 0.85
    assert c.avaliacao_conjunto.precisao_minima_relevante == 0.60
    assert c.regras_versao.startswith("relevancia-2/")  # v2: trilha com termo (20/12/2026)
    assert "emissao_simples_mei" in perfil().exclusoes
