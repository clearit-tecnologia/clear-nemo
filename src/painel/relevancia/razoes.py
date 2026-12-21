"""Razões e trechos do item ("você precisa ver isso porque…"): montados por código, nunca pela IA. Módulo puro.

As frases saem dos motivos gravados da avaliação vigente (`relevancia.motivo`, códigos de `camada1.py` e
`elevacao.py`), das marcas do feed, da data de referência e dos temas do Perfil. No máximo `MAX_RAZOES`, a principal
primeiro (o motivo principal da avaliação; com prazo vencido, o aviso de prazo). Nenhuma frase traz valor em
dinheiro: os trechos são citação literal da fonte.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from datetime import date
from typing import Any

MAX_RAZOES = 3
MAX_TRECHOS = 2
MOTIVOS_DE_PRAZO = ("vigencia_proxima", "alteracao_vigencia_90d", "vigencia_365d")
FRASE_LEI_DA_REFORMA = "Lei da reforma (linha de base)"  # texto compilado da LC 214 (`fontes_lei_da_reforma`)
LIMITE_DIAS_DATA = 365  # data de referência sem motivo de prazo ainda vira razão se estiver neste horizonte
_ROTULO_TRIBUTO = {"CBS": "CBS", "IBS": "IBS", "IS": "Imposto Seletivo", "transicao": "regras de transição"}


def _data(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def _dias(n: int) -> str:
    if n == 0:
        return "hoje"
    return "amanhã" if n == 1 else f"em {n} dias"


def _evento(tipo_data: str | None) -> str:
    return "Produção de efeitos" if tipo_data == "producao" else "Vigência"


def frase_prazo(dias: int, data: date, tipo_data: str | None, *, estrutural: bool = False) -> str:
    """ "Vigência em 18 dias (18/12/2026)"; com alteração estrutural (RN10), o prefixo diz isso."""
    base = f"{_evento(tipo_data)} {_dias(dias)} ({_data(data)})"
    return f"Alteração estrutural · {base[0].lower()}{base[1:]}" if estrutural else base


def frase_prazo_vencido(data: date) -> str:
    return f"Prazo vencido em {data.strftime('%d/%m')}; rebaixar exige revisão"


def _tributos(tributos: Iterable[str]) -> str | None:
    t = list(tributos or [])
    if "IBS" in t and "CBS" in t:
        partes = ["IBS/CBS"] + [_ROTULO_TRIBUTO.get(x, x) for x in t if x not in ("IBS", "CBS")]
    else:
        partes = [_ROTULO_TRIBUTO.get(x, x) for x in t]
    return ", ".join(partes) or None


def frase_motivo(
    m: Mapping[str, Any],
    *,
    dias: int | None,
    data_referencia: date | None,
    tipo_data: str | None,
    tributos: Sequence[str] = (),
    nomes_exclusoes: Mapping[str, str] | None = None,
    relevancia: str | None = None,
) -> str | None:
    """Frase de um motivo gravado (`codigo`, `detalhe`, `termo`, `data`). `None`: o motivo não vira razão."""
    codigo, detalhe, termo = m.get("codigo"), m.get("detalhe"), m.get("termo")
    if codigo == "lei_da_reforma":
        return FRASE_LEI_DA_REFORMA
    if codigo == "trilha_zona_franca":
        if detalhe and str(detalhe).startswith("fonte:"):
            return "Trilha Zona Franca: fonte da trilha" + (f" (cita {termo})" if termo else "")
        return f"Trilha Zona Franca: cita {termo}" if termo else "Trilha Zona Franca"
    if codigo == "reforco_zona_franca":
        return f"Cita {termo}, termo da Zona Franca (sem termo territorial)" if termo else None
    if codigo in MOTIVOS_DE_PRAZO:
        data = data_referencia or m.get("data")
        if data is None or dias is None or dias < 0:
            return None  # vencido: vira o aviso de prazo vencido (marca), não a contagem
        return frase_prazo(dias, data, tipo_data, estrutural=codigo == "alteracao_vigencia_90d")
    if codigo == "camada2":
        if relevancia == "nao_se_aplica":
            return "Fora do interesse pela avaliação com trecho da norma"
        t = _tributos(tributos)
        return f"Trata de {t}" if t else "Avaliado com trecho da norma"
    if codigo == "reclassificacao_humana":
        return "Reclassificado pelo time fiscal"
    if codigo == "exclusao":
        nome = (nomes_exclusoes or {}).get(detalhe or "", detalhe)
        return f"Fora do interesse: {nome}" if nome else "Fora do interesse (exclusão)"
    if codigo == "sem_termos_da_reforma":
        return "Sem termos da reforma tributária"
    return None


def montar_razoes(
    motivos: Sequence[Mapping[str, Any]],
    *,
    motivo_principal: str | None = None,
    marcas: Iterable[str] = (),
    data_referencia: date | None = None,
    tipo_data: str | None = None,
    dias: int | None = None,
    temas: Sequence[str] = (),
    tributos: Sequence[str] = (),
    nomes_temas: Mapping[str, str] | None = None,
    nomes_exclusoes: Mapping[str, str] | None = None,
    relevancia: str | None = None,
    fallback: str | None = None,
) -> list[str]:
    """De 1 a `MAX_RAZOES` frases, a principal primeiro e sem repetição.

    Ordem: prazo vencido (marca) → motivo principal → demais motivos (na ordem gravada) → sinal de mercado →
    data de referência sem motivo de prazo (até 365 dias) → primeiro tema do Perfil → `fallback`.
    """
    marcas = set(marcas)
    saida: list[str] = []

    def add(frase: str | None) -> None:
        if frase and frase not in saida:
            saida.append(frase)

    if "prazo_vencido" in marcas and data_referencia is not None:
        add(frase_prazo_vencido(data_referencia))
    ordenados = sorted(motivos, key=lambda m: m.get("codigo") != motivo_principal)  # estável
    for m in ordenados:
        add(
            frase_motivo(
                m,
                dias=dias,
                data_referencia=data_referencia,
                tipo_data=tipo_data,
                tributos=tributos,
                nomes_exclusoes=nomes_exclusoes,
                relevancia=relevancia,
            )
        )
    if "sinal_buscar_ato" in marcas:
        add("Sinal de mercado: ainda sem ato oficial")
    # A lei da reforma vem de fonte que o catálogo marca como da trilha, mas a razão dela é ser a lei (20/12/2026).
    lei = any(m.get("codigo") == "lei_da_reforma" for m in motivos)
    if "trilha_zona_franca" in marcas and not lei and not any(s.startswith("Trilha Zona Franca") for s in saida):
        add("Trilha Zona Franca")
    tem_prazo = any(m.get("codigo") in MOTIVOS_DE_PRAZO for m in motivos)
    if not tem_prazo and data_referencia is not None and dias is not None and 0 <= dias <= LIMITE_DIAS_DATA:
        add(frase_prazo(dias, data_referencia, tipo_data))
    nomes = nomes_temas or {}
    tema = next((t for t in temas if t in nomes), None)
    if tema:
        add(f"Tema do seu perfil: {nomes[tema]}")
    if not saida:
        add(fallback)
    return saida[:MAX_RAZOES]


def montar_trechos(
    motivos: Sequence[Mapping[str, Any]],
    trechos_ia: Sequence[str] = (),
    trecho_data: str | None = None,
    *,
    motivo_principal: str | None = None,
) -> list[str]:
    """Até `MAX_TRECHOS` citações literais: trecho do motivo (o principal primeiro), da IA e da data."""
    ordenados = sorted(motivos, key=lambda m: m.get("codigo") != motivo_principal)
    candidatos = [m.get("trecho") for m in ordenados] + list(trechos_ia) + [trecho_data]
    saida: list[str] = []
    for t in candidatos:
        t = " ".join(str(t).split()) if t else ""
        if t and t not in saida:
            saida.append(t)
    return saida[:MAX_TRECHOS]


def razao_diagnostico(dias_aguardando: int) -> str:
    if dias_aguardando <= 0:
        return "Pré-diagnóstico aguardando sua revisão desde hoje"
    return f"Pré-diagnóstico aguardando sua revisão há {dias_aguardando} dia{'s' if dias_aguardando > 1 else ''}"


def razao_acao(dias_ate_prazo: int) -> str:
    if dias_ate_prazo < 0:
        n = -dias_ate_prazo
        return f"Atrasada há {n} dia{'s' if n > 1 else ''}"
    if dias_ate_prazo == 0:
        return "Vence hoje"
    return f"Vence em {dias_ate_prazo} dia{'s' if dias_ate_prazo > 1 else ''}"
