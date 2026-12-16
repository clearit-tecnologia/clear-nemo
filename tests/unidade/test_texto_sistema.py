"""Utilitário do CA008-11: texto do sistema sem o literal da fonte (ADR-95 do plano 008)."""

from __future__ import annotations

import pytest

from tests.apoio.texto_sistema import texto_do_sistema, texto_do_sistema_json


@pytest.mark.parametrize(
    "html",
    [
        '<p>Norma: <span class="trecho-fonte trecho-fonte--titulo">Multa de R$ 500,00</span></p>',
        '<p><q class="trecho-fonte">Teto de R$ 2.000,00.</q> fim</p>',
        '<blockquote class="trecho-fonte"><p>Valor de <b>R$ 10,00</b></p></blockquote>',
        '<figure class="trecho-fonte"><figcaption>R$ 1</figcaption><img alt="R$ 2"></figure>',
        '<span class="trecho-fonte"><span>R$ <span>aninhado</span></span> R$ 3</span>',
        "<p>Sem marcação nenhuma.<br>Linha 2</p><script>var x = 'R$';</script>",
    ],
)
def test_literal_da_fonte_fica_de_fora(html):
    assert "R$" not in texto_do_sistema(html)


@pytest.mark.parametrize(
    "html",
    [
        "<p>Ganho de R$ 120 mil</p>",
        '<p><q class="trecho-fonte">literal</q> e depois R$ 5</p>',  # texto depois do literal volta a contar
        '<button aria-label="Pagar R$ 5">x</button>',
        '<img alt="R$ 2">',
        "<ul><li>um<li>R$ dois</ul>",  # <li> sem fechamento
    ],
)
def test_texto_do_sistema_com_rs_e_detectado(html):
    assert "R$" in texto_do_sistema(html)


def test_json_ignora_so_os_campos_literais():
    dados = {"titulo": "R$ 1", "trechos": ["R$ 2"], "url_fonte": "https://x/R$", "razoes": ["Prazo em 3 dias"]}
    assert "R$" not in texto_do_sistema_json(dados)
    assert "R$" in texto_do_sistema_json({**dados, "motivo_texto": "Ganho de R$ 10"})
    assert "R$" in texto_do_sistema_json({"frases": [{"texto": "R$ 10", "trechos": []}]})
