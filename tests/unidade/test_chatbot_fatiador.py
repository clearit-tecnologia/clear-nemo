"""Fatiador e embeddings `fixo` do chatbot (spec 007; plano 007 §5.2)."""

from __future__ import annotations

import math

import pytest

from painel import chatbot
from painel.chatbot import embeddings, fatiador
from painel.nucleo.config import ConfiguracaoInvalida

CFG = chatbot.carregar()


def test_texto_curto_vira_um_trecho_com_pagina():
    fatias = fatiador.fatiar(["Primeira frase.  Segunda\nfrase."], CFG.fatiador)
    assert [(f.pagina, f.ordem, f.texto) for f in fatias] == [(1, 0, "Primeira frase. Segunda frase.")]
    assert len(fatias[0].sha256) == 64 and fatias[0].tokens_aprox >= 1


def test_cortes_estruturais_geram_rotulo_e_paginas():
    paginas = ["Preâmbulo da norma.\nArt. 1º Fica instituído o regime.\nArt. 2 Esta norma entra em vigor.", "Anexo."]
    fatias = fatiador.fatiar(paginas, CFG.fatiador)
    assert [(f.pagina, f.rotulo) for f in fatias] == [(1, None), (1, "Art. 1"), (1, "Art. 2"), (2, None)]
    assert [f.ordem for f in fatias] == [0, 1, 2, 3]


def test_texto_longo_respeita_maximo_e_sobreposicao():
    frase = "O fornecedor apropria o crédito somente após o recolhimento segregado do tributo. "
    fatias = fatiador.fatiar([frase * 80], CFG.fatiador)
    assert len(fatias) > 1
    assert all(f.tokens_aprox <= CFG.fatiador.maximo_tokens for f in fatias)
    # determinístico
    assert fatias == fatiador.fatiar([frase * 80], CFG.fatiador)


def test_primeira_frase():
    assert fatiador.primeira_frase("Disciplina o split payment. O fornecedor...") == "Disciplina o split payment."
    assert fatiador.primeira_frase("sem ponto final") == "sem ponto final"


def test_embedding_fixo_deterministico_e_normalizado():
    e = embeddings.EmbedderFixo()
    v = e.vetor(["split", "payment", "ibs"])
    assert len(v) == embeddings.DIMENSAO == 1024
    assert math.isclose(math.sqrt(sum(x * x for x in v)), 1.0, rel_tol=1e-9)
    assert v == e.vetor(["ibs", "payment", "split", "split"])  # ordem e repetição não mudam
    assert e.vetor([]) == [0.0] * 1024
    w = e.vetor(["split", "payment"])
    assert sum(a * b for a, b in zip(v, w, strict=True)) > 0.5  # sobreposição → cosseno alto


def test_escolha_do_embedder():
    assert isinstance(embeddings.carregar("fixo"), embeddings.EmbedderFixo)
    assert embeddings.carregar("nenhum") is None
    with pytest.raises(ConfiguracaoInvalida):
        embeddings.carregar("local")
    assert embeddings.literal([0.5, -1.0]) == "[0.5,-1]"
