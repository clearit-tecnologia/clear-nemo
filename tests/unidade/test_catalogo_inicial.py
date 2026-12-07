from pathlib import Path

from painel.coleta import catalogo

CAMINHO = Path(__file__).resolve().parents[2] / "config" / "fontes.yaml"


def test_catalogo_inicial_valido_e_toda_ativa_validada():
    cat, efetivos = catalogo.carregar(CAMINHO)
    assert len(cat.fontes) >= 26
    # D001-02: fonte só é ativada depois da validação real, registrada em `validada_em` (T32, 01/12)
    sem_validacao = [f.codigo for f in cat.fontes if f.ativa and f.validada_em is None]
    assert not sem_validacao, f"fontes ativas sem validada_em: {sem_validacao}"
    papeis = {f.codigo: f.papel for f in cat.fontes}
    assert papeis["contabeis-rss"] == "complementar" and papeis["camara-proposicoes"] == "complementar"
    assert papeis["dou-inlabs"] == "oficial"
    assert efetivos["cgibs-resolucoes"]["minimo_caracteres"] == 200
