from datetime import date

import pytest

from painel.nucleo import texto as t

PUBLICACAO = date(2026, 11, 15)


# --- normalização e trechos --------------------------------------------------------------------


def test_normalizacao_junta_hifen_de_quebra_colapsa_espacos_e_unifica_aspas_e_tracos():
    bruto = "Prazo de  adequa-\nção — “Split   Payment”\t\n até ‘hoje’"
    assert t.normalizar_para_comparacao(bruto) == "prazo de adequação - \"split payment\" até 'hoje'"


def test_normalizacao_unifica_nfd_e_nfc():
    nfd = "Adequação"
    assert t.normalizar_para_comparacao(nfd) == t.normalizar_para_comparacao("adequação")


def test_contem_trecho_com_espacos_quebras_hifen_acentos_e_caixa_diferentes():
    texto = "Art. 2º O prazo de adequa-\nção dos sistemas\n\nserá de   SEIS meses."
    assert t.contem_trecho(texto, "prazo de adequação dos sistemas será de seis meses")
    assert t.contem_trecho(texto, "PRAZO DE ADEQUAÇÃO  DOS\nSISTEMAS")
    assert t.contem_trecho("ADEQUACAO", "adequacao")
    assert t.contem_trecho(texto.replace("ç", "ç"), "adequação dos sistemas")


def test_contem_trecho_recusa_trecho_ausente_e_trecho_curto_demais():
    texto = "Esta Resolução entra em vigor em 1º de janeiro de 2027."
    assert not t.contem_trecho(texto, "entra em vigor em 1º de fevereiro")
    assert not t.contem_trecho(texto, "vigor")  # menos de 8 caracteres
    assert not t.contem_trecho(texto, "   ")
    assert t.contem_trecho(texto, "vigor", minimo_caracteres=3)


def test_pagina_do_trecho_1_based():
    paginas = ["Capa da nota técnica", "Grupo UB - IBS/CBS", "Produção a partir de 01/02/2027"]
    assert t.pagina_do_trecho(paginas, "produção a partir de 01/02/2027") == 3
    assert t.pagina_do_trecho(paginas, "Capa da nota") == 1
    assert t.pagina_do_trecho(paginas, "trecho que não existe") is None
    assert t.pagina_do_trecho([], "qualquer trecho") is None


# --- datas absolutas ---------------------------------------------------------------------------


def test_vigencia_por_extenso_ca002_05():
    frase = "Esta Resolução entra em vigor em 1º de janeiro de 2027"
    [d] = t.datas_absolutas(frase)
    assert d.data == date(2027, 1, 1)
    assert d.literal == "1º de janeiro de 2027"
    assert frase[d.inicio : d.fim] == d.literal
    assert d.tipo == "absoluta" and d.padrao == "extenso" and d.expressao_relativa is None
    assert t.contem_trecho(frase, frase[: d.fim])


@pytest.mark.parametrize(
    ("trecho", "esperada"),
    [
        ("01 de março de 2027", date(2027, 3, 1)),
        ("1° de janeiro de 2027", date(2027, 1, 1)),
        ("1 de Março de 2027", date(2027, 3, 1)),
        ("31 DE DEZEMBRO DE 2026", date(2026, 12, 31)),
        ("15 de marco de 2027", date(2027, 3, 15)),
    ],
)
def test_formatos_por_extenso(trecho, esperada):
    assert [d.data for d in t.datas_absolutas(trecho)] == [esperada]


def test_datas_numericas_tipadas_da_nt_ca002_15():
    nt = "Ambiente de homologação a partir de 05/01/2027 e produção a partir de 01.02.2027."
    achadas = t.datas_absolutas(nt)
    assert [(d.data, d.padrao, d.literal) for d in achadas] == [
        (date(2027, 1, 5), "dd/mm/aaaa", "05/01/2027"),
        (date(2027, 2, 1), "dd.mm.aaaa", "01.02.2027"),
    ]


def test_data_invalida_e_ignorada_e_ordem_de_aparicao():
    texto = "Em 31/02/2027 nada; em 1º de abril de 2027 e 10/03/2027; 30 de fevereiro de 2027 também não."
    assert [d.data for d in t.datas_absolutas(texto)] == [date(2027, 4, 1), date(2027, 3, 10)]


