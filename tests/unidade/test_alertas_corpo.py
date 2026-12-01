"""Corpo dos alertas: autoescape, sem atributo style (CSP) e guarda de privacidade (CA009-06)."""

from __future__ import annotations

import random

import pytest

from painel.alertas import corpo as c
from tests.apoio.gerar_cnpj import cnpj_numerico


def test_html_escapado_e_sem_style():
    d = c.Dados(titulo='<script>alert(1)</script> & "x"', campos=(("Fonte", "<b>CGIBS</b>"),), link="/itens/1")
    r = c.renderizar(d)
    assert "<script>" not in r.html and "&lt;script&gt;" in r.html and "&lt;b&gt;CGIBS" in r.html
    assert "style=" not in r.html.lower()
    assert '<script>alert(1)</script> & "x"' in r.texto  # o texto puro não é escapado


def test_cnpj_bloqueia_o_alerta():
    valor = cnpj_numerico(random.Random(9))  # noqa: S311 (dado de teste)
    with pytest.raises(c.AlertaBloqueado) as erro:
        c.renderizar(c.Dados(titulo="Fornecedor", campos=(("CNPJ", valor),)))
    assert "CNPJ" in str(erro.value) and valor not in str(erro.value)  # a mensagem não repete o valor
