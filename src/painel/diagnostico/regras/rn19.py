"""Ação de adequação do sistema fiscal para nota técnica com data de produção (RN19, CA005-16, CA005-17;
spec 005 §5.7, plano 005 §7.5, ADR-54, D005-10, D006-09, D006-10).

- Condição: item do tipo nota técnica com data de produção identificada (inclusive a 1ª versão coletada).
- Ação "Confirmar com o fornecedor do sistema fiscal a adequação à NT <número> <versão>", área
  `fornecedor_sistema`, esforço `medio`, origem `regra_rn19`, briefing anexado; entra como `o_que_fazer[0]`.
- Prazo = produção − `dias_antes` (15). Se esse prazo já passou na data de geração, o prazo passa a ser a data de
  geração e a ação leva a marca `prazo_esgotado` ("prazo já esgotado pela RN19").
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from painel.diagnostico.regras.prazos import TIPO_NT


@dataclass(frozen=True)
class AcaoRN19:
    acao: str
    prazo: date
    dias_antes: int
    prazo_esgotado: bool
    esforco: str

    def como_registro(self) -> dict:
        return {
            "acao": self.acao,
            "prazo_sugerido_dias_da_vigencia": -self.dias_antes,
            "prazo_sugerido_data": self.prazo.isoformat(),
            "area_sugerida": "fornecedor_sistema",
            "esforco": self.esforco,
            "origem": "regra_rn19",
            "prazo_esgotado": self.prazo_esgotado,
            "briefing_anexado": True,
        }


def descricao(nt_numero: str | None, nt_versao: str | None) -> str:
    nt = "NT " + (nt_numero or "(número não identificado)")
    if nt_versao:
        nt += f" versão {nt_versao}"
    return f"Confirmar com o fornecedor do sistema fiscal a adequação à {nt}"


def calcular(
    *,
    tipo_item: str | None,
    nt_numero: str | None,
    nt_versao: str | None,
    producao: date | None,
    hoje: date,
    dias_antes: int = 15,
    esforco: str = "medio",
) -> AcaoRN19 | None:
    if tipo_item != TIPO_NT or producao is None:
        return None
    prazo = producao - timedelta(days=dias_antes)
    esgotado = prazo < hoje
    return AcaoRN19(descricao(nt_numero, nt_versao), hoje if esgotado else prazo, dias_antes, esgotado, esforco)
