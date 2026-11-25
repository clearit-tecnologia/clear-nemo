"""Normalização e hash do conteúdo coletado (spec 001 §6.3, plano §7.3).

Comparação de hash só vale entre capturas com a mesma `versao_normalizacao`, que inclui a versão
do algoritmo e a impressão dos ruídos da fonte. Se uma das duas mudar, a captura seguinte é
nova linha de base.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata

from bs4 import BeautifulSoup, Comment

VERSAO_NORMALIZACAO = "1"

_ESPACOS = re.compile(r"\s+")
_HORARIO = re.compile(r"\b(?:[01]?\d|2[0-3])[:h][0-5]\d(?::[0-5]\d)?\b")


def versao(ruidos: list[str] | None) -> str:
    impressao = hashlib.sha256(json.dumps(ruidos or [], ensure_ascii=False).encode()).hexdigest()[:12]
    return f"{VERSAO_NORMALIZACAO}/{impressao}"


def limpar_html(soup: BeautifulSoup) -> BeautifulSoup:
    for tag in soup(["script", "style", "noscript", "template"]):
        tag.decompose()
    for comentario in soup.find_all(string=lambda s: isinstance(s, Comment)):
        comentario.extract()
    return soup


def texto_de_html(html: str | bytes, seletor: str | None = None) -> str | None:
    """Texto visível do HTML (ou do elemento do seletor). None se o seletor não existir."""
    soup = limpar_html(BeautifulSoup(html, "lxml"))
    alvo = soup.select_one(seletor) if seletor else soup
    if alvo is None:
        return None
    return alvo.get_text(" ")


def normalizar(texto: str, ruidos: list[str] | None = None) -> str:
    t = unicodedata.normalize("NFC", texto)
    t = _ESPACOS.sub(" ", t).strip().lower()
    t = _HORARIO.sub(" ", t)
    for ruido in ruidos or []:
        t = re.sub(ruido, " ", t, flags=re.IGNORECASE)
    return _ESPACOS.sub(" ", t).strip()


def hash_texto(texto_normalizado: str) -> str:
    return hashlib.sha256(texto_normalizado.encode("utf-8")).hexdigest()
