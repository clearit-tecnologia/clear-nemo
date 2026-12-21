"""Camada 1 por tabela de casos: lei da reforma → trilha Zona Franca → exclusão (com salvaguarda) → sem termos da
reforma.

CA004-01 a 04; D004-03, D004-05, D004-17 e D004-18 (PRESUMIDO(fis-d004-trilha-com-termo), 20/12/2026).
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
        "fonte_da_trilha_com_termo_da_trilha",  # CA004-02 (redação de 20/12/2026)
        _e(
            "Resolução CAS nº 912/2026 — projetos industriais na Zona Franca de Manaus",
            "Aprova projeto industrial.",
            trilha="zona_franca",
            fonte_codigo="suframa-resolucoes-cas",
        ),
        "alta",
        "trilha_zona_franca",
        "fonte:suframa-resolucoes-cas",
    ),
    (
        "fonte_da_trilha_sem_termo_nao_e_alta",  # D004-18: a fonte sozinha não basta
        _e(
            "Resolução CAS nº 912/2026",
            "Aprova projeto industrial.",
            trilha="zona_franca",
            fonte_codigo="suframa-resolucoes-cas",
        ),
        "nao_se_aplica",
        "sem_termos_da_reforma",
        None,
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
        "fonte_da_trilha_so_com_o_nome_do_orgao",  # D004-18: "Suframa" na notícia da própria Suframa não basta
        _e(
            "Suframa abriga ave símbolo do lavrado",
            "A Superintendência da Zona Franca de Manaus (Suframa) recebeu a exposição em sua sede.",
            trilha="zona_franca",
            fonte_codigo="suframa-noticias",
        ),
        "nao_se_aplica",
        "sem_termos_da_reforma",
        None,
    ),
    (
        "fonte_da_trilha_sem_termo_com_tributo_vai_a_camada2",
        _e(
            "Sefaz-AM atualiza o atendimento",
            "Novos canais de atendimento.",
            trilha="zona_franca",
            fonte_codigo="sefaz-am-noticias",
            tributos=("CBS",),
        ),
        None,
        None,
        None,
    ),
    (
        "fonte_da_trilha_termo_so_depois_do_tema_principal",  # mesmo recorte da exclusão (D004-17)
        _e(
            "Suframa — agenda",
            "Agenda da semana. " + "x " * 600 + "Zona Franca de Manaus e IBS.",
            trilha="zona_franca",
            fonte_codigo="suframa-noticias",
        ),
        None,  # sem termo no tema principal: segue; o IBS no fim do texto leva à camada 2
        None,
        None,
    ),
    (
        "lei_da_reforma",  # LC 214 compilada: motivo próprio, não a trilha
        _e(
            "Texto compilado — lei-complementar:214/2025",
            "LEI COMPLEMENTAR Nº 214, DE 16 DE JANEIRO DE 2025. Institui o IBS e a CBS.",
            trilha="zona_franca",
            fonte_codigo="planalto-lc214",
        ),
        "alta",
        "lei_da_reforma",
        "fonte:planalto-lc214",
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
    assert r.motivo.regra.endswith("@relevancia-2")
    if codigo == "lei_da_reforma":
        assert r.motivo.detalhe == detalhe and r.motivo.regra.startswith("lei_da_reforma_fonte@")
    elif codigo == "exclusao":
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


# ---- fonte da trilha com termo (D004-18, PRESUMIDO(fis-d004-trilha-com-termo)) --------------------------------------


def _trilha(titulo: str, texto: str = "", **kw) -> EntradaCamada1:
    return _e(titulo, texto, **({"trilha": "zona_franca", "fonte_codigo": "sefaz-am-noticias"} | kw))


@pytest.mark.parametrize(
    ("titulo", "texto", "termo"),
    [
        ("Sefaz-AM e a ZFM no novo modelo", "", "ZFM"),
        ("Sefaz-AM orienta contribuintes", "O IBS será apurado pelo Comitê Gestor.", "IBS"),
        ("Sefaz-AM e o crédito presumido", "Texto sem outros termos.", "crédito presumido"),  # D004-03: conta
        ("Sefaz-AM publica nota", "Trata da LC 214 e dos regulamentos.", "LC 214"),
        ("Sefaz-AM publica nota", "Dispõe sobre o IS sobre bens prejudiciais.", "IS"),  # sigla em caixa alta
    ],
)
def test_fonte_da_trilha_com_termo_e_alta_com_termo_e_trecho(titulo, texto, termo):
    r = avaliar(_trilha(titulo, texto), perfil(), cfg())
    assert (r.relevancia, r.motivo.codigo) == ("alta", "trilha_zona_franca")
    assert r.motivo.detalhe == "fonte:sefaz-am-noticias"
    assert r.motivo.termo == termo
    assert r.motivo.regra == "trilha_zona_franca_fonte@relevancia-2"
    assert r.motivo.trecho


def test_nome_do_orgao_nao_conta_mas_zfm_fora_do_nome_conta():
    so_nome = _trilha("Superintendência da Zona Franca de Manaus divulga agenda", "Suframa recebe visitantes.")
    assert avaliar(so_nome, perfil(), cfg()).relevancia == "nao_se_aplica"
    com_zfm = _trilha("Suframa: novos projetos para a Zona Franca de Manaus", "Suframa recebe visitantes.")
    r = avaliar(com_zfm, perfil(), cfg())
    assert (r.relevancia, r.motivo.termo) == ("alta", "Zona Franca de Manaus")


def test_suframa_em_fonte_geral_continua_disparando_a_trilha():
    r = avaliar(_e("Portaria conjunta com a Suframa", "Trata da CBS."), perfil(), cfg())
    assert (r.relevancia, r.motivo.codigo, r.motivo.termo) == ("alta", "trilha_zona_franca", "Suframa")


def test_salvaguarda_fonte_da_trilha_sem_termo_nao_e_excluida():
    """Em fonte da trilha, até o nome do órgão no tema principal impede a exclusão (D004-17)."""
    combustiveis = "Disciplina o regime específico de combustíveis."
    com_orgao = _trilha("Suframa — regime específico de combustíveis", combustiveis, tributos=("IBS",))
    r = avaliar(com_orgao, perfil(), cfg())
    assert r.relevancia is None and not r.decidiu  # camada 2, não exclusão
    sem_orgao = _trilha("Regime específico de combustíveis", combustiveis, tributos=("IBS",))
    r = avaliar(sem_orgao, perfil(), cfg())
    assert (r.relevancia, r.motivo.codigo) == ("nao_se_aplica", "exclusao")


def test_fonte_da_trilha_sem_termo_guarda_o_reforco():
    r = avaliar(_trilha("Sefaz-AM — agenda", "Agenda. " + "x " * 600 + "Fala sobre crédito presumido.",
                        tributos=("CBS",)), perfil(), cfg())  # fmt: skip
    assert r.relevancia is None and [m.codigo for m in r.reforcos] == ["reforco_zona_franca"]
