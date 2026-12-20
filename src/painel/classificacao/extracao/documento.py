"""Extração de HTML, XML do INLABS, texto de capítulo e CSV (spec 002 §5.1, tarefa 002-T09).

Mesmo contrato do PDF (`ResultadoExtracao`). XML lido sem entidades nem rede (`coleta.xmlseguro`).

Versões do extrator (`VERSAO`; mudou o texto extraído = incrementa, e a extração é refeita por versão):
- painel-doc 1: HTML pelo primeiro de `main`, `#content`, `article`, `#conteudo`, `body` com 40+ caracteres.
- painel-doc 2 (20/12/2026): HTML sem navegação, cabeçalho e rodapé do site, links de acessibilidade ("Ir para o
  Conteúdo"), trilha de navegação, barra de compartilhamento ("Copiar para área de transferência"), aviso do portal,
  tags e pop-ups do gov.br; prefere `main #content` (Plone do gov.br) e aceita seletor por fonte
  (`seletor_documento`). Sem o seletor, segue a ordem anterior.
"""

from __future__ import annotations

import csv
import io
import re

from bs4 import BeautifulSoup

from painel.classificacao.extracao.tipos import Pagina, ResultadoExtracao
from painel.coleta import normalizacao, xmlseguro
from painel.coleta.contrato import FalhaColeta

VERSAO = "painel-doc 2"
# Página de ato (não de listagem). `main #content`: miolo do Plone do gov.br (título, descrição e corpo), sem o aviso
# do portal nem a barra de compartilhamento que ficam no `main`; nos demais portais cai no `main`, como antes.
SELETORES_DOCUMENTO = ("main #content", "main", "#content", "article", "#conteudo", "body")
# Ruído removido antes de escolher o conteúdo (vale para qualquer portal; as classes/ids são do Plone do gov.br).
RUIDO_DOCUMENTO = (
    "nav",
    "[role=navigation]",
    ".govbr-skip-menu",
    "#portal-breadcrumbs-wrapper",
    "#portal-breadcrumbs",
    ".breadcrumb",
    ".social-links",
    "#viewlet-social-like",
    ".portalMessage",
    "#category",
    ".back-to-top",
    ".br-cookiebar",  # pop-ups globais do gov.br: cookies, busca por voz, pesquisa de satisfação
    "#govbr-busca-por-voz-overlay-wrapper",
    ".escuta-govbr-popup-wrapper",
)
# <header>/<footer> do SITE (fora de main/article); o <header> de um <article> costuma ter o título do ato.
_MOLDURA = ("header", "footer", "[role=banner]", "[role=contentinfo]")
_LINK_ACESSIBILIDADE = re.compile(r"^\s*(?:ir|pular|saltar) para\b|^\s*skip to\b", re.IGNORECASE)


def _ok(metodo, texto: str, tabelas=()) -> ResultadoExtracao:
    return ResultadoExtracao(metodo, VERSAO, (Pagina(1, texto, tabelas),))


def _falha(metodo, tipo, detalhe: str) -> ResultadoExtracao:
    return ResultadoExtracao(metodo, VERSAO, (), tipo, detalhe)


def remover_ruido(soup: BeautifulSoup) -> BeautifulSoup:
    """Tira do HTML o que não é conteúdo do ato (menus, acessibilidade, trilha, compartilhamento, moldura do site)."""
    for el in soup.select(", ".join(RUIDO_DOCUMENTO)):
        if not el.decomposed:
            el.decompose()
    for el in soup.select(", ".join(_MOLDURA)):
        if not el.decomposed and el.find_parent(["main", "article"]) is None:
            el.decompose()
    for a in soup.select('a[href^="#"]'):
        if not a.decomposed and _LINK_ACESSIBILIDADE.search(a.get_text(" ")):
            a.decompose()
    return soup


def extrair_html(conteudo: bytes, *, seletor: str | None = None, minimo_caracteres: int = 40) -> ResultadoExtracao:
    """Texto da página do ato. `seletor` (parâmetro `seletor_documento` da fonte) é tentado primeiro; se não existir
    ou tiver pouco texto, vale a ordem padrão (`SELETORES_DOCUMENTO`)."""
    soup = remover_ruido(normalizacao.limpar_html(normalizacao.html_para_soup(conteudo)))
    for css in (seletor, *SELETORES_DOCUMENTO) if seletor else SELETORES_DOCUMENTO:
        alvo = soup.select_one(css)
        if alvo is not None:
            texto = "\n".join(" ".join(linha.split()) for linha in alvo.get_text("\n").splitlines() if linha.strip())
            if len(texto) >= minimo_caracteres:
                return _ok("html", texto)
    return _falha("html", "texto_curto", f"HTML com menos de {minimo_caracteres} caracteres de texto")


def extrair_xml_inlabs(conteudo: bytes, *, minimo_caracteres: int = 40) -> ResultadoExtracao:
    try:
        raiz = xmlseguro.ler(conteudo, "matéria do DOU")
    except FalhaColeta:
        return _falha("xml_inlabs", "arquivo_corrompido", "XML do INLABS inválido")
    partes = []
    for nome in ("Identifica", "Ementa", "Texto"):
        for el in raiz.iter():
            if xmlseguro.local(el.tag) == nome:
                bruto = "".join(el.itertext())
                if nome == "Texto":  # o corpo vem como HTML escapado dentro do XML
                    bruto = BeautifulSoup(bruto, "lxml").get_text("\n")
                partes.append("\n".join(" ".join(x.split()) for x in bruto.splitlines() if x.strip()))
    texto = "\n".join(p for p in partes if p)
    if len(texto) < minimo_caracteres:
        return _falha("xml_inlabs", "texto_curto", "matéria do DOU sem texto suficiente")
    return _ok("xml_inlabs", texto)


def extrair_texto(conteudo: bytes, *, minimo_caracteres: int = 20) -> ResultadoExtracao:
    try:
        texto = conteudo.decode("utf-8")
    except UnicodeDecodeError:
        return _falha("texto", "arquivo_corrompido", "texto não está em UTF-8")
    if len(texto.strip()) < minimo_caracteres:
        return _falha("texto", "texto_curto", "texto curto demais")
    return _ok("texto", texto)


def extrair_csv(conteudo: bytes, *, separador: str = ";", codificacao: str = "utf-8-sig") -> ResultadoExtracao:
    try:
        texto = conteudo.decode(codificacao)
    except (UnicodeDecodeError, LookupError):
        return _falha("tabela_csv", "arquivo_corrompido", f"CSV não está em {codificacao}")
    linhas = tuple(
        tuple(c.strip() or None for c in linha) for linha in csv.reader(io.StringIO(texto), delimiter=separador)
    )
    if len(linhas) < 2:
        return _falha("tabela_csv", "texto_curto", "CSV sem linhas de dados")
    return _ok("tabela_csv", texto, (linhas,))
