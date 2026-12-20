"""Decodificação de HTML sem deixar o bs4/chardet adivinhar (bug do portal da NF-e, 20/12/2026)."""

import codecs

from painel.coleta import chaves
from painel.coleta import normalizacao as n

# Caso real: UTF-8 sem charset no Content-Type nem <meta>; o bs4 lia como ISO-8859-2 ("TĂŠcnica").
PAGINA_NFE = (
    b"<html><head><title>Notas T\xc3\xa9cnicas</title></head><body><div id='conteudoDinamico'>"
    b"<a href='exibirArquivo.aspx?conteudo=x'>Nota T\xc3\xa9cnica 2025.002 v.1.40 - Publicada em 20/05/2026</a>"
    b"</div></body></html>"
)


def _titulo(html: bytes, content_type: str | None = None) -> str:
    return n.html_para_soup(html, content_type).select_one("a").get_text(" ")


def test_utf8_sem_charset_em_lugar_nenhum():
    assert "Notas Técnicas" in n.decodificar_html(PAGINA_NFE)
    assert "Nota Técnica 2025.002" in n.decodificar_html(PAGINA_NFE, "text/html")
    titulo = _titulo(PAGINA_NFE, "text/html")
    assert titulo == "Nota Técnica 2025.002 v.1.40 - Publicada em 20/05/2026"
    assert chaves.aplicar_regra("nota_tecnica_nfe", titulo) == "nt-nfe:2025.002:v1.40"


def test_charset_do_cabecalho_prevalece_sobre_utf8():
    html = "<html><body><a href='#'>Nota Técnica — ação</a></body></html>".encode("cp1252")
    assert _titulo(html, "text/html; charset=windows-1252") == "Nota Técnica — ação"
    assert _titulo(html, 'text/html; charset="ISO-8859-1"') == "Nota Técnica — ação"  # lido como cp1252


def test_meta_latin1_declarado_no_documento():
    metas = (b'<meta charset="iso-8859-1">', b'<meta http-equiv="Content-Type" content="text/html; charset=latin1">')
    for meta in metas:
        html = b"<html><head>" + meta + b"</head><body><a href='#'>Nota T\xe9cnica \x96 a\xe7\xe3o</a></body></html>"
        assert _titulo(html, "text/html") == "Nota Técnica – ação"


def test_bom_utf8_e_utf16():
    corpo = "<html><body><a href='#'>Nota Técnica 2025.002</a></body></html>"
    assert _titulo(codecs.BOM_UTF8 + corpo.encode()) == "Nota Técnica 2025.002"
    assert n.decodificar_html(codecs.BOM_UTF8 + corpo.encode()).startswith("<html>")  # BOM não vaza no texto
    assert _titulo(corpo.encode("utf-16")) == "Nota Técnica 2025.002"
    # BOM é inequívoco: vence um charset de cabeçalho errado
    assert _titulo(codecs.BOM_UTF8 + corpo.encode(), "text/html; charset=iso-8859-1") == "Nota Técnica 2025.002"


def test_declaracao_mentirosa_ou_desconhecida_e_ignorada():
    # cabeçalho diz UTF-8, mas os bytes são cp1252: não decodifica estrito, segue a ordem
    html = b"<html><body><a href='#'>Nota T\xe9cnica</a></body></html>"
    assert _titulo(html, "text/html; charset=utf-8") == "Nota Técnica"
    assert _titulo(PAGINA_NFE, "text/html; charset=x-inexistente") == (
        "Nota Técnica 2025.002 v.1.40 - Publicada em 20/05/2026"
    )


def test_fallback_final_nunca_falha():
    assert n.decodificar_html(b"<p>\x81\x8d</p>") == "<p>\x81\x8d</p>"  # bytes indefinidos no cp1252: latin-1


def test_str_passa_direto_e_texto_de_html_usa_a_mesma_decodificacao():
    assert n.decodificar_html("<p>já é texto</p>") == "<p>já é texto</p>"
    assert "nota técnica 2025.002" in n.normalizar(n.texto_de_html(PAGINA_NFE, "#conteudoDinamico"))


def test_detector_do_bs4_que_erra_nao_e_consultado(monkeypatch):
    """Reproduz o mecanismo do bug: o bs4 consulta o detector (charset-normalizer) antes do UTF-8."""
    import bs4.dammit
    from bs4 import BeautifulSoup

    monkeypatch.setattr(bs4.dammit, "_chardet_dammit", lambda _s: "iso-8859-2")
    assert "TĂŠcnica" in BeautifulSoup(PAGINA_NFE, "lxml").a.get_text()  # como antes da correção
    assert _titulo(PAGINA_NFE, "text/html") == "Nota Técnica 2025.002 v.1.40 - Publicada em 20/05/2026"
