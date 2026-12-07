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


# Colisão real (suíte de integração intermitente): a varredura tolerante lia "itens/cee40682-8" como CNPJ alfanumérico.
ID_QUE_COLIDE = "cee40682-8b4e-4bc4-b8ed-faaab22b2e72"


def test_id_tecnico_no_link_nao_bloqueia_o_alerta():
    from painel.nucleo.ia.privacidade import GuardaPrivacidade

    assert GuardaPrivacidade().encontrar(f"/itens/{ID_QUE_COLIDE}") == ["cnpj"]  # a colisão existe na guarda
    for rota in ("itens", "acoes", "revisao/diagnosticos"):
        link = f"https://painel.exemplo.invalid/{rota}/{ID_QUE_COLIDE}"
        r = c.renderizar(c.Dados(titulo="Resumo", link=link, secoes=(c.Secao("S", itens=(c.ItemCorpo("x", link),)),)))
        assert link in r.texto and link in r.html  # o link continua no corpo, intacto
        c.conferir(r.texto)  # a releitura na entrega também passa
        c.conferir(r.html)


def test_cnpj_real_continua_bloqueado_mesmo_ao_lado_de_link():
    valor = cnpj_numerico(random.Random(9))  # noqa: S311 (dado de teste)
    for texto in (f"/itens/{ID_QUE_COLIDE} {valor}", f"/itens/{valor}", f"/acoes/{valor}"):
        with pytest.raises(c.AlertaBloqueado):
            c.conferir(texto)


def test_blocos_sao_o_caminho_de_volta_do_html():
    d = c.Dados(
        titulo="<script>x</script> Título",
        introducao="Introdução",
        campos=(("Fonte", "CGIBS"),),
        link="/itens/1",
        link_rotulo="Abrir o item",
        secoes=(
            c.Secao("Itens", ("Uma linha",), (c.ItemCorpo("Com link", "/itens/2", "vigência 06/01/2027"),
                                              c.ItemCorpo("Sem link"), c.ItemCorpo("Perigoso", "javascript:alert(1)"))),
        ),
    )  # fmt: skip
    b = c.blocos(c.renderizar(d).html)
    assert b["titulo"] == "<script>x</script> Título"  # texto puro (o front escapa ao exibir)
    assert b["paragrafos"] == ["Introdução"] and b["campos"] == [{"rotulo": "Fonte", "valor": "CGIBS"}]
    assert b["link"] == {"rotulo": "Abrir o item", "href": "/itens/1"} and b["rodape"] == c.RODAPE
    assert b["secoes"] == [
        {
            "titulo": "Itens",
            "paragrafos": ["Uma linha"],
            "itens": [
                {"texto": "Com link", "href": "/itens/2", "detalhe": "vigência 06/01/2027"},
                {"texto": "Sem link", "href": None, "detalhe": None},
                {"texto": "Perigoso", "href": None, "detalhe": None},
            ],
        }
    ]
    assert c.blocos("") is None and c.blocos(None) is None


@pytest.mark.parametrize(
    ("href", "esperado"),
    [("/itens/1", "/itens/1"), ("https://www.gov.br/x", "https://www.gov.br/x"), ("//mal.example/x", None),
     ("javascript:alert(1)", None), ("http://x.invalid", None), ("/a\\b", None), ("data:text/html,x", None),
     (None, None)],
)  # fmt: skip
def test_href_seguro(href, esperado):
    assert c.href_seguro(href) == esperado
