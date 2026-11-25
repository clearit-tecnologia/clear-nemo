from painel.coleta.termos import Termos

T = Termos(["LC 214/2025", "LC 227/2026", "IBS", "CBS", "reforma tributária"])


def test_palavra_inteira():
    assert T.encontrados("Institui a CBS e o IBS") == ["IBS", "CBS"]
    assert not T.casa("Altera o código CBSX e o IBSN")
    assert not T.casa("sobre o cbs123")


def test_acento_e_caixa():
    assert T.casa("REFORMA TRIBUTARIA do consumo")
    assert T.casa("Reforma   Tributária")
    assert T.casa("regulamenta a lc 214/2025")
    assert not T.casa("LC 214/20251")
