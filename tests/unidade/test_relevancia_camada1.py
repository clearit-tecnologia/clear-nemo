"""Camada 1 por tabela de casos: trilha Zona Franca → exclusão (com salvaguarda) → sem termos da reforma.

CA004-01 a 04; D004-03, D004-05 e D004-17.
"""

from __future__ import annotations

import pytest

from painel.relevancia.camada1 import EntradaCamada1, avaliar
from tests.unidade.test_relevancia_apoio import cfg, perfil


def _e(titulo: str, texto: str = "", **kw) -> EntradaCamada1:
    base = {"papel": "oficial", "trilha": "geral", "fonte_codigo": "cgibs-resolucoes", "titulo": titulo}
    return EntradaCamada1(**(base | {"paginas": (texto,) if texto else ()} | kw))


CASOS = [
    # (id, entrada, relevância esperada, código do motivo, detalhe/termo esperado)
    (
        "zf_vence_exclusao",  # CA004-01
        _e("Ato Conjunto nº 31/2026 — combustíveis nas Áreas de Livre Comércio", "Trata de combustíveis e da CBS."),
        "alta",
        "trilha_zona_franca",
        "Áreas de Livre Comércio",
    ),
    (
        "fonte_da_trilha",  # CA004-02
        _e(
            "Resolução CAS nº 912/2026",
            "Aprova projeto industrial.",
            trilha="zona_franca",
            fonte_codigo="suframa-resolucoes-cas",
        ),
        "alta",
        "trilha_zona_franca",
        "fonte:suframa-resolucoes-cas",
    ),
    (
        "complementar_zf",  # D004-05: notícia da trilha é alta (sinal de buscar o ato, na visão)
        _e(
            "Governo estuda crédito presumido de IBS na ZFM", papel="complementar", fonte_codigo="reformatributaria-rss"
        ),
        "alta",
        "trilha_zona_franca",
        "crédito presumido + ZFM",
    ),
    (
        "credito_presumido_sozinho",  # D004-03: sem termo territorial não dispara a trilha
        _e("Crédito presumido de CBS para transportador autônomo", "Regulamenta o crédito presumido da CBS."),
        None,
        None,
        None,
    ),
    (
        "revenda_presencial_com_territorial",  # D004-03
        _e("Revenda presencial na Amazônia Ocidental", "Disciplina a revenda presencial de bens com IBS."),
        "alta",
        "trilha_zona_franca",
        "revenda presencial + Amazônia Ocidental",
    ),
    (
        "exclusao_combustiveis",  # CA004-03
        _e(
            "Resolução CGIBS nº 44/2026 — regime específico de combustíveis",
            "Disciplina a incidência do IBS e da CBS no regime específico.",
        ),
        "nao_se_aplica",
        "exclusao",
        "combustiveis",
    ),
    (
        "exclusao_simples_emissao",  # CA004-04, código do Perfil v0
        _e(
            "Emissão de documentos fiscais por optantes do Simples Nacional e MEI",
            "Disciplina a emissão de documentos com destaque do IBS e da CBS.",
        ),
        "nao_se_aplica",
        "exclusao",
        "emissao_simples_mei",
    ),
    (
        "fornecedor_do_simples_vai_a_camada2",  # CA004-04
        _e(
            "Crédito de CBS na compra de fornecedor optante pelo Simples Nacional",
            "O adquirente apropria o crédito.",
            temas=("fornecedores_simples",),
        ),
        None,
        None,
        None,
    ),
    (
        "exclusao_nao_vale_com_tema_classificado",
        _e("Combustíveis em contratos administrativos", "Trata do IBS.", temas=("compras_publicas",)),
        None,
        None,
        None,
    ),
    (
        "exclusao_nao_vale_com_palavra_de_tema_no_texto",
        _e("Seguros e split payment", "O split payment do IBS alcança seguros."),
        None,
        None,
        None,
    ),
    (
        "exclusao_so_no_tema_principal",  # D004-17: palavra no fim do texto não exclui
        _e(
            "Resolução CGIBS nº 50/2026 — apuração do IBS",
            "Disciplina a apuração do IBS. " + "x " * 600 + "Não se aplica a combustíveis.",
        ),
        None,
        None,
        None,
    ),
    (
        "salvaguarda_condicional_no_tema_principal",  # D004-17: termo da trilha impede a exclusão
        _e("Crédito presumido para combustíveis", "Disciplina o crédito presumido do IBS."),
        None,
        None,
        None,
    ),
    (
        "sem_termos_da_reforma",
        _e("Portaria nº 9/2026 — atendimento presencial no fim de ano", "Altera o horário das unidades."),
        "nao_se_aplica",
        "sem_termos_da_reforma",
        None,
    ),
    (
        "sigla_IS_em_caixa_alta_conta_como_reforma",
        _e("Portaria nº 10/2026", "Dispõe sobre o IS sobre bens prejudiciais."),
        None,
        None,
        None,
    ),
    (
        "palavra_is_minuscula_nao_conta",
        _e("Portaria nº 11/2026", "This is a test."),
        "nao_se_aplica",
        "sem_termos_da_reforma",
        None,
    ),
    (
        "tributo_classificado_impede_sem_termos",
        _e("Portaria nº 12/2026", "Dispõe sobre procedimentos.", tributos=("CBS",)),
        None,
        None,
        None,
    ),
    (
        "complementar_so_titulo_e_resumo",  # texto extraído de complementar não entra
        _e("Novidades da semana", "Zona Franca de Manaus", papel="complementar", ementa="Agenda de eventos."),
        "nao_se_aplica",
        "sem_termos_da_reforma",
        None,
    ),
]


@pytest.mark.parametrize(("entrada", "relevancia", "codigo", "detalhe"), [c[1:] for c in CASOS],
                         ids=[c[0] for c in CASOS])  # fmt: skip
def test_camada1(entrada, relevancia, codigo, detalhe):
    r = avaliar(entrada, perfil(), cfg())
    assert r.relevancia == relevancia
    if codigo is None:
        assert r.motivo is None and not r.decidiu
        return
    assert r.motivo.codigo == codigo
    assert r.motivo.regra.endswith("@relevancia-1")
    if codigo == "exclusao":
        assert r.motivo.detalhe == detalhe and r.motivo.rotulo == f"exclusao:{detalhe}"
        assert r.motivo.termo and r.motivo.trecho
    elif codigo == "trilha_zona_franca":
        assert detalhe in (r.motivo.detalhe, r.motivo.termo)


def test_reforco_registrado_quando_condicional_sozinho():
    r = avaliar(_e("Crédito presumido de CBS para transportador autônomo", "Regulamenta o crédito presumido."),
                perfil(), cfg())  # fmt: skip
    assert [m.codigo for m in r.reforcos] == ["reforco_zona_franca"]
    assert r.reforcos[0].termo == "crédito presumido"


def test_trecho_e_pagina_do_termo_da_trilha():
    paginas = ("Página um.", "Benefício nas Áreas de Livre Comércio.")
    r = avaliar(_e("Ato", "Primeira página sem nada.", paginas=paginas), perfil(), cfg())
    assert r.motivo.trecho == "Benefício nas Áreas de Livre Comércio."
    assert r.motivo.pagina == 2
