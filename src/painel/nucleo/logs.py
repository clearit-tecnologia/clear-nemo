"""Logs JSON em stdout com filtro de segredos (Princípios 4 e 5).

Todo valor registrado com `registrar_segredo` é mascarado em qualquer campo de qualquer linha
de log. `higienizar` aplica a mesma máscara a textos gravados no banco (detalhe de captura,
payload de evento).

A mensagem e o texto da exceção (`excecao`) também passam pela `GuardaPrivacidade`: CNPJ e CPF viram
`[CNPJ]` e `[CPF]` (auditoria de segurança/LGPD de 26/11/2026). Os campos estruturados (`extra`) já são
escritos pelo código só com números, hashes e enums.
"""

from __future__ import annotations

import json
import logging
import sys
import threading
from datetime import UTC, datetime
from typing import Any

MASCARA = "***"
_segredos: set[str] = set()
_trava = threading.Lock()

_ATRIBUTOS_PADRAO = set(vars(logging.makeLogRecord({}))) | {"message", "asctime", "taskName"}


def registrar_segredo(valor: str | None) -> None:
    if valor and len(valor) >= 3:
        with _trava:
            _segredos.add(valor)


def higienizar(valor: Any) -> Any:
    """Mascara segredos em strings, dicts e listas (recursivo)."""
    if isinstance(valor, str):
        with _trava:
            segredos = sorted(_segredos, key=len, reverse=True)
        for s in segredos:
            if s in valor:
                valor = valor.replace(s, MASCARA)
        return valor
    if isinstance(valor, dict):
        return {higienizar(k): higienizar(v) for k, v in valor.items()}
    if isinstance(valor, list | tuple):
        return [higienizar(v) for v in valor]
    return valor


def mascarar_documentos(texto: str) -> str:
    """CNPJ e CPF (com ou sem máscara, inclusive alfanumérico) trocados por `[CNPJ]` e `[CPF]`."""
    # importação tardia: `privacidade` depende de `painel.referencia`, que depende da configuração (e esta, daqui)
    from painel.nucleo.ia.privacidade import GuardaPrivacidade

    return GuardaPrivacidade().mascarar_norma(texto).texto


class FormatadorJson(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        linha: dict[str, Any] = {
            "momento": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "nivel": record.levelname,
            "logger": record.name,
            "mensagem": mascarar_documentos(higienizar(record.getMessage())),
        }
        for chave, valor in vars(record).items():
            if chave not in _ATRIBUTOS_PADRAO and not chave.startswith("_"):
                linha[chave] = valor
        if record.exc_info:
            linha["excecao"] = mascarar_documentos(higienizar(self.formatException(record.exc_info)))
        return json.dumps(higienizar(linha), ensure_ascii=False, default=str)


def configurar(nivel: str = "INFO") -> None:
    raiz = logging.getLogger()
    for h in list(raiz.handlers):
        raiz.removeHandler(h)
    manipulador = logging.StreamHandler(sys.stdout)
    manipulador.setFormatter(FormatadorJson())
    raiz.addHandler(manipulador)
    raiz.setLevel(nivel)
    # httpx registra URLs com parâmetros no nível INFO; mantemos só avisos.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
