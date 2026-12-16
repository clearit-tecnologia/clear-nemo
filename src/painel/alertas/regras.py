"""Regras de roteamento dos eventos para os alertas (plano 009 §6.1, revisto em 30/11/2026; na demo, em Python).

Cada tipo de `nucleo.eventos.esquemas.REGISTRO` tem uma regra aqui (o teste de contrato falha se faltar). A regra
devolve os destinos (`Destino`): lista, modo e tipo de alerta. Nenhuma regra fura as travas (ALR-01/ALR-02):
- categoria `conteudo` nunca vai à `equipe_clearai`;
- categoria `seguranca` nunca vai à `fiscal`.
As travas também estão no banco (CHECK em `alertas.alerta`).

`momento_entrega` aplica o horário da equipe ClearAI (C4).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from typing import Any, Literal

from painel.nucleo import tempo
from painel.nucleo.calendario import dia_util

Lista = Literal["fiscal", "equipe_clearai"]
Categoria = Literal["conteudo", "operacional", "seguranca"]
Modo = Literal[
    "imediato", "continuacao", "episodio_abertura", "episodio_encerramento", "resumo_diario", "resumo_semanal"
]
TipoAlerta = Literal[
    "relevancia_alta",
    "continuacao_diagnostico",
    "resumo_diario",
    "resumo_semanal",
    "falha_coleta",
    "normalizacao",
    "seguranca",
    "falha_processamento",
    "lembrete_acao",
    "escalonamento_acao",
    "resumo_linha_de_base",
    "silencio_fonte",
    "infraestrutura",
    "situacao_ativacao",
    "despachante_parado",
    "canal",
]

LISTAS: tuple[Lista, ...] = ("fiscal", "equipe_clearai")


class TravaViolada(ValueError):
    """Destino proibido para a categoria (programação errada: nunca é configuração)."""


@dataclass(frozen=True)
class Destino:
    lista: Lista
    modo: Modo
    tipo_alerta: TipoAlerta | None
    categoria: Categoria  # categoria do alerta que será gravado (os resumos do fiscal são `conteudo`)


Regra = Callable[[Mapping[str, Any]], tuple[Destino, ...]]


def conferir_trava(categoria: str, lista: str) -> None:
    if categoria == "conteudo" and lista == "equipe_clearai":
        raise TravaViolada("alerta de conteúdo nunca vai à equipe ClearAI (ALR-01)")
    if categoria == "seguranca" and lista == "fiscal":
        raise TravaViolada("alerta de segurança nunca vai ao time fiscal (ALR-02)")
    if lista not in LISTAS:
        raise TravaViolada(f"lista desconhecida: {lista!r}")


# ---- construtores de regra ------------------------------------------------------------------------------------


def _sem_alerta(_: Mapping[str, Any]) -> tuple[Destino, ...]:
    return ()


def _resumo_diario(_: Mapping[str, Any]) -> tuple[Destino, ...]:
    return (Destino("fiscal", "resumo_diario", None, "conteudo"),)


def _falha_processamento(_: Mapping[str, Any]) -> tuple[Destino, ...]:
    return (Destino("fiscal", "imediato", "falha_processamento", "conteudo"),)


def _relevancia(p: Mapping[str, Any]) -> tuple[Destino, ...]:
    if p.get("linha_de_base"):
        return ()  # D001-14: linha de base não gera alerta (o resumo da linha de base é outro fluxo)
    nivel = p.get("relevancia_final")
    if nivel == "alta":
        return (Destino("fiscal", "imediato", "relevancia_alta", "conteudo"),)
    if nivel == "media":
        return (Destino("fiscal", "resumo_diario", None, "conteudo"),)
    if nivel == "baixa":
        return (Destino("fiscal", "resumo_semanal", None, "conteudo"),)
    return ()


def _diagnostico(_: Mapping[str, Any]) -> tuple[Destino, ...]:
    # C3: continuação do alerta `alta` só com "pronto para revisão" + link; sem alerta pai, vai ao resumo diário.
    return (Destino("fiscal", "continuacao", "continuacao_diagnostico", "conteudo"),)


def _sem_sucesso_24h(_: Mapping[str, Any]) -> tuple[Destino, ...]:
    return tuple(Destino(lista, "episodio_abertura", "falha_coleta", "operacional") for lista in LISTAS)


def _normalizada(_: Mapping[str, Any]) -> tuple[Destino, ...]:
    # Encerra o episódio aberto pelo `sem_sucesso_24h` (sem episódio aberto, não há aviso).
    return tuple(Destino(lista, "episodio_encerramento", "normalizacao", "operacional") for lista in LISTAS)


def _infra_abertura(_: Mapping[str, Any]) -> tuple[Destino, ...]:
    # Processo parado, IA indisponível, fila atrasada: fiscal e equipe ClearAI, um alerta por episódio (plano §6.1).
    return tuple(Destino(lista, "episodio_abertura", "infraestrutura", "operacional") for lista in LISTAS)


def _infra_normalizacao(_: Mapping[str, Any]) -> tuple[Destino, ...]:
    return tuple(Destino(lista, "episodio_encerramento", "normalizacao", "operacional") for lista in LISTAS)


def _silencio(_: Mapping[str, Any]) -> tuple[Destino, ...]:
    # D009-12: o fiscal vê no resumo diário; a equipe ClearAI recebe um aviso operacional por episódio (até o próximo
    # item novo da fonte, que encerra o episódio sem aviso), no horário do C4.
    return (
        Destino("fiscal", "resumo_diario", None, "conteudo"),
        Destino("equipe_clearai", "episodio_abertura", "silencio_fonte", "operacional"),
    )


def _seguranca_clearai(_: Mapping[str, Any]) -> tuple[Destino, ...]:
    return (Destino("equipe_clearai", "imediato", "seguranca", "seguranca"),)


def _canal_falhou(_: Mapping[str, Any]) -> tuple[Destino, ...]:
    # Vai pelo outro canal (o entregador escolhe, T06); o episódio evita repetir a cada envio que falha.
    return (Destino("equipe_clearai", "episodio_abertura", "canal", "operacional"),)


def _canal_normalizado(_: Mapping[str, Any]) -> tuple[Destino, ...]:
    return (Destino("equipe_clearai", "episodio_encerramento", "normalizacao", "operacional"),)


def _falha_do_alerta(_: Mapping[str, Any]) -> tuple[Destino, ...]:
    # `alertas.bloqueado_privacidade`, `alertas.sem_rota`: falha alta à equipe ClearAI, agrupada por 24 h.
    return (Destino("equipe_clearai", "imediato", "infraestrutura", "operacional"),)


def _acesso_bloqueado(_: Mapping[str, Any]) -> tuple[Destino, ...]:
    # Imediato à equipe ClearAI; o fiscal vê "fonte suspensa" no resumo diário (pelo estado de coleta.suspensao_aberta).
    return (
        Destino("equipe_clearai", "imediato", "seguranca", "seguranca"),
        Destino("fiscal", "resumo_diario", None, "conteudo"),
    )


REGRAS: dict[str, Regra] = {
    # coleta
    "coleta.item_criado": _sem_alerta,
    "coleta.linha_de_base_concluida": _sem_alerta,  # resumo da linha de base: fora da demo
    "coleta.ocorrencia_adicionada": _sem_alerta,  # CA009-08: nova ocorrência não alerta de novo
    "coleta.documento_nova_versao": _sem_alerta,
    "coleta.tabela_nova_versao": _sem_alerta,
    "coleta.capitulo_alterado": _sem_alerta,
    "coleta.tramitacao": _sem_alerta,
    "coleta.vinculo_criado": _sem_alerta,
    "coleta.falha": _sem_alerta,  # D001-16: a falha isolada só aparece no painel; o alerta é o de 24 h
    "coleta.sem_sucesso_24h": _sem_sucesso_24h,
    "coleta.fonte_normalizada": _normalizada,
    "coleta.fonte_em_silencio": _silencio,  # D009-12
    "coleta.processo_parado": _infra_abertura,
    "coleta.processo_retomado": _infra_normalizacao,
    "fila.atrasada": _infra_abertura,
    "fila.normalizada": _infra_normalizacao,
    "ia.indisponivel": _infra_abertura,
    "ia.normalizada": _infra_normalizacao,
    "alertas.canal_falhou": _canal_falhou,
    "alertas.canal_normalizado": _canal_normalizado,
    "alertas.bloqueado_privacidade": _falha_do_alerta,
    "alertas.sem_rota": _falha_do_alerta,
    # segurança
    "seguranca.credencial_ausente": _seguranca_clearai,
    "seguranca.credencial_recusada": _seguranca_clearai,
    "seguranca.acesso_bloqueado": _acesso_bloqueado,
    # classificação
    "classificacao.texto_extraido": _sem_alerta,
    "classificacao.extracao_falhou": _falha_processamento,
    "classificacao.concluida": _sem_alerta,
    "classificacao.pendente": _falha_processamento,
    "classificacao.vigencia_nao_identificada": _sem_alerta,  # o resumo diário conta pela fila de revisão
    "classificacao.diff_nt_gerado": _sem_alerta,
    "classificacao.diff_nt_falhou": _falha_processamento,
    "classificacao.diff_tabela_gerado": _sem_alerta,
    # referência (D009-13)
    "perfil.nova_versao": _sem_alerta,
    "mapa.status_alterado": _sem_alerta,
    "mapa.sugestao_registrada": _resumo_diario,
    "mapa.sugestao_decidida": _sem_alerta,
    "referencia.carga_recebida": _resumo_diario,
    "referencia.carga_decidida": _sem_alerta,
    # relevância e diagnóstico
    "relevancia.avaliada": _relevancia,
    "relevancia.pendente": _falha_processamento,
    "diagnostico.gerado": _diagnostico,
    "diagnostico.falhou": _falha_processamento,
    # revisão e ações (os lembretes saem do estado, não de evento)
    "revisao.decidida": _sem_alerta,
    "revisao.acoes_criadas": _sem_alerta,
    "acao.versao_criada": _sem_alerta,
}


class SemRegra(LookupError):
    pass


def rotear(tipo: str, categoria: str, payload: Mapping[str, Any]) -> tuple[Destino, ...]:
    """Destinos do evento, já conferidos contra as travas. Tipo sem regra → `SemRegra` (o motor registra e segue)."""
    regra = REGRAS.get(tipo)
    if regra is None:
        raise SemRegra(f"evento sem regra de alerta: {tipo}")
    destinos = regra(payload)
    for d in destinos:
        if d.modo in ("resumo_diario", "resumo_semanal"):
            conferir_trava(d.categoria, d.lista)  # o resumo do fiscal é um alerta próprio, de conteúdo
        else:
            conferir_trava(categoria, d.lista)  # alerta direto herda a categoria do evento
    return destinos


# ---- C4: horário da equipe ClearAI -------------------------------------------------------------------------------

# PRESUMIDO(c4-horario-clearai): operacionais da equipe ClearAI só de 8h a 20h em dia útil (São Paulo); fora disso
# a entrega é agendada para as 8h do próximo dia útil. Segurança sai sempre na hora. O fiscal recebe na hora.
HORA_INICIO = time(8, 0)
HORA_FIM = time(20, 0)


def momento_entrega(lista: str, categoria: str, agora: datetime) -> datetime:
    if lista != "equipe_clearai" or categoria == "seguranca":
        return agora
    local = tempo.para_local(agora)
    if dia_util(local.date()) and HORA_INICIO <= local.time() < HORA_FIM:
        return agora
    dia = local.date() if (dia_util(local.date()) and local.time() < HORA_INICIO) else local.date() + timedelta(days=1)
    while not dia_util(dia):
        dia += timedelta(days=1)
    return tempo.local_para_utc(dia, HORA_INICIO)
