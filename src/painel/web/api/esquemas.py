"""Contrato da API JSON (`/api/*`): modelos pydantic de resposta e de corpo. Fonte única do contrato com a SPA.

Mudar um campo aqui é mudar o contrato: rode `painel web exportar-contrato` e versione `web/contrato/openapi.json`
(o teste `test_contrato_versionado_em_dia` falha enquanto o arquivo estiver desatualizado).

Os modelos de resposta leem os objetos dos serviços por atributo (`from_attributes`), sem copiar regra: a ordem, as
razões e os textos continuam nos serviços de cada feature. Datas: ISO 8601; instantes com fuso (UTC).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Relevancia = Literal["alta", "media", "baixa", "nao_se_aplica"]


class Modelo(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Erro(Modelo):
    """Corpo de todo erro da API."""

    erro: str = Field(description="sem_sessao | perfil | csrf | conflito | validacao | nao_encontrado | ...")
    mensagem: str
    entrar: str | None = Field(None, description="Só no 401: URL da entrada com o destino na SPA")
    campos: dict[str, str] | None = Field(None, description="Só no 422: campo → mensagem (`geral` = formulário)")


# ---- sessão e estado --------------------------------------------------------------------------------------


class Sessao(Modelo):
    nome: str
    primeiro_nome: str
    perfil: Literal["administradora", "leitura"]
    permissoes: list[str]
    csrf_token: str = Field(description="Enviar no cabeçalho X-CSRF-Token em todo POST")
    ambiente: str
    demo: bool = Field(description="Ambiente com dados fictícios (dev ou demo)")


class Atualizacao(Modelo):
    atualizado_em: datetime | None
    ha_fonte_com_falha: bool
    fontes_com_falha: int


class FonteSaude(Modelo):
    codigo: str
    nome: str
    papel: str
    estado: str = Field(description="ok | com_falha | suspensa | silenciosa | nunca_coletada")
    estado_rotulo: str
    ultimo_sucesso_em: datetime | None
    tipo_falha_atual: str | None
    falhas_consecutivas: int
    limiar_estourado: bool


class Saude(Modelo):
    total: int
    com_falha: int
    fontes: list[FonteSaude]


class Estado(Modelo):
    atualizacao: Atualizacao
    saude: Saude


# ---- itens do feed (004) ------------------------------------------------------------------------------------


class SugestaoIA(Modelo):
    atencao: str
    justificativa: str
    trechos: list[str]
    demo: bool


class ItemFeed(Modelo):
    item_id: str
    titulo: str
    papel: str
    fonte_nome: str | None
    fonte_orgao: str | None
    url_fonte: str | None
    capturado_em: datetime | None
    trilha: str
    publicado_em: datetime | None
    relevancia: Relevancia
    motivo_codigo: str
    motivo_texto: str
    data_referencia: date | None
    tipo_data: str | None
    dias_ate_data: int | None
    marcas: list[str]
    presumidos: list[str]
    sugestao_ia: SugestaoIA | None
    razoes: list[str] = Field(description="1 a 3 frases montadas por código; a principal primeiro")
    trechos: list[str] = Field(description="Até 2 citações literais da fonte")
    diagnostico_id: uuid.UUID | None
    diagnostico_estado: str | None


class Paginacao(Modelo):
    pagina: int
    por_pagina: int
    total: int
    paginas: int
    tem_anterior: bool
    tem_proxima: bool


class ContagensFeed(Modelo):
    alta: int
    media: int
    baixa: int
    nao_se_aplica: int
    sinalizacoes: int
    pendentes: int


class Tema(Modelo):
    codigo: str
    nome: str


class Feed(Modelo):
    aba: Literal["governo", "mercado"]
    tema: str | None
    temas: list[Tema] = Field(description="Temas do Perfil Fiscal vigente (opções do filtro)")
    principais: list[ItemFeed]
    baixa: list[ItemFeed]
    contagens: ContagensFeed
    paginacao: Paginacao


class Sinalizacao(Modelo):
    regra: str | None
    regra_texto: str | None
    relevancia_indicada: str | None
    data_referencia: date | None
    tipo_data: str | None
    dias_ate_data: int | None
    trecho_data: str | None
    pagina: int | None
    motivo_descarte: str | None


class ItemDescartado(Modelo):
    item_id: str
    avaliacao_id: str
    numero: int
    titulo: str
    papel: str
    fonte_nome: str | None
    camada: str
    motivo_codigo: str
    motivo: str
    motivo_texto: str
    regra: str | None
    termo: str | None
    trecho: str | None
    justificativa: str | None
    avaliado_em: datetime
    linha_de_base: bool
    sinalizacao: Sinalizacao | None
    relevancia: Relevancia


class Descartados(Modelo):
    sinalizados: list[ItemDescartado]
    descartados: list[ItemDescartado]
    paginacao: Paginacao


class Avaliacao(Modelo):
    id: uuid.UUID
    numero: int
    origem: str
    gatilho: str
    camada: str
    relevancia_camada: Relevancia
    relevancia_final: Relevancia
    motivo_principal: str
    justificativa: str | None
    data_referencia: date | None
    tipo_data_referencia: str | None
    trecho_data: str | None
    linha_de_base: bool
    estrutural: bool
    avaliado_em: datetime
    versoes: dict[str, str | int]


class Motivo(Modelo):
    codigo: str
    texto: str
    regra: str | None
    detalhe: str | None
    termo: str | None
    trecho: str | None
    pagina: int | None
    data: date | None


class DataClassificacao(Modelo):
    tipo: str
    data: date
    trecho: str | None
    pagina: int | None


class Classificacao(Modelo):
    numero: int
    tipo: str | None
    tipo_detalhe: str | None
    tributos: list[str]
    temas: list[str]
    vigencia_estado: str | None
    origem: str | None
    criado_em: datetime
    datas: list[DataClassificacao]


class VersaoAvaliacao(Modelo):
    numero: int
    origem: str
    gatilho: str
    camada: str
    relevancia_final: Relevancia
    motivo_principal: str
    justificativa: str | None
    ator: str
    criado_em: datetime


class DetalheItem(Modelo):
    item: ItemFeed
    avaliacao: Avaliacao
    motivos: list[Motivo]
    trechos_ia: list[str]
    classificacao: Classificacao
    historico: list[VersaoAvaliacao]
    sinalizacao: Sinalizacao | None
    sugestao_ia: SugestaoIA | None


class Reclassificar(BaseModel):
    """Corpo de `POST /api/itens/{id}/reclassificar`."""

    model_config = ConfigDict(extra="forbid")
    relevancia: Relevancia
    justificativa: str = Field(description="De 10 a 1000 caracteres (validado pela rota, mensagens em pt-BR)")
    numero_base: int = Field(ge=1, le=999_999_999, description="`avaliacao.numero` exibido (controle de conflito)")


class ConfirmarDescarte(BaseModel):
    """Corpo de `POST /api/itens/{id}/confirmar-descarte`."""

    model_config = ConfigDict(extra="forbid")
    avaliacao_id: uuid.UUID = Field(description="`avaliacao.id` exibido (controle de conflito)")
    justificativa: str = Field(description="De 10 a 1000 caracteres (validado pela rota, mensagens em pt-BR)")


class ResultadoDecisao(Modelo):
    mensagem: str
    item: DetalheItem | None


# ---- dashboard (008) ----------------------------------------------------------------------------------------


class LinhaPrioridade(Modelo):
    tipo: Literal["item", "diagnostico", "acao"]
    tipo_rotulo: str
    ref_id: str
    titulo: str
    href: str
    prazo: date | None
    tipo_prazo: str | None
    dias_ate_prazo: int | None
    atrasada: bool
    relevancia: str | None
    criado_em: datetime | None
    motivo: str
    status: str | None
    item_id: str | None
    item_href: str | None
    acompanhante: str | None
    em_avaliacao: bool
    demo: bool
    razoes: list[str]
    trecho: str | None
    origem_acao: str | None


class Prioridades(Modelo):
    linhas: list[LinhaPrioridade]
    total: int
    limite: int
    janela_dias: int
    aviso_acoes: str | None


class UltimoItem(Modelo):
    titulo: str
    href: str
    publicado_em: datetime | None


class CartaoTema(Modelo):
    codigo: str
    nome: str
    novidades: int
    em_avaliacao: int
    diag_pendentes: int
    ultimo: UltimoItem | None
    href_lista: str


class Temas(Modelo):
    cartoes: list[CartaoTema]
    recolhidos: list[CartaoTema]
    janela_dias: int


class ContagensResumoFeed(Modelo):
    alta: int
    media: int
    baixa: int
    em_avaliacao: int


class ItemResumo(Modelo):
    item_id: str
    titulo: str
    href: str
    relevancia: str | None
    em_avaliacao: bool
    sinal_buscar_ato: bool
    fonte_nome: str | None
    publicado_em: datetime | None


class ResumoFeed(Modelo):
    papel: Literal["governo", "mercado"]
    rotulo: str
    href: str
    contagens: ContagensResumoFeed
    linha_de_base: int
    itens: list[ItemResumo]


class Feeds(Modelo):
    governo: ResumoFeed
    mercado: ResumoFeed


class FilaRevisao(Modelo):
    vigencia_nao_identificada: int
    classificacao_pendente: int
    tipo_outro: int


class Pendencias(Modelo):
    fila: FilaRevisao
    linha_de_base_agrupada: int
    extracao_falhou: int
    diagnostico_falhou: int
    fontes_silenciosas: int
    fontes_suspensas: int
    links: dict[str, str | None]


class Dashboard(Modelo):
    hoje: date
    atualizacao: Atualizacao
    presumidos: list[str]
    prioridades: Prioridades
    temas: Temas
    feed: Feeds
    pendencias: Pendencias | None = Field(description="Só administradoras; leitura recebe null (D008-07)")
    saude: Saude


# ---- resumo do dia ------------------------------------------------------------------------------------------


class AcaoFrase(Modelo):
    rotulo: str
    href: str


class FonteFrase(Modelo):
    nome: str | None
    papel: str | None
    url: str | None
    capturado_em: datetime | None


class Frase(Modelo):
    tipo: Literal["item_novo", "tramitacao", "vigencia", "revisao", "acao", "alerta", "coleta"]
    tipos: list[str] = Field(description="Tipos juntados nesta frase (mesmo item); o primeiro é o `tipo`")
    texto: str
    por_que: str | None
    acao: AcaoFrase
    link: str | None
    fonte: FonteFrase | None
    trechos: list[str] = Field(description="Citações literais da fonte")
    urgencia: Literal["alta", "media", "baixa"]
    item_id: str | None = None


class Presumido(Modelo):
    id: str
    descricao: str


class ResumoDia(Modelo):
    saudacao: str
    nome: str
    gerado_em: datetime
    desde: datetime
    desde_ultima_visita: bool = Field(description="false: sem sessão anterior, janela padrão de 24 h")
    frases: list[Frase]
    ha_mais: bool
    total_frases: int
    vazio_texto: str | None
    presumidos: list[Presumido]
