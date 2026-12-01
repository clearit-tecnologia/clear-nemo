"""Ordem sugerida de início das ações (RF07; regra `ordem-v2`, D006-13 + D005-03). Função pura, calculada na leitura.

PRESUMIDO(fis-d006-13). Só entram ações abertas (`a_fazer`, `em_andamento`), em três grupos:
1. **atrasadas** (`prazo < hoje`): a mais atrasada primeiro; empate por menor esforço, `criada_em` e `id`;
2. **vencem em até 2 dias** (inclusive hoje): prazo mais próximo primeiro; empate por menor esforço, `criada_em`,
   `id`;
3. as demais, por **faixa de urgência** (até 30, até 90, acima de 90 dias) e, dentro da faixa, **menor esforço
   primeiro**, depois prazo, `criada_em` e `id`.
A primeira recebe "Comece por aqui"; todas trazem o motivo em pt-BR. A Sugestão da IA nunca muda esta ordem.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime

REGRA_VERSAO = "ordem-v2"
ABERTOS = frozenset({"a_fazer", "em_andamento"})
PESO_ESFORCO = {"baixo": 0, "medio": 1, "alto": 2}
ROTULO_ESFORCO = {"baixo": "baixo", "medio": "médio", "alto": "alto"}


@dataclass(frozen=True)
class AcaoOrdenavel:
    id: str
    prazo: date
    esforco: str
    status: str
    criada_em: datetime


@dataclass(frozen=True)
class Posicao:
    acao_id: str
    posicao: int
    comece_por_aqui: bool
    motivo: str
    grupo: str  # atrasada | vence_em_breve | faixa_1 | faixa_2 | faixa_3
    regra_versao: str = REGRA_VERSAO


def _dias(n: int) -> str:
    return "1 dia" if n == 1 else f"{n} dias"


def _esforco(e: str) -> str:
    return ROTULO_ESFORCO.get(e, e)


def ordenar(
    acoes: Iterable[AcaoOrdenavel],
    hoje: date,
    *,
    vence_em_breve_dias: int = 2,
    faixas_dias: tuple[int, int] = (30, 90),
    regra_versao: str = REGRA_VERSAO,
) -> list[Posicao]:
    """Devolve as posições (1..n) das ações abertas. Determinística e independente da ordem de entrada."""
    abertas = [a for a in acoes if a.status in ABERTOS]
    for a in abertas:
        if a.esforco not in PESO_ESFORCO:
            raise ValueError(f"esforço desconhecido: {a.esforco!r}")
    f1, f2 = faixas_dias

    def chave(a: AcaoOrdenavel) -> tuple:
        dias = (a.prazo - hoje).days
        peso = PESO_ESFORCO[a.esforco]
        desempate = (a.criada_em, str(a.id))
        if dias < 0:
            return (0, 0, dias, peso, *desempate)  # dias negativos: o mais atrasado (menor) primeiro
        if dias <= vence_em_breve_dias:
            return (1, 0, dias, peso, *desempate)
        faixa = 0 if dias <= f1 else 1 if dias <= f2 else 2
        return (2, faixa, peso, dias, *desempate)

    def motivo(a: AcaoOrdenavel) -> tuple[str, str]:
        dias = (a.prazo - hoje).days
        esf = _esforco(a.esforco)
        if dias < 0:
            return "atrasada", f"atrasada há {_dias(-dias)}; esforço {esf}"
        if dias == 0:
            return "vence_em_breve", f"vence hoje; esforço {esf}"
        if dias <= vence_em_breve_dias:
            return "vence_em_breve", f"vence em {_dias(dias)}; esforço {esf}"
        if dias <= f1:
            faixa, texto = "faixa_1", f"até {f1} dias"
        elif dias <= f2:
            faixa, texto = "faixa_2", f"até {f2} dias"
        else:
            faixa, texto = "faixa_3", f"acima de {f2} dias"
        return faixa, f"urgência {texto}: menor esforço primeiro (esforço {esf}; vence em {_dias(dias)})"

    saida = []
    for i, a in enumerate(sorted(abertas, key=chave), start=1):
        grupo, texto = motivo(a)
        saida.append(Posicao(str(a.id), i, i == 1, texto, grupo, regra_versao))
    return saida
