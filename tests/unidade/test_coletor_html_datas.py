"""Coletor HTML: data de publicação (lista e página do ato) e parâmetros novos (homologação de 20/12/2026)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from bs4 import BeautifulSoup
from pydantic import ValidationError

from painel.coleta.coletores import html
from painel.coleta.parametros import ParametrosHtml

PORTAIS = Path(__file__).resolve().parent.parent / "fixtures" / "portais"
MANAUS = ZoneInfo("America/Manaus")


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("17/12/2026", datetime(2026, 12, 17, tzinfo=MANAUS)),
        ("  1/2/2026 ", datetime(2026, 2, 1, tzinfo=MANAUS)),
        ("26/06/2020 16h16", datetime(2020, 6, 26, 16, 16, tzinfo=MANAUS)),
        ("26/06/2020 às 9h", datetime(2020, 6, 26, 9, tzinfo=MANAUS)),
        ("26/06/2020 - 08:05", datetime(2020, 6, 26, 8, 5, tzinfo=MANAUS)),
        ("17/12/2026 - Nesta quinta-feira (17), o comitê", datetime(2026, 12, 17, tzinfo=MANAUS)),
        ("2026-12-17", datetime(2026, 12, 17, tzinfo=MANAUS)),
        ("2026-12-17T10:30:00", datetime(2026, 12, 17, 10, 30, tzinfo=MANAUS)),
        ("2026-12-17T10:30:00Z", datetime(2026, 12, 17, 10, 30, tzinfo=UTC)),
        ("2026-12-17T10:30:00-03:00", datetime(2026, 12, 17, 10, 30, tzinfo=timezone(timedelta(hours=-3)))),
        ("31/02/2026", None),
        ("17/12/2026 25h00", None),
        ("Notícias", None),
        ("", None),
        (None, None),
    ],
)
def test_ler_data(texto, esperado):
    assert html.ler_data(texto, MANAUS) == esperado


def _soup(conteudo: str | bytes) -> BeautifulSoup:
    return BeautifulSoup(conteudo, "lxml")


def test_data_no_item_pega_a_do_item_e_recusa_ambiguidade():
    soup = _soup(
        """<ul id="lista"><li><a href="/n/1">Um</a><time datetime="17/12/2026">17/12</time></li>
             <li><div><h2><a href="/n/2">Dois</a></h2><span class="data">04/12/2026</span></div></li>
             <li><a href="/n/3">Três (sem data no item)</a></li></ul>"""
    )
    lista = soup.select_one("#lista")
    a1, a2, a3 = lista.select("a")
    ancoras = {id(a): a["href"] for a in (a1, a2, a3)}

    def data(a, seletor):
        return html._data_no_item(a, a["href"], lista, seletor, MANAUS, ancoras)

    assert data(a1, "time") == datetime(2026, 12, 17, tzinfo=MANAUS)  # atributo datetime
    assert data(a2, ".data") == datetime(2026, 12, 4, tzinfo=MANAUS)  # texto
    # o item 3 não tem data: subir até a lista inteira acharia a do item 1, que não é dele
    assert data(a3, "time") is None
    # duas datas no mesmo item: ambíguo
    dupla = _soup('<div id="d"><a href="/n/9">Nove</a><time>01/12/2026</time><time>02/12/2026</time></div>')
    a9 = dupla.select_one("a")
    assert html._data_no_item(a9, "/n/9", dupla.select_one("#d"), "time", MANAUS, {id(a9): "/n/9"}) is None


def test_data_na_pagina_plone_publicado_e_nao_atualizado():
    soup = _soup((PORTAIS / "suframa_ato_pagina.html").read_bytes())
    assert html._data_na_pagina(soup, ZoneInfo("America/Sao_Paulo")) == datetime(
        2026, 3, 3, 16, 16, tzinfo=ZoneInfo("America/Sao_Paulo")
    )


def test_data_na_pagina_document_by_line_e_metadados():
    byline = _soup('<div class="documentByLine"><span>Publicado em</span> 02/01/2026 10h00 <span>Atualizado em</span>'
                   " 30/04/2026 08h23</div>")  # fmt: skip
    assert html._data_na_pagina(byline, MANAUS) == datetime(2026, 1, 2, 10, tzinfo=MANAUS)
    so_atualizado = _soup('<div class="documentByLine"><span>Atualizado em</span> 30/04/2026 08h23</div>')
    assert html._data_na_pagina(so_atualizado, MANAUS) is None
    meta = _soup(
        '<head><meta property="article:published_time" content="2026-12-01T09:00:00-03:00"></head>'
        '<body><span class="documentPublished">Publicado em 05/12/2026</span></body>'
    )  # metadado vence o texto
    assert html._data_na_pagina(meta, MANAUS) == datetime(2026, 12, 1, 12, tzinfo=UTC)
    assert html._data_na_pagina(_soup("<h1>Sem data</h1>"), MANAUS) is None


def test_parametros_novos_validados():
    p = ParametrosHtml.model_validate({"seletor_conteudo": "body"})
    assert (p.incluir_link, p.seletor_data, p.fuso_data) == (None, None, "America/Manaus")
    with pytest.raises(ValidationError, match="fuso desconhecido"):
        ParametrosHtml.model_validate({"seletor_conteudo": "body", "fuso_data": "Brasil/Manaus"})
    with pytest.raises(ValidationError, match="expressão regular inválida"):
        ParametrosHtml.model_validate({"seletor_conteudo": "body", "incluir_link": "/noticias/(\\d+"})
    with pytest.raises(ValidationError, match="seletor CSS inválido"):
        ParametrosHtml.model_validate({"seletor_conteudo": "body", "seletor_data": "time["})


def test_texto_sem_o_tamanho_do_arquivo_e_sem_alterar_a_arvore():
    soup = _soup(
        '<p><a href="/x.pdf"> <span class="fa"></span> Resolucao CGIBS n 24 <small>(.pdf 502,80 KBytes)</small></a></p>'
    )
    a = soup.select_one("a")
    assert html._texto(a, "small") == "Resolucao CGIBS n 24"
    assert html._texto(a, None) == "Resolucao CGIBS n 24 (.pdf 502,80 KBytes)"  # a árvore continua inteira


def test_seletores_de_item_validados():
    p = ParametrosHtml.model_validate(
        {
            "seletor_conteudo": "body",
            "seletor_item": ".panel",
            "seletor_titulo": ".panel-title",
            "ignorar_no_rotulo": "small",
        }
    )
    assert (p.seletor_item, p.seletor_titulo, p.ignorar_no_rotulo) == (".panel", ".panel-title", "small")
    for campo in ("seletor_item", "seletor_titulo", "ignorar_no_rotulo"):
        with pytest.raises(ValidationError, match="seletor CSS inválido"):
            ParametrosHtml.model_validate({"seletor_conteudo": "body", campo: ".panel["})
