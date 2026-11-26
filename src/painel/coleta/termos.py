"""Casamento de termos por palavra inteira, sem diferenciar acento nem caixa (spec 001 §6.11).

"CBS" casa com "a CBS entra em vigor", mas não com "CBSX"; "reforma tributária" casa com
"Reforma Tributaria". Espaços do termo casam com qualquer espaço em branco.
"""

from __future__ import annotations

import re
import unicodedata

_NUMERO = re.compile(r"(?<![\w])(n|no|num|numero)\s*o?\s*\.?\s*(?=\d)")


def sem_acento(texto: str) -> str:
    """Sem acento, minúsculas e sem o indicador de número ("nº", "n°", "nº.", "no", "número") antes de dígito,
    para "Lei Complementar n° 214", "LC nº 214/2025" e "Lei Complementar 214" casarem igual (D001-15)."""
    t = texto.replace("º", "o").replace("°", "o")
    t = "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn").lower()
    return " ".join(_NUMERO.sub("", t).split())


class Termos:
    def __init__(self, termos: list[str]) -> None:
        self.termos = list(termos)
        self._padroes = [
            (t, re.compile(r"(?<![\w])" + r"\s+".join(re.escape(p) for p in sem_acento(t).split()) + r"(?![\w])"))
            for t in termos
        ]

    def encontrados(self, texto: str) -> list[str]:
        base = sem_acento(texto)
        return [t for t, p in self._padroes if p.search(base)]

    def casa(self, texto: str) -> bool:
        base = sem_acento(texto)
        return any(p.search(base) for _, p in self._padroes)
