"""Valores presumidos exibidos nas telas da demo.

O que depende de validação do fiscal segue com um valor presumido, marcado no código como
`PRESUMIDO(<id>)` e, na tela, com o selo "Presumido · aguardando validação fiscal". Cada módulo registra
os seus com `registrar`; o `render` entrega o registro inteiro aos templates (variável `presumidos`).
"""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass

_ID_VALIDO = re.compile(r"^[a-z0-9][a-z0-9_-]{2,79}$")
_trava = threading.Lock()


@dataclass(frozen=True)
class Presumido:
    id: str
    descricao: str


PRESUMIDOS: dict[str, Presumido] = {}


def registrar(id: str, descricao: str) -> Presumido:
    """Registra (idempotente) um presumido. O mesmo id com outra descrição é erro de programação."""
    if not _ID_VALIDO.match(id):
        raise ValueError(f"Id de presumido fora do padrão (minúsculas, dígitos, _ e -): {id!r}")
    if not descricao.strip():
        raise ValueError("Presumido sem descrição")
    novo = Presumido(id, descricao.strip())
    with _trava:
        atual = PRESUMIDOS.get(id)
        if atual is not None and atual != novo:
            raise ValueError(f"Presumido {id!r} já registrado com outra descrição")
        PRESUMIDOS[id] = novo
    return novo