def test_separadores_misturados_e_numeros_maiores_nao_sao_data():
    assert t.datas_absolutas("01/02.2027") == []
    assert t.datas_absolutas("processo 123/01/20271") == []


# --- data no trecho (CA002-07) -----------------------------------------------------------------


def test_data_no_trecho_recusa_data_que_nao_aparece():
    trecho = "a partir de 1º de janeiro de 2027"
    assert not t.data_no_trecho(date(2027, 3, 1), trecho)
    assert t.data_no_trecho(date(2027, 1, 1), trecho)
    assert t.data_no_trecho(date(2027, 1, 1), "vigência: 01.01.2027")
    assert not t.data_no_trecho(date(2027, 1, 1), "entra em vigor na data de sua publicação")


# --- datas relativas (D002-07) -----------------------------------------------------------------


@pytest.mark.parametrize(
    "frase",
    ["Esta Lei entra em vigor na data de sua publicação.", "Produz efeitos a partir da data de sua publicação."],
)
def test_na_data_de_sua_publicacao_usa_publicado_em(frase):
    [d] = t.datas_relativas(frase, publicado_em=PUBLICACAO)
    assert d.data == PUBLICACAO
    assert d.tipo == "relativa" and d.padrao == "na_data_da_publicacao"
    assert d.expressao_relativa == d.literal == frase[d.inicio : d.fim]


@pytest.mark.parametrize(
    ("frase", "esperada"),
    [
        ("Entra em vigor 90 dias após a sua publicação.", date(2027, 2, 13)),
        ("Entra em vigor 30 dias após a data de sua publicação.", date(2026, 12, 15)),
        ("Entra em vigor 90 (noventa) dias após a sua publicação.", date(2027, 2, 13)),
        ("Entra em vigor após decorridos 45 dias de sua publicação oficial.", date(2026, 12, 30)),
    ],
)
def test_n_dias_apos_a_publicacao(frase, esperada):
    [d] = t.datas_relativas(frase, publicado_em=PUBLICACAO)
    assert d.data == esperada and d.padrao == "dias_apos_publicacao"


@pytest.mark.parametrize(
    ("frase", "esperada"),
    [
        ("Vigora no primeiro dia do quarto mês subsequente ao de sua publicação.", date(2027, 3, 1)),
        ("Vigora no primeiro dia do 4º mês subsequente ao de sua publicação.", date(2027, 3, 1)),
        ("Vigora no primeiro dia do primeiro mês subsequente ao de sua publicação.", date(2026, 12, 1)),
        ("Vigora no primeiro dia do décimo segundo mês subsequente ao de sua publicação.", date(2027, 11, 1)),
        ("Vigora no primeiro dia do Décimo mês subsequente ao de sua publicação.", date(2027, 9, 1)),
    ],
)
def test_primeiro_dia_do_mes_subsequente(frase, esperada):
    [d] = t.datas_relativas(frase, publicado_em=PUBLICACAO)
    assert d.data == esperada and d.padrao == "primeiro_dia_mes_subsequente"


def test_varias_expressoes_na_ordem_de_aparicao():
    texto = (
        "Art. 10. Esta Lei entra em vigor na data de sua publicação, produzindo efeitos: "
        "I - quanto ao art. 2º, 90 dias após a sua publicação; "
        "II - quanto ao art. 3º, no primeiro dia do quarto mês subsequente ao de sua publicação."
    )
    assert [d.data for d in t.datas_relativas(texto, publicado_em=PUBLICACAO)] == [
        PUBLICACAO,
        date(2027, 2, 13),
        date(2027, 3, 1),
    ]


@pytest.mark.parametrize(
    "frase",
    [
        "Entra em vigor noventa dias após a sua publicação.",  # número por extenso: revisão humana
        "Entra em vigor 90 dias após a publicação do regulamento.",  # outro ato
        "Vigora no primeiro dia do 13º mês subsequente ao de sua publicação.",
        "Entra em vigor em 1º de janeiro de 2027.",  # absoluta, não relativa
    ],
)
def test_padroes_fora_da_lista_fechada_nao_sao_calculados(frase):
    assert t.datas_relativas(frase, publicado_em=PUBLICACAO) == []


def test_sem_data_de_publicacao_nao_calcula():
    assert t.datas_relativas("Esta Lei entra em vigor na data de sua publicação.", publicado_em=None) == []


def test_versao():
    assert t.VERSAO == "texto-1"
