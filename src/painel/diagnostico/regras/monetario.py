"""Detector de valor monetário e percentual no texto gerado pela IA (Princípio 2, D005-05; plano 005 §7.3 etapa 5).

- `R$` ou a palavra "reais" em qualquer texto gerado → `valor_monetario` (a saída é descartada). "Reais" no
  sentido de "verdadeiros" também dispara: falso positivo aceito pelo lado seguro (decisão de 30/11/2026).
- Percentual (`60%`, `12,5 %`, "por cento") só é aceito em `como_afeta`, **entre aspas**, e o conteúdo das aspas
  precisa constar em algum `fundamento.trecho`. Fora disso → `percentual_fora_do_fundamento`.
- Datas, números de artigo e de NT não disparam.

Módulo puro: sem banco e sem I/O.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from painel.nucleo.texto import normalizar_para_comparacao

VERSAO = "monetario-1"

_RS = re.compile(r"R\s?\$")
_REAIS = re.compile(r"(?<!\w)reais(?!\w)", re.IGNORECASE)
_PERCENTUAL = re.compile(r"\d+(?:[.,]\d+)?\s*%|(?<!\w)por\s+cento(?!\w)", re.IGNORECASE)
_ASPAS = str.maketrans(dict.fromkeys("“”„‟«»″", '"'))
_CITACAO = re.compile(r'"([^"]+)"')


def valor_monetario(texto: str) -> str | None:
    """Primeiro literal monetário encontrado (`R$`, "reais"), ou None."""
    for padrao in (_RS, _REAIS):
        m = padrao.search(texto)
        if m:
            return m.group(0)
    return None


def percentuais(texto: str) -> list[str]:
    return [m.group(0) for m in _PERCENTUAL.finditer(texto)]


def percentual_fora_do_fundamento(texto: str, trechos: Iterable[str], *, permite_citacao: bool) -> str | None:
    """Primeiro percentual não permitido, ou None.

    Com `permite_citacao` (só `como_afeta`), o percentual vale quando está dentro de aspas e o conteúdo das aspas
    aparece literalmente (após normalizar caixa, espaços e aspas) em algum trecho do fundamento.
    """
    achados = list(_PERCENTUAL.finditer(texto))
    if not achados:
        return None
    if not permite_citacao:
        return achados[0].group(0)
    uniforme = texto.translate(_ASPAS)  # troca 1 caractere por 1: as posições continuam valendo
    fundamentos = [normalizar_para_comparacao(t) for t in trechos if t and t.strip()]
    citacoes = [
        (m.start(1), m.end(1))
        for m in _CITACAO.finditer(uniforme)
        if any(normalizar_para_comparacao(m.group(1)) in f for f in fundamentos)
    ]
    for p in achados:
        if not any(ini <= p.start() and p.end() <= fim for ini, fim in citacoes):
            return p.group(0)
    return None
