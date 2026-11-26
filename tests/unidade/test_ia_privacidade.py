import pytest

from painel.nucleo.ia.privacidade import GuardaPrivacidade, cnpj_valido, cpf_valido
from painel.nucleo.ia.tipos import PrivacidadeViolada

# Números fictícios com DV válido (o alfanumérico é o exemplo da Receita Federal).
CNPJ = "11.222.333/0001-81"
CNPJ_ALFA = "12.ABC.345/01DE-35"
CPF = "529.982.247-25"

guarda = GuardaPrivacidade()


def test_digitos_verificadores():
    assert cnpj_valido(CNPJ) and cnpj_valido("11222333000181")
    assert cnpj_valido(CNPJ_ALFA) and cnpj_valido("12ABC34501DE35")
    assert not cnpj_valido("11222333000182") and not cnpj_valido("00000000000000")
    assert cpf_valido(CPF) and cpf_valido("52998224725")
    assert not cpf_valido("52998224726") and not cpf_valido("11111111111")


@pytest.mark.parametrize(
    ("entrada", "esperado", "cnpj", "cpf"),
    [
        (f"Habilitada a empresa CNPJ {CNPJ}.", "Habilitada a empresa CNPJ [CNPJ].", 1, 0),
        ("CNPJ 11222333000181, regime especial", "CNPJ [CNPJ], regime especial", 1, 0),
        (f"inscrição {CNPJ_ALFA} e 12ABC34501DE35", "inscrição [CNPJ] e [CNPJ]", 2, 0),
        (f"CPF {CPF}; ou 52998224725", "CPF [CPF]; ou [CPF]", 0, 2),
        # máscara completa basta, mesmo com DV inválido (número fictício em ato público)
        ("CNPJ 99.999.999/9999-99", "CNPJ [CNPJ]", 1, 0),
    ],
)
def test_texto_de_norma_e_mascarado(entrada, esperado, cnpj, cpf):
    m = guarda.mascarar_norma(entrada)
    assert (m.texto, m.cnpj, m.cpf) == (esperado, cnpj, cpf)


@pytest.mark.parametrize(
    "texto",
    [
        "Processo SEI 12345.123456/2026-11",
        "código 11222333000182 sem DV válido",
        "NCM 2203.00.00 e cClassTrib 000001",
        "Lei Complementar nº 214, de 16 de janeiro de 2025",
        "chave 35260111222333000181550010000000011000000010",  # chave de acesso de NF-e (44 dígitos)
    ],
)
def test_numeros_que_nao_sao_documento_ficam(texto):
    m = guarda.mascarar_norma(texto)
    assert m.texto == texto and m.cnpj == m.cpf == 0


def test_contexto_com_documento_e_recusado_sem_repetir_o_valor():
    for valor in (CNPJ, "11222333000181", CNPJ_ALFA, CPF):
        with pytest.raises(PrivacidadeViolada) as erro:
            guarda.exigir_limpo("resumo", f"cliente principal {valor}")
        assert valor not in str(erro.value)
        assert "'resumo'" in str(erro.value)


def test_contexto_limpo_passa():
    guarda.exigir_limpo("temas", "split_payment, credito_presumido; 40% das compras do Simples")
