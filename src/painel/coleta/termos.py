"""Casamento de termos por palavra inteira, sem diferenciar acento nem caixa (spec 001 §6.11).

"CBS" casa com "a CBS entra em vigor", mas não com "CBSX"; "reforma tributária" casa com
"Reforma Tributaria". Espaços do termo casam com qualquer espaço em branco.
"""

from __future__ import annotations

import re
import unicodedata


def sem_acento(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn").lower()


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
