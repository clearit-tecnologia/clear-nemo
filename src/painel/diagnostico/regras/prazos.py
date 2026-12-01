"""Data de referência e prazos das ações (RF32, CA005-07; plano 005 §7.3 etapa 7).

- Data de referência: **produção** para nota técnica e **vigência** nos demais casos, lidas das datas tipadas da
  002 (`classificacao.datas_vigentes`). Com várias datas do mesmo tipo, vale a mais próxima (a menor).
- `prazo_sugerido_data = data_referencia + prazo_sugerido_dias_da_vigencia`. Sem data de referência, as datas
  ficam nulas e o diagnóstico é marcado `vigencia_pendente`. O sistema nunca estima data (D005-11).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta

TIPO_NT = "nota_tecnica"


@dataclass(frozen=True)
class DataReferencia:
    data: date | None
    tipo: str  # "producao" | "vigencia"

    @property
    def pendente(self) -> bool:
        return self.data is None


def datas_por_tipo(linhas: Iterable[tuple[str, date]]) -> dict[str, date]:
    """Agrupa (tipo_data, data) ficando com a menor data de cada tipo."""
    saida: dict[str, date] = {}
    for tipo, d in linhas:
        if tipo not in saida or d < saida[tipo]:
            saida[tipo] = d
    return saida


def data_referencia(tipo_item: str | None, datas: Mapping[str, date]) -> DataReferencia:
    tipo = "producao" if tipo_item == TIPO_NT else "vigencia"
    return DataReferencia(datas.get(tipo), tipo)


def prazo_data(referencia: date | None, dias: int | None) -> date | None:
    if referencia is None or dias is None:
        return None
    return referencia + timedelta(days=dias)


def dias_ate(referencia: date | None, hoje: date) -> int | None:
    return None if referencia is None else (referencia - hoje).days
