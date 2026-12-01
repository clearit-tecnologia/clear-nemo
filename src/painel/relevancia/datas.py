"""Data de referência das regras de prazo (plano 004 §7.5, ADR-43). Compartilhada com a 005. Módulo puro.

- Nota técnica: data de `producao` (D004-09); sem produção, a de `vigencia`.
- Demais tipos: `vigencia`.
- `homologacao` e `prazo` (de adequação) nunca contam (D004-14).
- Havendo várias, vale a **futura mais próxima** de `hoje` (D004-04: a conta é a partir da data da avaliação).
  Sem data futura, devolve a passada mais recente: ela não eleva (D004-10), mas fica visível e marca
  "prazo vencido" (D004-11).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

TipoDataReferencia = Literal["vigencia", "producao"]


@dataclass(frozen=True)
class DataReferencia:
    data: date
    tipo_data: TipoDataReferencia
    trecho: str | None = None
    pagina: int | None = None

    def dias_desde(self, hoje: date) -> int:
        return (self.data - hoje).days


def _campo(x: Any, nome: str) -> Any:
    return x.get(nome) if isinstance(x, Mapping) else getattr(x, nome, None)


def data_referencia(datas: Iterable[Any], tipo_item: str | None, hoje: date) -> DataReferencia | None:
    """`datas`: objetos ou linhas com `tipo_data`, `data`, `trecho` e `pagina` (ex.: `classificacao.datas_vigentes`,
    `DataRegra` da 002)."""
    por_tipo: dict[str, list[Any]] = {"vigencia": [], "producao": []}
    for d in datas:
        tipo = _campo(d, "tipo_data")
        if tipo in por_tipo and isinstance(_campo(d, "data"), date):
            por_tipo[tipo].append(d)
    ordem = ("producao", "vigencia") if tipo_item == "nota_tecnica" else ("vigencia",)
    for tipo in ordem:
        candidatas = por_tipo[tipo]
        if not candidatas:
            continue
        futuras = [d for d in candidatas if _campo(d, "data") >= hoje]
        escolhida = (
            min(futuras, key=lambda d: _campo(d, "data"))
            if futuras
            else max(candidatas, key=lambda d: _campo(d, "data"))
        )
        return DataReferencia(_campo(escolhida, "data"), tipo, _campo(escolhida, "trecho"), _campo(escolhida, "pagina"))
    return None
