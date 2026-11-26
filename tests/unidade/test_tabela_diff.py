import pytest

from painel.classificacao import tabela_diff as td

V1 = "CST;cClassTrib;Descrição\n000;000001;Tributação integral\n200;200001;Redução de 60%\n".encode()
V2 = (
    "CST;cClassTrib;Descrição\n000;000001;Tributação integral\n200;200001;Redução de 60% (art. 138)\n"
    "410;410001;Imunidade\n".encode()
)


def test_incluido_e_alterado_com_valor_anterior_e_novo():  # CA002-16
    chave, a = td.ler_csv(V1)
    _, n = td.ler_csv(V2)
    assert chave == "cClassTrib"
    entradas = td.comparar(a, n, chave)
    assert entradas == [
        td.Entrada("410001", "incluido"),
        td.Entrada("200001", "alterado", "Descrição", "Redução de 60%", "Redução de 60% (art. 138)"),
    ]


def test_removido_e_codigo_repetido():
    _, a = td.ler_csv(V2)
    _, n = td.ler_csv(V1)
    assert td.Entrada("410001", "removido") in td.comparar(a, n, "cClassTrib")
    with pytest.raises(td.TabelaIlegivel):
        td.ler_csv(b"cClassTrib;x\n1;a\n1;b\n")
