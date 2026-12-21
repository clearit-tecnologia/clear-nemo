import pytest

from painel.coleta import chaves

CASOS = [
    ("Resolução CGIBS nº 5/2026", "resolucao-cgibs:5/2026"),
    ("RESOLUÇÃO CGIBS Nº 5, DE 12 DE MARÇO DE 2026", "resolucao-cgibs:5/2026"),
    ("Resolução CGIBS n° 05, de 12/03/2026 — dispõe sobre o regulamento", "resolucao-cgibs:5/2026"),
    ("CGIBS publica a Resolução CGIBS nº 5/2026 sobre o cadastro", "resolucao-cgibs:5/2026"),
    ("Ato Conjunto RFB/CGIBS nº 1/2026", "ato-conjunto-rfb-cgibs:1/2026"),
    ("ATO CONJUNTO RFB/CGIBS Nº 1, DE 2 DE JANEIRO DE 2026", "ato-conjunto-rfb-cgibs:1/2026"),
    ("Ato Técnico Conjunto CGIBS/RFB nº 3/2026", "ato-tecnico-conjunto-cgibs-rfb:3/2026"),
    ("Instrução Normativa RFB nº 2.229, de 15 de outubro de 2024", "instrucao-normativa-rfb:2229/2024"),
    ("Lei Complementar nº 214, de 16 de janeiro de 2025", "lei-complementar:214/2025"),
    ("LEI COMPLEMENTAR Nº 227, DE 8 DE JANEIRO DE 2026", "lei-complementar:227/2026"),
    ("Alterações da LC 214/2025 na Zona Franca", "lei-complementar:214/2025"),
    ("Decreto nº 12.345, de 1º de julho de 2026", "decreto:12345/2026"),
    # tipos das listas de legislação da Suframa (22/12/2026): o "Lei" de "Decreto-Lei" não é uma lei
    ("Decreto-Lei nº 288/1967", "decreto-lei:288/1967"),
    ("Regulamenta o Decreto-lei nº 288, de 28 de fevereiro de 1967", "decreto-lei:288/1967"),
    ("Emenda Constitucional nº 83/2014", "emenda-constitucional:83/2014"),
    # títulos do site do CGIBS (20/12/2026): "N" sem º, órgão sem barra e órgão com hífen
    ("RESOLUÇÃO CGIBS N 12, DE 17 DE JULHO DE 2026 - Diretrizes", "resolucao-cgibs:12/2026"),
    ("ATO CONJUNTO RFB CGIBS Nº 1, DE 22 DE DEZEMBRO DE 2025", "ato-conjunto-rfb-cgibs:1/2025"),
    (
        "ATO TÉCNICO CONJUNTO RFB/SUFIS/CGIBS/DIRETORIA-EXECUTIVA Nº 13, DE 30 DE NOVEMBRO DE 2026",
        "ato-tecnico-conjunto-rfb-sufis-cgibs-diretoria-executiva:13/2026",
    ),
]

NAO_PODEM_CASAR = [
    "Projeto de Lei Complementar nº 108/2024",
    "PLP 108/2024 avança no Senado",
    "CGIBS publica resolução sobre o cadastro",  # sem número
    "Resolução nº 5/2026",  # sem órgão: não dá para saber de quem é
    "Resolução CGIBS nº 5",  # sem ano
    "RESOLUÇÃO DO CGIBS Nº 5, DE 1 DE MARÇO DE 2026",  # preposição não é órgão
    "Resolucao CGIBS n 24 2026",  # nome de arquivo: sem "de <data>" nem "/ano"
    "Proposta de Emenda Constitucional nº 45/2019",
]


@pytest.mark.parametrize(("titulo", "esperada"), CASOS)
def test_titulos_reais(titulo, esperada):
    assert chaves.chave_ato(titulo) == esperada


@pytest.mark.parametrize("titulo", NAO_PODEM_CASAR)
def test_sem_chave_quando_ha_duvida(titulo):
    assert chaves.chave_ato(titulo) is None


def test_orgaos_e_anos_diferentes_nao_casam():
    a = chaves.chave_ato("Resolução CGIBS nº 5/2026")
    assert a != chaves.chave_ato("Resolução CGSN nº 5/2026")
    assert a != chaves.chave_ato("Resolução CGIBS nº 5/2025")
    assert a != chaves.chave_ato("Resolução CGIBS nº 6/2026")


def test_orgao_com_e_sem_barra_dao_a_mesma_chave():
    assert chaves.chave_ato("ATO CONJUNTO RFB CGIBS Nº 4, DE 30 DE JULHO DE 2026") == chaves.chave_ato(
        "Ato Conjunto RFB/CGIBS nº 4/2026"
    )


def test_nota_tecnica_inclui_versao_e_portal():
    assert chaves.chave_nota_tecnica("NT 2025.002 v1.30", "nfe") == "nt-nfe:2025.002:v1.30"
    assert chaves.chave_nota_tecnica("Nota Técnica 2025.002 - Versão 1.31", "nfe") == "nt-nfe:2025.002:v1.31"
    assert chaves.chave_nota_tecnica("Nota Técnica 2025.002", "nfse") == "nt-nfse:2025.002"
    assert chaves.chave_nota_tecnica("Notícias do portal", "nfe") is None


def test_regra_desconhecida():
    with pytest.raises(ValueError):
        chaves.aplicar_regra("inexistente", "x")
    assert chaves.aplicar_regra(None, "Resolução CGIBS nº 5/2026") is None


def test_nota_tecnica_com_travessao_antes_da_versao():
    assert chaves.chave_nota_tecnica("Nota Técnica 2025.002 — v1.30", "nfe") == "nt-nfe:2025.002:v1.30"


@pytest.mark.parametrize(
    ("titulo", "esperada"),
    [
        ("Nota Técnica 2025.002.v.1.00 - Publicada em 28/03/2025", "nt-nfe:2025.002:v1.00"),
        ("Nota Técnica 2025.002 v.1.40 - Publicada em 20/05/2026", "nt-nfe:2025.002:v1.40"),
        ("Nota Técnica 2025.002 v.1.52 - Publicada em 01/12/2026", "nt-nfe:2025.002:v1.52"),
    ],
)
def test_titulos_reais_do_portal_da_nfe(titulo, esperada):
    import re

    chave = chaves.aplicar_regra("nota_tecnica_nfe", titulo)
    assert chave == esperada
    assert re.search(r":v[0-9]+(\.[0-9]+)*$", chave)  # agrupamento da migração 0031
    assert chaves.partes_nota_tecnica(titulo) == ("2025.002", esperada.rsplit(":v", 1)[1])
