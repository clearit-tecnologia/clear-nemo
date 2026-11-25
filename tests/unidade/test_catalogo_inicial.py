from pathlib import Path

from painel.coleta import catalogo

CAMINHO = Path(__file__).resolve().parents[2] / "config" / "fontes.yaml"


def test_catalogo_inicial_valido_e_todo_inativo():
    cat, efetivos = catalogo.carregar(CAMINHO)
    assert len(cat.fontes) >= 15
    assert all(not f.ativa for f in cat.fontes), "nenhuma fonte ativa antes da validação (D001-02)"
    papeis = {f.codigo: f.papel for f in cat.fontes}
    assert papeis["contabeis-rss"] == "complementar" and papeis["camara-proposicoes"] == "complementar"
    assert papeis["dou-inlabs"] == "oficial"
    assert efetivos["cgibs-resolucoes"]["minimo_caracteres"] == 200
