"""Intenções reconhecidas por código, antes da busca (plano 007 §4; D007-06, CA007-06). Módulo puro.

- Tabelas do SVRS (`\\b(cst|cclasstrib)\\b`): mensagem fixa com o link da consulta oficial, sem busca nem IA.
- Pedido de cálculo (`pedido_calculo` do YAML): a mensagem "O painel não calcula tributos..." vem primeiro; os trechos
  que casam (ex.: "quanto vou pagar", "R$ 50 mil") saem do texto da busca, para as regras aparecerem mesmo assim.

O casamento é feito sem acento e sem caixa; o texto mostrado e gravado continua o original (mascarado).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from painel.chatbot import ConfigChatbot

_ESPACOS = re.compile(r"\s+")


def dobrar(texto: str) -> str:
    """Minúsculas, sem acento e com espaços simples (só para casar padrões)."""
    t = unicodedata.normalize("NFKD", texto)
    t = "".join(c for c in t if not unicodedata.combining(c))
    return _ESPACOS.sub(" ", t).strip().casefold()


@dataclass(frozen=True)
class Intencao:
    tabelas_svrs: bool
    pedido_calculo: bool
    texto_busca: str


def reconhecer(texto: str, cfg: ConfigChatbot) -> Intencao:
    dobrado = dobrar(texto)
    svrs = bool(cfg.re_svrs.search(dobrado))
    calculo = any(p.search(dobrado) for p in cfg.re_calculo)
    busca = dobrado
    if calculo:
        for p in cfg.re_calculo:
            busca = p.sub(" ", busca)
        busca = _ESPACOS.sub(" ", busca).strip()
    return Intencao(svrs, calculo, busca if calculo else texto)
