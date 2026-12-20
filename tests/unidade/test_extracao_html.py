"""Extração de página HTML de ato (painel-doc 2): conteúdo principal do Plone do gov.br, sem menu, acessibilidade,
trilha, compartilhamento nem rodapé (homologação de 20/12/2026: itens da Suframa no chatbot começavam com
"Ir para o Conteúdo 1 Ir para a Página Inicial 2 ...")."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from painel.classificacao.extracao import documento
from painel.coleta.parametros import ParametrosHtml

PORTAIS = Path(__file__).resolve().parent.parent / "fixtures" / "portais"
RUIDOS = (
    "Ir para",
    "Conteúdo 1",
    "Termos mais buscados",
    "Institucional",
    "Você está aqui",
    "Compartilhe",
    "Copiar para área de transferência",
    "Info",
    "Tags:",
    "Creative Commons",
)


def _texto(html: bytes, **kw) -> str:
    r = documento.extrair_html(html, **kw)
    assert r.ok, r.detalhe
    assert r.extrator_versao == documento.VERSAO == "painel-doc 2"
    return r.paginas[0].texto


def test_pagina_govbr_fica_so_com_o_conteudo_principal():
    texto = _texto((PORTAIS / "govbr_plone_documento.html").read_bytes())
    assert texto.splitlines()[0] == "Decreto nº 1, de 2 de janeiro de 2026"
    assert "Regulamenta procedimentos fictícios" in texto
    assert "Art. 2º Este Decreto entra em vigor na data de sua publicação." in texto
    assert "Publicado em" in texto  # data da página é conteúdo
    for ruido in RUIDOS:
        assert ruido not in texto, ruido


def test_lista_govbr_sem_ruido():
    texto = _texto((PORTAIS / "govbr_plone_lista.html").read_bytes())
    assert texto.startswith("Decretos\nDecretos relacionados")
    assert "Regulamenta procedimentos fictícios" in texto
    for ruido in RUIDOS:
        assert ruido not in texto, ruido


def test_seletor_da_fonte_tem_prioridade():
    html = (PORTAIS / "govbr_plone_documento.html").read_bytes()
    texto = _texto(html, seletor="#parent-fieldname-text")
    assert texto.startswith("Art. 1º") and "Decreto nº 1, de 2" not in texto


def test_seletor_da_fonte_ausente_cai_na_ordem_padrao():
    html = (PORTAIS / "govbr_plone_documento.html").read_bytes()
    assert _texto(html, seletor="#nao-existe") == _texto(html)


def test_outro_portal_continua_pelo_main():
    corpo = "Resolução nº 7/2026. Art. 1º Fica aprovado o regimento. " * 2
    html = (
        "<html><body><a href='#conteudo'>Pular para o conteúdo</a><nav>Menu Início Contato</nav>"
        f"<header><p>Portal do Comitê</p></header><main><article><header><h1>Resolução nº 7/2026</h1></header>"
        f"<p>{corpo}</p></article></main><footer>Rodapé do portal</footer></body></html>"
    ).encode()
    texto = _texto(html)
    assert texto == f"Resolução nº 7/2026\n{corpo.strip()}"  # <header> do <article> (título do ato) fica


def test_sem_conteudo_util_e_texto_curto():
    html = b"<html><body><nav class='govbr-skip-menu'><a href='#c'>Ir para o Conte\xc3\xbado 1</a></nav>"
    html += b"<header>" + b"Menu principal do portal " * 10 + b"</header><main>Busca</main></body></html>"
    r = documento.extrair_html(html)
    assert not r.ok and r.tipo_falha == "texto_curto"


@pytest.mark.parametrize("seletor", ["div[", "#"])
def test_seletor_documento_invalido_e_recusado_no_catalogo(seletor):
    with pytest.raises(ValidationError, match="seletor CSS inválido"):
        ParametrosHtml.model_validate({"seletor_conteudo": "#content", "seletor_documento": seletor})
