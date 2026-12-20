"""Normalização e hash do conteúdo coletado (spec 001 §6.3, plano §7.3).

Comparação de hash só vale entre capturas com a mesma `versao_normalizacao`, que inclui a versão
do algoritmo e a impressão dos ruídos da fonte. Se uma das duas mudar, a captura seguinte é
nova linha de base.

Versão 2: o HTML passou a ser decodificado por `decodificar_html` (antes o bs4 adivinhava a
codificação e páginas UTF-8 sem charset declarado viravam "TĂŠcnica").
"""

from __future__ import annotations

import codecs
import hashlib
import json
import re
import unicodedata

from bs4 import BeautifulSoup, Comment

VERSAO_NORMALIZACAO = "2"

_ESPACOS = re.compile(r"\s+")
_HORARIO = re.compile(r"\b(?:[01]?\d|2[0-3])[:h][0-5]\d(?::[0-5]\d)?\b")

_CHARSET_CABECALHO = re.compile(r"""(?i)charset\s*=\s*["']?([\w.:-]+)""")
# <meta charset="x"> e <meta http-equiv="Content-Type" content="text/html; charset=x">
_CHARSET_META = re.compile(rb"""(?i)<meta\b[^>]*?\bcharset\s*=\s*["']?\s*([\w.:-]+)""")
_PREFIXO_META = 4096  # o HTML exige a declaração nos primeiros 1024 bytes; folga para portais descuidados
_BOMS = ((codecs.BOM_UTF8, "utf-8-sig"), (codecs.BOM_UTF16_LE, "utf-16"), (codecs.BOM_UTF16_BE, "utf-16"))
# Rótulos que o HTML (WHATWG Encoding) lê como windows-1252
_COMO_CP1252 = {"iso8859-1", "latin-1", "ascii"}


def versao(ruidos: list[str] | None) -> str:
    impressao = hashlib.sha256(json.dumps(ruidos or [], ensure_ascii=False).encode()).hexdigest()[:12]
    return f"{VERSAO_NORMALIZACAO}/{impressao}"


def _codec(rotulo: str | bytes | None) -> str | None:
    """Nome canônico do codec Python para o rótulo declarado; None se vazio ou desconhecido."""
    if not rotulo:
        return None
    if isinstance(rotulo, bytes):
        rotulo = rotulo.decode("ascii", errors="ignore")
    try:
        nome = codecs.lookup(rotulo.strip()).name
    except LookupError:
        return None
    return "cp1252" if nome in _COMO_CP1252 else nome


def _tentar(conteudo: bytes, codec: str | None) -> str | None:
    if codec is None:
        return None
    if codec == "utf-8" and conteudo.startswith(codecs.BOM_UTF8):
        codec = "utf-8-sig"
    try:
        return conteudo.decode(codec)
    except (UnicodeDecodeError, LookupError):
        return None


def decodificar_html(conteudo: bytes | str, content_type: str | None = None) -> str:
    """Texto do HTML com a codificação decidida aqui, nunca adivinhada pelo bs4/chardet.

    Ordem (a primeira que decodificar sem erro vence):
    1. BOM (UTF-8/UTF-16): marca inequívoca, prevalece como no HTML (WHATWG);
    2. charset do Content-Type, se houver e for um codec conhecido;
    3. charset declarado no documento (`<meta charset>` ou `http-equiv`), nos primeiros 4 KB;
    4. UTF-8 estrito;
    5. cp1252 estrito (padrão do projeto para legado Windows) e, por fim, latin-1 (nunca falha).
    Declaração que não decodifica (charset mentiroso) é ignorada e a ordem segue.
    "iso-8859-1"/"latin1"/"ascii" declarados são lidos como cp1252, como fazem os navegadores.
    """
    if isinstance(conteudo, str):
        return conteudo
    for bom, codec in _BOMS:
        if conteudo.startswith(bom) and (texto := _tentar(conteudo, codec)) is not None:
            return texto
    m = _CHARSET_CABECALHO.search(content_type or "")
    if (texto := _tentar(conteudo, _codec(m.group(1) if m else None))) is not None:
        return texto
    m = _CHARSET_META.search(conteudo[:_PREFIXO_META])
    if (texto := _tentar(conteudo, _codec(m.group(1) if m else None))) is not None:
        return texto
    for codec in ("utf-8", "cp1252"):
        if (texto := _tentar(conteudo, codec)) is not None:
            return texto
    return conteudo.decode("latin-1")


def html_para_soup(conteudo: bytes | str, content_type: str | None = None) -> BeautifulSoup:
    """BeautifulSoup (lxml) a partir do texto já decodificado por `decodificar_html`."""
    return BeautifulSoup(decodificar_html(conteudo, content_type), "lxml")


def limpar_html(soup: BeautifulSoup) -> BeautifulSoup:
    for tag in soup(["script", "style", "noscript", "template"]):
        tag.decompose()
    for comentario in soup.find_all(string=lambda s: isinstance(s, Comment)):
        comentario.extract()
    return soup


def texto_de_html(html: str | bytes, seletor: str | None = None) -> str | None:
    """Texto visível do HTML (ou do elemento do seletor). None se o seletor não existir."""
    soup = limpar_html(html_para_soup(html))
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
