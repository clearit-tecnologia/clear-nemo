"""CNPJ numérico e alfanumérico (003-T03, ADR-27; parte do CA003-09) e gerador de fixtures."""

import pytest

from painel.nucleo.ia.privacidade import GuardaPrivacidade, cnpj_valido
from painel.referencia import cnpj
from tests.apoio import gerar_cnpj


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [
        # exemplos oficiais da Receita Federal (numérico tradicional e alfanumérico da nota técnica)
        ("11.222.333/0001-81", True),
        ("11222333000181", True),
        ("12.ABC.345/01DE-35", True),
        ("12ABC34501DE35", True),
        ("12abc34501de35", True),  # minúsculas são normalizadas
        ("  12.ABC.345/01DE-35 ", True),
        # DV errado
        ("11.222.333/0001-82", False),
        ("12ABC34501DE36", False),
        ("12ABC34501DE53", False),
        # todos iguais
        ("00000000000000", False),
        ("11111111111111", False),
        ("00.000.000/0000-00", False),
        # formato
        ("1122233300018", False),  # 13 posições (zero à esquerda perdido)
        ("112223330001810", False),
        ("12ABC34501DEAB", False),  # DV com letra
        ("12ABC34501DÉ35", False),
        ("", False),
        ("11 222 333 0001 81", False),  # espaço interno não é máscara
    ],
)
def test_validacao(valor, esperado):
    assert cnpj.valido(valor) is esperado


def test_normalizar_e_formatar():
    assert cnpj.normalizar(" 12.abc.345/01de-35 ") == "12ABC34501DE35"
    assert cnpj.formatar("12ABC34501DE35") == "12.ABC.345/01DE-35"
    assert cnpj.formatar("11222333000181") == "11.222.333/0001-81"
    with pytest.raises(ValueError):
        cnpj.formatar("123")


def test_digitos_verificadores():
    assert cnpj.digitos_verificadores("112223330001") == "81"
    assert cnpj.digitos_verificadores("12ABC34501DE") == "35"
    with pytest.raises(ValueError):
        cnpj.digitos_verificadores("12abc34501de")


def test_guarda_usa_o_mesmo_modulo():
    for valor in ("11.222.333/0001-81", "12ABC34501DE35", "11222333000182"):
        assert cnpj_valido(valor) is cnpj.valido(valor)


def test_guarda_barra_os_dois_formatos_gerados():
    guarda = GuardaPrivacidade()
    gerados = gerar_cnpj.gerar(9, semente=99)
    assert any(not c.isdigit() for c in gerados) and any(c.isdigit() for c in gerados)
    for valor in gerados:
        for forma in (valor, cnpj.formatar(valor)):
            assert guarda.encontrar(f"cliente {forma} na lista") == ["cnpj"], forma


def test_gerador_deterministico_e_valido():
    a = gerar_cnpj.gerar(30, semente=7)
    assert a == gerar_cnpj.gerar(30, semente=7)
    assert a != gerar_cnpj.gerar(30, semente=8)
    assert len(set(a)) == 30 and all(cnpj.valido(c) for c in a)
    assert sum(1 for c in a if not c.isdigit()) == 10  # um em cada três é alfanumérico
    assert not cnpj.valido(gerar_cnpj.dv_errado(a[0]))
