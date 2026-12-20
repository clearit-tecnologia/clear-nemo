"""Leitura incremental da saída `chat_resposta` em streaming (spec 007 §5.3; CA007-07). Módulo puro.

O LLM gera `{"frases": [{"texto": "...", "citacoes": [n]}, ...], "tipo": "..."}` (schema v2: frases antes da
decisão) aos pedaços. `LeitorFrases.alimentar` recebe cada pedaço e devolve os objetos de `frases[]` que acabaram de
fechar, na ordem, para serem validados (`resposta.validar_frase`) e mostrados antes do fim da geração. Objeto que não
é JSON válido vem como `None` (a resposta inteira será substituída no fim). O valor de `tipo` no nível de cima fica em
`tipo` assim que é lido; a leitura não depende da ordem das chaves (saídas da v1, com `tipo` antes, também servem).

Não valida o resto do documento: no fim, o texto completo passa pelo `SaidaChat` (pydantic) e pela validação completa,
que é a que vale.
"""

from __future__ import annotations

import json
from typing import Any


class LeitorFrases:
    def __init__(self) -> None:
        self._texto: list[str] = []
        self._n = 0
        self._prof = 0
        self._em_string = False
        self._escape = False
        self._ini_string: int | None = None
        self._ultima_string: Any = None
        self._chave: str | None = None
        self._espera_valor = False
        self._em_frases = False
        self._ini_objeto: int | None = None
        self.tipo: str | None = None

    def _trecho(self, ini: int, fim: int) -> str:
        return "".join(self._texto)[ini:fim]

    def alimentar(self, pedaco: str) -> list[dict[str, Any] | None]:
        saida: list[dict[str, Any] | None] = []
        for c in pedaco:
            i = self._n
            self._texto.append(c)
            self._n += 1
            if self._em_string:
                if self._escape:
                    self._escape = False
                elif c == "\\":
                    self._escape = True
                elif c == '"':
                    self._em_string = False
                    if self._prof == 1 and self._ini_string is not None:
                        self._fechar_string_topo(self._trecho(self._ini_string, i + 1))
                continue
            if c == '"':
                self._em_string = True
                self._ini_string = i
            elif c in "{[":
                self._prof += 1
                if self._prof == 2:
                    self._em_frases = c == "[" and self._espera_valor and self._chave == "frases"
                    self._espera_valor = False
                elif self._prof == 3 and c == "{" and self._em_frases:
                    self._ini_objeto = i
            elif c in "}]":
                if c == "}" and self._prof == 3 and self._em_frases and self._ini_objeto is not None:
                    saida.append(_objeto(self._trecho(self._ini_objeto, i + 1)))
                    self._ini_objeto = None
                if self._prof == 2:
                    self._em_frases = False
                self._prof = max(0, self._prof - 1)
            elif self._prof == 1:
                if c == ":":
                    self._chave = self._ultima_string if isinstance(self._ultima_string, str) else None
                    self._espera_valor = True
                elif c == ",":
                    self._espera_valor = False
        return saida

    def _fechar_string_topo(self, bruto: str) -> None:
        try:
            valor = json.loads(bruto)
        except ValueError:
            valor = None
        if self._espera_valor:
            if self._chave == "tipo" and isinstance(valor, str):
                self.tipo = valor
            self._espera_valor = False
        else:
            self._ultima_string = valor


def _objeto(bruto: str) -> dict[str, Any] | None:
    try:
        valor = json.loads(bruto)
    except ValueError:
        return None
    return valor if isinstance(valor, dict) else None
