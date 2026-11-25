"""Leitura de XML sem resolver entidades nem acessar a rede (RSS, INLABS, APIs)."""

from __future__ import annotations

from lxml import etree

from painel.coleta.contrato import FalhaColeta


def ler(conteudo: bytes, origem: str) -> etree._Element:
    parser = etree.XMLParser(
        resolve_entities=False, no_network=True, huge_tree=False, load_dtd=False, remove_comments=True
    )
    try:
        raiz = etree.fromstring(conteudo, parser=parser)
    except etree.XMLSyntaxError as erro:
        raise FalhaColeta("formato_invalido", f"XML inválido em {origem}: {erro.msg}") from None
    if raiz is None:
        raise FalhaColeta("formato_invalido", f"XML vazio em {origem}")
    return raiz


def local(tag: object) -> str:
    """Nome do elemento sem namespace."""
    return etree.QName(tag).localname if isinstance(tag, str) else ""


def filhos(el: etree._Element, nome: str) -> list[etree._Element]:
    return [c for c in el if local(c.tag) == nome]


def texto(el: etree._Element | None, nome: str | None = None) -> str:
    if el is None:
        return ""
    if nome is not None:
        achados = filhos(el, nome)
        if not achados:
            return ""
        el = achados[0]
    return " ".join("".join(el.itertext()).split())
