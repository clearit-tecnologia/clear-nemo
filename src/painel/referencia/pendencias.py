"""Pendências de cadastro (RF13; spec 003 §5.4), derivadas em código sobre a porta `FonteReferencia`.

- cliente público sem esfera → `cliente_sem_esfera`;
- fornecedor sem regime ou com `DESCONHECIDO` → `fornecedor_regime_desconhecido`.

A lista traz CNPJ e razão social: é só para administradoras (D003-14) e nunca vai para a IA nem para log.
Resolve-se com uma nova carga aprovada que traga o dado.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, Literal

from painel.referencia.fontes import ClientePublico, FonteReferencia, Fornecedor

TipoPendencia = Literal["cliente_sem_esfera", "fornecedor_regime_desconhecido"]
TIPOS: tuple[TipoPendencia, ...] = ("cliente_sem_esfera", "fornecedor_regime_desconhecido")

_DESCRICAO: dict[str, str] = {
    "cliente_sem_esfera": "Cliente público sem esfera: informe UNIAO, ESTADO, DF ou MUNICIPIO numa nova carga",
    "fornecedor_regime_desconhecido": (
        "Fornecedor sem regime conhecido: informe SIMPLES, SIMPLES_HIBRIDO, REGULAR ou MEI numa nova carga"
    ),
}


@dataclass(frozen=True)
class Pendencia:
    tipo: TipoPendencia
    cnpj: str
    razao_social: str

    @property
    def descricao(self) -> str:
        return _DESCRICAO[self.tipo]


def calcular(clientes: Iterable[ClientePublico], fornecedores: Iterable[Fornecedor]) -> list[Pendencia]:
    saida = [Pendencia("cliente_sem_esfera", c.cnpj, c.razao_social) for c in clientes if c.esfera is None]
    saida += [
        Pendencia("fornecedor_regime_desconhecido", f.cnpj, f.razao_social)
        for f in fornecedores
        if f.regime in (None, "DESCONHECIDO")
    ]
    return sorted(saida, key=lambda p: (TIPOS.index(p.tipo), p.cnpj))


def pendencias(con: Any, fonte: FonteReferencia) -> list[Pendencia]:
    return calcular(fonte.clientes_publicos(con), fonte.fornecedores(con))


def contar(lista: Iterable[Pendencia]) -> dict[TipoPendencia, int]:
    contagem = Counter(p.tipo for p in lista)
    return {t: contagem.get(t, 0) for t in TIPOS}
