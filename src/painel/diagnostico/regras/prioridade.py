"""Matriz urgência × esforço (DIA-02, CA005-08; plano 005 §7.3 etapa 8, ADR-55).

PRESUMIDO(fis-d005-03): cortes e matriz vêm de `config/diagnostico.yaml` e aguardam validação do fiscal.

- Urgência pela data de referência: até `alta` dias (inclusive datas já passadas) = alta; até `media` dias =
  média; acima disso ou sem data = baixa.
- Esforço do diagnóstico = o maior entre as ações (D006-10), calculado por código; sem ação = baixo.
- Nível = matriz[urgência][esforço]. A justificativa é texto gerado por código, explicável ao fiscal.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date

from painel.nucleo.tempo import formatar_data

ORDEM_ESFORCO = {"baixo": 0, "medio": 1, "alto": 2}
ROTULO_NIVEL = {"alta": "alta", "media": "média", "baixa": "baixa"}
ROTULO_ESFORCO = {"baixo": "baixo", "medio": "médio", "alto": "alto"}
ROTULO_TIPO_DATA = {"producao": "produção", "vigencia": "vigência"}
PRESUMIDO_ID = "fis-d005-03"


@dataclass(frozen=True)
class Prioridade:
    nivel: str
    urgencia: str
    esforco: str
    justificativa: str
    data_referencia: date | None
    dias: int | None


def urgencia(dias: int | None, corte_alta: int, corte_media: int) -> str:
    if dias is None:
        return "baixa"
    if dias <= corte_alta:
        return "alta"
    if dias <= corte_media:
        return "media"
    return "baixa"


def esforco_do_diagnostico(esforcos: Iterable[str]) -> str:
    lista = list(esforcos)
    desconhecidos = [e for e in lista if e not in ORDEM_ESFORCO]
    if desconhecidos:
        raise ValueError(f"esforço desconhecido: {desconhecidos[0]!r}")
    return max(lista, key=ORDEM_ESFORCO.__getitem__) if lista else "baixo"


def calcular(
    *,
    data_ref: date | None,
    tipo_data: str,
    hoje: date,
    esforcos: Iterable[str],
    corte_alta: int,
    corte_media: int,
    matriz: Mapping[str, Mapping[str, str]],
) -> Prioridade:
    lista = list(esforcos)
    dias = None if data_ref is None else (data_ref - hoje).days
    urg = urgencia(dias, corte_alta, corte_media)
    esf = esforco_do_diagnostico(lista)
    nivel = matriz[urg][esf]
    rotulo_data = ROTULO_TIPO_DATA.get(tipo_data, tipo_data)
    if data_ref is None:
        txt_urg = f"Urgência baixa: {rotulo_data} não identificada (sem data, a urgência é baixa)."
    else:
        if dias is not None and dias < 0:
            quando = f"a {rotulo_data} foi em {formatar_data(data_ref)}, há {-dias} dia(s)"
        else:
            quando = f"faltam {dias} dia(s) para a {rotulo_data} em {formatar_data(data_ref)}"
        corte = {
            "alta": f"até {corte_alta} dias = alta",
            "media": f"de {corte_alta + 1} a {corte_media} dias = média",
            "baixa": f"acima de {corte_media} dias = baixa",
        }[urg]
        txt_urg = f"Urgência {ROTULO_NIVEL[urg]}: {quando} ({corte})."
    if lista:
        txt_esf = f"Esforço {ROTULO_ESFORCO[esf]}: o maior entre as {len(lista)} ação(ões) sugerida(s)."
    else:
        txt_esf = "Esforço baixo: nenhuma ação sugerida."
    txt_matriz = (
        f"Matriz: urgência {ROTULO_NIVEL[urg]} × esforço {ROTULO_ESFORCO[esf]} = prioridade {ROTULO_NIVEL[nivel]}."
    )
    return Prioridade(nivel, urg, esf, f"{txt_urg} {txt_esf} {txt_matriz}", data_ref, dias)
