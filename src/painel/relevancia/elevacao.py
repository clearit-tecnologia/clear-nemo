"""Consolidação: regras de prazo aplicadas por código depois das camadas (spec 004 §5.3, plano 004 §7.5, ADR-43).

Módulo puro, testado por tabela de casos. `dias = data_referencia − hoje` (São Paulo, D004-04).

| Regra | Condição | Indica |
| --- | --- | --- |
| `vigencia_proxima` (RN22) | 0 ≤ dias ≤ 30 | `alta` |
| `alteracao_vigencia_90d` (RN10) | estrutural e 0 ≤ dias ≤ 90 | `alta` |
| `vigencia_365d` (RN10) | 90 < dias ≤ 365, estrutural se `exigir_estrutural_365` (PRESUMIDO fis-d004-12) | `media` |

- Só datas futuras contam (D004-10).
- Base `nao_se_aplica` nunca sobe: se RN22 ou RN10 de 90 dias indicariam `alta`, gera **sinalização** (só na
  tela), a não ser que o descarte já tenha sido confirmado para a mesma data. A regra de 365 dias não sinaliza.
- Demais bases: `final = max(base, indicações)`; cada elevação que sobe a relevância vira um motivo.
- Monotonicidade (D004-11): com `relevancia_anterior`, o final nunca fica abaixo dela; só a pessoa rebaixa.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from painel.relevancia.config import ConfigRelevancia
from painel.relevancia.datas import DataReferencia
from painel.relevancia.tipos import Motivo, Relevancia, maior, nivel


@dataclass(frozen=True)
class Sinalizacao:
    regra: str  # RN22 | RN10_90d
    relevancia_indicada: Relevancia
    data_referencia: date
    tipo_data: str
    trecho_data: str | None
    pagina: int | None
    dias: int
    motivo_descarte: str


@dataclass(frozen=True)
class EntradaConsolidacao:
    relevancia_camada: Relevancia
    data: DataReferencia | None
    estrutural: bool
    hoje: date
    motivo_descarte: str | None = None  # rótulo do motivo da camada (para a sinalização)
    data_descarte_confirmado: date | None = None  # descarte confirmado (ou humano) para esta data: não sinaliza
    relevancia_anterior: Relevancia | None = None  # monotonicidade na reavaliação


@dataclass(frozen=True)
class Consolidacao:
    relevancia_final: Relevancia
    motivos: tuple[Motivo, ...]  # só as elevações que subiram a relevância
    sinalizacao: Sinalizacao | None
    dias: int | None
    presumidos: tuple[str, ...]

    @property
    def elevou(self) -> bool:
        return bool(self.motivos)


@dataclass(frozen=True)
class _Indicacao:
    codigo: str
    relevancia: Relevancia
    regra_sinalizacao: str | None  # só as que levam a `alta` sinalizam


def indicacoes(dias: int | None, estrutural: bool, cfg: ConfigRelevancia) -> list[_Indicacao]:
    if dias is None or dias < 0:  # D004-10
        return []
    lim = cfg.limites_dias
    saida: list[_Indicacao] = []
    if dias <= lim.vigencia_proxima:
        saida.append(_Indicacao("vigencia_proxima", "alta", "RN22"))
    if estrutural and dias <= lim.alteracao_estrutural:
        saida.append(_Indicacao("alteracao_vigencia_90d", "alta", "RN10_90d"))
    if lim.alteracao_estrutural < dias <= lim.vigencia_365 and (estrutural or not cfg.exigir_estrutural_365):
        saida.append(_Indicacao("vigencia_365d", "media", None))
    return saida


def _regra(codigo: str) -> str:
    return {"vigencia_proxima": "RN22", "alteracao_vigencia_90d": "RN10", "vigencia_365d": "RN10"}[codigo]


def consolidar(e: EntradaConsolidacao, cfg: ConfigRelevancia) -> Consolidacao:
    dias = e.data.dias_desde(e.hoje) if e.data is not None else None
    lista = indicacoes(dias, e.estrutural, cfg)
    presumidos = cfg.presumidos_da_faixa(dias)

    if e.relevancia_camada == "nao_se_aplica":
        sinal = None
        alvo = next((i for i in lista if i.regra_sinalizacao), None)
        suprimida = e.data is not None and e.data_descarte_confirmado == e.data.data
        if alvo is not None and e.data is not None and dias is not None and not suprimida:
            sinal = Sinalizacao(
                regra=alvo.regra_sinalizacao or "",
                relevancia_indicada=alvo.relevancia,
                data_referencia=e.data.data,
                tipo_data=e.data.tipo_data,
                trecho_data=e.data.trecho,
                pagina=e.data.pagina,
                dias=dias,
                motivo_descarte=e.motivo_descarte or "nao_se_aplica",
            )
        return Consolidacao("nao_se_aplica", (), sinal, dias, presumidos)

    final: Relevancia = e.relevancia_camada
    motivos: list[Motivo] = []
    for ind in lista:
        if nivel(ind.relevancia) > nivel(e.relevancia_camada):
            assert e.data is not None and dias is not None
            motivos.append(
                Motivo(
                    ind.codigo,
                    cfg.regra(f"{ind.codigo}/{_regra(ind.codigo)}"),
                    detalhe=f"{dias} dia(s) até a {'produção' if e.data.tipo_data == 'producao' else 'vigência'}",
                    trecho=e.data.trecho,
                    pagina=e.data.pagina,
                    data=e.data.data,
                )
            )
            final = maior(final, ind.relevancia)
    if e.relevancia_anterior is not None:
        final = maior(final, e.relevancia_anterior)
    return Consolidacao(final, tuple(motivos), None, dias, presumidos)
