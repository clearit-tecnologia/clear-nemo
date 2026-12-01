"""Fatiador de texto extraído em trechos (plano 007 §5.2). Módulo puro: sem banco e sem I/O.

Por página: o texto é cortado nos marcadores estruturais (`cortes`: "Art. 12", "CAPÍTULO", "§ 1º"...) e nas frases;
as unidades são reunidas até `alvo_tokens` (nunca acima de `maximo_tokens`), repetindo no início do trecho seguinte
as últimas frases até `sobreposicao_tokens`. Tokens aproximados por caracteres/4 (sem tokenizador do modelo na demo).
"""

from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Sequence
from dataclasses import dataclass

from painel.chatbot import Fatiador

_FRASE = re.compile(r"[^.;!?\n]+(?:[.;!?]+|$)")
_ESPACOS = re.compile(r"\s+")


@dataclass(frozen=True)
class Fatia:
    pagina: int | None
    ordem: int
    rotulo: str | None
    texto: str

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.texto.encode("utf-8")).hexdigest()

    @property
    def tokens_aprox(self) -> int:
        return tokens(self.texto)


def tokens(texto: str) -> int:
    return max(1, math.ceil(len(texto) / 4))


def frases(texto: str) -> list[str]:
    """Frases do texto (pontuação final mantida), sem espaços repetidos."""
    saida = []
    for m in _FRASE.finditer(texto):
        f = _ESPACOS.sub(" ", m.group(0)).strip()
        if f:
            saida.append(f)
    return saida


def primeira_frase(texto: str) -> str:
    fs = frases(texto)
    return fs[0] if fs else _ESPACOS.sub(" ", texto).strip()


def _blocos(texto: str, cortes: Sequence[re.Pattern[str]]) -> list[tuple[str | None, str]]:
    """Blocos começando em cada linha que casa um corte; o rótulo é o trecho casado ("Art. 12")."""
    blocos: list[tuple[str | None, list[str]]] = [(None, [])]
    for linha in texto.splitlines():
        limpa = linha.strip()
        if not limpa:
            continue
        rotulo = next((m.group(0).strip() for c in cortes if (m := c.match(limpa))), None)
        if rotulo is not None:
            blocos.append((rotulo, []))
        blocos[-1][1].append(limpa)
    return [(r, " ".join(ls)) for r, ls in blocos if ls]


def _quebrar(frase: str, maximo: int) -> list[str]:
    """Frase maior que o máximo vira pedaços por palavras."""
    if tokens(frase) <= maximo:
        return [frase]
    pedacos, atual = [], []
    for palavra in frase.split():
        if atual and tokens(" ".join([*atual, palavra])) > maximo:
            pedacos.append(" ".join(atual))
            atual = []
        atual.append(palavra)
    if atual:
        pedacos.append(" ".join(atual))
    return pedacos


def fatiar(paginas: Sequence[str], cfg: Fatiador) -> list[Fatia]:
    cortes = [re.compile(c) for c in cfg.cortes]
    saida: list[Fatia] = []
    for n, pagina in enumerate(paginas, start=1):
        for rotulo, bloco in _blocos(pagina, cortes):
            unidades = [p for f in frases(bloco) for p in _quebrar(f, cfg.maximo_tokens)]
            atual: list[str] = []
            for u in unidades:
                if atual and tokens(" ".join([*atual, u])) > cfg.alvo_tokens:
                    saida.append(Fatia(n, len(saida), rotulo, " ".join(atual)))
                    sobra: list[str] = []
                    for anterior in reversed(atual):
                        if tokens(" ".join([anterior, *sobra])) > cfg.sobreposicao_tokens:
                            break
                        sobra.insert(0, anterior)
                    atual = sobra
                atual.append(u)
            if atual:
                saida.append(Fatia(n, len(saida), rotulo, " ".join(atual)))
    return saida
