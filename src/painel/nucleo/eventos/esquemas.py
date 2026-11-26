"""Esquemas versionados dos eventos (plano 001 §6).

Cada tipo tem categoria e versão fixas. Mudança incompatível = nova versão do esquema.
Eventos `operacional` e `seguranca` têm esquema fechado e nunca carregam texto de norma nem
dado de cliente/fornecedor (Princípio 10).
"""

from __future__ import annotations

from datetime import datetime
from typing import ClassVar, Literal

from pydantic import BaseModel, ConfigDict

Categoria = Literal["conteudo", "operacional", "seguranca"]


class Evento(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    tipo: ClassVar[str]
    categoria: ClassVar[Categoria]
    versao: ClassVar[int] = 1


# ---- conteúdo -------------------------------------------------------------------------------


class ItemCriado(Evento):
    tipo = "coleta.item_criado"
    categoria = "conteudo"
    item_id: str
    papel: Literal["oficial", "complementar"]
    natureza: str
    trilha: str
    fonte_codigo: str
    linha_de_base: bool


class OcorrenciaAdicionada(Evento):
    tipo = "coleta.ocorrencia_adicionada"
    categoria = "conteudo"
    item_id: str
    ocorrencia_id: int
    fonte_codigo: str


class DocumentoNovaVersao(Evento):
    tipo = "coleta.documento_nova_versao"
    categoria = "conteudo"
    documento_id: int
    documento_versao_id: int
    versao_anterior_id: int | None
    item_id: str
    sha256: str
    sha256_anterior: str | None
    linha_de_base: bool = False  # da captura (D001-14): alteração posterior de item da base é evento normal


class TabelaNovaVersao(Evento):
    tipo = "coleta.tabela_nova_versao"
    categoria = "conteudo"
    documento_id: int
    documento_versao_id: int
    versao_anterior_id: int | None
    item_id: str
    sha256: str
    sha256_anterior: str | None
    fonte_codigo: str
    linha_de_base: bool = False


class LinhaDeBaseConcluida(Evento):
    """Fim da 1ª coleta (ou da refeita) de uma fonte (D001-14). Base para o resumo único da 004/009:
    itens de relevância alta publicados nos últimos 30 dias."""

    tipo = "coleta.linha_de_base_concluida"
    categoria = "conteudo"
    fonte_codigo: str
    captura_id: int
    itens: int
    refeita: bool


class CapituloAlterado(Evento):
    tipo = "coleta.capitulo_alterado"
    categoria = "conteudo"
    item_id: str
    capitulo_anterior_id: int | None
    capitulo_novo_id: int | None
    trilha: str


class Tramitacao(Evento):
    tipo = "coleta.tramitacao"
    categoria = "conteudo"
    item_id: str
    evento_tramitacao_id: int
    relevante: bool


class VinculoCriado(Evento):
    tipo = "coleta.vinculo_criado"
    categoria = "conteudo"
    item_origem_id: str
    item_destino_id: str
    motivo: Literal["mesma_chave", "sancao", "correspondencia_casa"]


# ---- operacional ----------------------------------------------------------------------------


class ColetaFalha(Evento):
    tipo = "coleta.falha"
    categoria = "operacional"
    fonte_codigo: str
    fonte_nome: str
    url: str
    tipo_falha: str
    tentativas: int
    ocorrido_em: datetime
    ultimo_sucesso_em: datetime | None
    captura_id: int


class FonteNormalizada(Evento):
    tipo = "coleta.fonte_normalizada"
    categoria = "operacional"
    fonte_codigo: str
    fonte_nome: str
    voltou_em: datetime
    falhou_desde: datetime


class SemSucesso24h(Evento):
    tipo = "coleta.sem_sucesso_24h"
    categoria = "operacional"
    fonte_codigo: str
    fonte_nome: str
    ultimo_sucesso_em: datetime | None
    limiar_horas: float


class FonteEmSilencio(Evento):
    """D001-16: fonte sem item novo além do esperado. Aviso ao responsável, não alarme de TI."""

    tipo = "coleta.fonte_em_silencio"
    categoria = "operacional"
    fonte_codigo: str
    fonte_nome: str
    ultimo_item_novo_em: datetime | None
    publicacao_esperada: str
    limite_horas: float
    decorrido_horas: float
    dias_uteis: bool


class ProcessoParado(Evento):
    tipo = "coleta.processo_parado"
    categoria = "operacional"
    processo: Literal["coletor", "vigia", "trabalhador:consumidor", "trabalhador:geral", "trabalhador:ia"]
    ultimo_batimento_em: datetime | None


class FilaAtrasada(Evento):
    tipo = "fila.atrasada"
    categoria = "operacional"
    fila: Literal["ia", "geral"]
    pendentes: int
    idade_mais_antigo_min: float
    limiar_min: float
    trabalho_mais_antigo_id: int


# ---- segurança ------------------------------------------------------------------------------


class _Seguranca(Evento):
    categoria = "seguranca"
    fonte_codigo: str
    dominio: str
    ocorrido_em: datetime
    motivo: str


class CredencialAusente(_Seguranca):
    tipo = "seguranca.credencial_ausente"


class CredencialRecusada(_Seguranca):
    tipo = "seguranca.credencial_recusada"


class AcessoBloqueado(_Seguranca):
    """Bloqueio pelo site (D001-17). Campos novos opcionais: extensão compatível do esquema v1."""

    tipo = "seguranca.acesso_bloqueado"
    url: str | None = None
    status: int | None = None
    trecho: str | None = None  # pedaço curto da página de bloqueio (nunca texto de norma)
    tipo_falha: str | None = None
    fonte_suspensa: bool = False


REGISTRO: dict[str, type[Evento]] = {
    m.tipo: m
    for m in (
        ItemCriado,
        LinhaDeBaseConcluida,
        OcorrenciaAdicionada,
        DocumentoNovaVersao,
        TabelaNovaVersao,
        CapituloAlterado,
        Tramitacao,
        VinculoCriado,
        ColetaFalha,
        FonteNormalizada,
        SemSucesso24h,
        ProcessoParado,
        FonteEmSilencio,
        FilaAtrasada,
        CredencialAusente,
        CredencialRecusada,
        AcessoBloqueado,
    )
}
