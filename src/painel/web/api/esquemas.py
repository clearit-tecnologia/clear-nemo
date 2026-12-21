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
Efeito = Literal["positivo", "negativo", "misto", "neutro", "a_avaliar"]


class Modelo(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Erro(Modelo):
    """Corpo de todo erro da API."""

    erro: str = Field(description="sem_sessao | perfil | csrf | conflito | validacao | nao_encontrado | ...")
    mensagem: str
    entrar: str | None = Field(None, description="Só no 401 `sem_sessao`: URL da entrada (`/app/entrar`) com o destino")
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


class Entrada(Modelo):
    """`GET /api/sessao/entrada`: dados da tela de entrada. Com sessão, só `ja_autenticado` e `destino`."""

    ja_autenticado: bool
    destino: str = Field(description="Destino já saneado (só caminho interno); ir para ele depois de entrar")
    csrf: str | None = Field(None, description="Token CSRF de pré-sessão: enviar no X-CSRF-Token do POST /api/sessao")
    provedor: str | None = Field(None, description="Provedor de login (`teste` na fase A)")
    modo: Literal["usuario_senha"] | None = Field(None, description="Como entrar: formulário de usuário e senha")


class Entrar(BaseModel):
    """Corpo de `POST /api/sessao` (mesmos limites do formulário `POST /entrar`)."""

    model_config = ConfigDict(extra="forbid")
    usuario: str = Field("", max_length=200)
    senha: str = Field("", max_length=1024)
    destino: str = Field("/app", max_length=1024, description="Saneado no servidor (só caminho interno)")


class ResultadoEntrada(Modelo):
    destino: str = Field(description="Destino saneado: navegar para ele")


class ResultadoSaida(Modelo):
    entrar: str = Field(description="Tela de entrada, com o aviso de saída")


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


class Congresso(Modelo):
    """Proposição da Câmara ou do Senado: selo "Congresso — ainda não é norma" (CA008-15)."""

    situacao: str | None
    evento: str | None = Field(description="Último evento de tramitação relevante (texto da fonte)")
    evento_em: datetime | None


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
    natureza: str | None
    efeito: Efeito | None = Field(description="Só de item oficial com diagnóstico aprovado ou ajustado (CA008-14)")
    pendencias_efeito: list[str] = Field(description="Pendências do efeito `a_avaliar`")
    ato_oficial: Literal["encontrado", "buscando"] | None = Field(
        description="Só em fonte complementar: o ato oficial já foi encontrado ou ainda está sendo buscado (CA008-02)"
    )
    ato_oficial_item_id: str | None
    congresso: Congresso | None
    manchete: str | None = Field(
        default=None,
        description="Manchete do item (até 110 caracteres) escrita pela IA; números conferidos com o título e os "
        'trechos citados. Exibir com o rótulo "Resumo gerado pela IA"',
    )
    impacto: str | None = Field(
        default=None, description="1 ou 2 frases da IA sobre o que muda para a ClearIT (mesmo rótulo da manchete)"
    )
    manchete_origem: Literal["IA"] | None = Field(
        default=None, description='Sempre "IA" quando há manchete ou impacto; null quando não há'
    )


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
    fonte: str | None
    relevancia: Literal["alta", "media", "baixa"] | None
    efeito: Efeito | None = Field(description="Só no Feed Governo")
    fontes: list[Tema] = Field(description="Fontes com itens nesta aba (opções do filtro; `codigo` = código da fonte)")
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


class VersaoDocumento(Modelo):
    versao_id: int
    numero: int
    url: str = Field(description="Endereço do documento na fonte")
    sha256: str
    capturado_em: datetime
    tipo_mime: str | None
    tamanho: int | None
    href_original: str = Field(
        description="`/itens/{id}/versoes/{versao_id}/original` (HTML e tipos executáveis: anexo com sandbox)"
    )
    exibivel: bool = Field(description="O original abre na aba (PDF, texto, imagem); senão, baixa como arquivo")
    texto_href: str | None = Field(
        description="Visualizador do texto extraído desta versão na SPA (`/itens/{id}/texto?versao={v}`); "
        "`null` quando a versão não tem texto extraído (nem do documento inteiro, nem de todos os capítulos)"
    )


class DiagnosticoItem(Modelo):
    diagnostico_id: str
    estado_revisao: str | None
    href: str


class OrigemItem(Modelo):
    """Origem do item (spec 008 CA008-08): versões arquivadas (a mais recente primeiro) e o diagnóstico vigente."""

    versoes: list[VersaoDocumento]
    diagnostico: DiagnosticoItem | None


class DetalheItem(Modelo):
    item: ItemFeed
    avaliacao: Avaliacao
    motivos: list[Motivo]
    trechos_ia: list[str]
    classificacao: Classificacao
    historico: list[VersaoAvaliacao]
    sinalizacao: Sinalizacao | None
    sugestao_ia: SugestaoIA | None
    origem: OrigemItem
    url_documento: str | None = Field(
        description="Endereço do documento na fonte (versão mais recente); `null` sem documento arquivado. "
        "`item.url_fonte` continua sendo a página da fonte onde o item foi visto"
    )
    texto_href: str | None = Field(
        description="Visualizador do texto vigente do item na SPA (`/itens/{id}/texto`); `null` sem texto extraído. "
        "No texto compilado extraído só por capítulos, aparece quando todos os capítulos da versão vigente têm texto"
    )


class PaginaTexto(Modelo):
    n: int
    texto: str = Field(description="Texto puro extraído; a SPA mostra como texto, nunca como HTML")
    rotulo: str | None = Field(
        default=None,
        description="Só em `origem_texto='capitulos'`: rótulo e título do capítulo "
        "(ex.: `LIVRO I > TÍTULO I > CAPÍTULO I — DISPOSIÇÕES PRELIMINARES`); `null` nas demais",
    )


class VersaoTexto(Modelo):
    versao_id: int
    numero: int
    sha256_curto: str = Field(description="Primeiros 12 caracteres do SHA-256 do original")
    capturado_em: datetime
    href_original: str = Field(description="`/itens/{id}/versoes/{v}/original` (no capítulo, o item do documento)")


class CapituloTexto(Modelo):
    rotulo: str
    titulo: str


class TextoItem(Modelo):
    """`GET /api/itens/{id}/texto` (PRESUMIDO fis-d008-visualizador-texto): texto extraído, só texto puro."""

    item_id: str
    titulo: str
    fonte_codigo: str | None
    fonte_nome: str | None
    url_fonte: str | None = Field(description="Página da fonte onde o item foi visto")
    extracao_id: int = Field(description="Em `capitulos`, a extração mais recente entre as dos capítulos")
    origem_texto: Literal["documento", "capitulo", "capitulos", "metadados_item"] = Field(
        description="`capitulos`: lei inteira do texto compilado montada pelas extrações dos capítulos da versão "
        "(item-pai sem extração do documento inteiro), uma página por capítulo, na ordem do documento"
    )
    metodo: str = Field(description="html | xml_inlabs | pdf_texto | pdf_ocr | texto | tabela_*")
    extrator_versao: str
    extraido_em: datetime = Field(description="Em `capitulos`, a extração mais recente entre as dos capítulos")
    versao: VersaoTexto | None = Field(description="Versão do documento extraída; `null` em texto dos metadados")
    capitulo: CapituloTexto | None = Field(description="Capítulo do texto compilado (LC 214), quando for o caso")
    documento_url: str | None = Field(description="Endereço do documento na fonte (da versão extraída)")
    paginas: list[PaginaTexto]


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
    substitui_anterior: bool = Field(
        description='Diagnóstico que substitui outro aprovado ou ajustado: selo "substitui diagnóstico anterior"'
    )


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
    href_novidades: str = Field(description="A contagem leva à lista dos mesmos itens (`/temas/{codigo}`, CA008-20)")


class NovidadeTema(Modelo):
    item: ItemFeed
    versao_id: int | None = Field(description="Última versão do documento (manchete e proposição não têm)")
    versao_numero: int | None
    versao_capturada_em: datetime | None


class NovidadesTema(Modelo):
    """`/temas/{codigo}`: os itens contados no cartão do tema (últimos `janela_dias`)."""

    codigo: str
    nome: str
    hoje: date
    desde: date
    janela_dias: int
    atualizacao: Atualizacao
    itens: list[NovidadeTema]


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


class ItemPendencia(Modelo):
    item_id: str
    titulo: str
    href: str
    detalhe: str | None = Field(description="Motivo da fila (linha de base) ou a última falha registrada")


class PaginaPendencia(Modelo):
    """`/pendencias/{tipo}`: os itens contados numa linha do cartão de pendências (só administradoras)."""

    hoje: date
    atualizacao: Atualizacao
    tipo: str
    rotulo: str
    itens: list[ItemPendencia]


class DataLinha(Modelo):
    item_id: str
    titulo: str
    href: str
    tipo_data: str = Field(description="Tipo da data extraída pela 002 (vigencia, homologacao, producao, prazo)")
    tipo_rotulo: str
    data: date
    dias: int = Field(description="Dias de hoje até a data; negativo se já passou")
    trecho: str | None = Field(description="Trecho literal da fonte de onde a data saiu")


class ItemSemVigencia(Modelo):
    item_id: str
    titulo: str
    href: str


class LinhaDoTempo(Modelo):
    """Linha do tempo de vigências (CA008-05). No Dashboard só `proximos` (até 10); `/vigencias` traz tudo."""

    recentes: list[DataLinha]
    proximos: list[DataLinha]
    depois: list[DataLinha]
    nao_identificadas: list[ItemSemVigencia]
    total_proximos: int
    total_nao_identificadas: int
    janela_dias: int
    completo: bool


class PaginaVigencias(Modelo):
    """`/vigencias`: a linha do tempo completa."""

    hoje: date
    atualizacao: Atualizacao
    linha_do_tempo: LinhaDoTempo


class BeneficioZF(Modelo):
    codigo: str
    nome: str
    tributo: str
    status: str
    status_rotulo: str
    base_legal: str
    evidencia_verificada: str | None = Field(description="Conferência do trecho da evidência no texto (003)")
    href: str


class SugestaoZF(Modelo):
    beneficio_codigo: str
    beneficio_nome: str
    status_sugerido: str
    status_rotulo: str
    item_titulo: str | None
    item_href: str | None


class ZonaFranca(Modelo):
    """Bloco Zona Franca / Suframa (CA008-03): Mapa da 003, sugestões pendentes, itens da trilha e alterações da LC
    214 por capítulo (até `limite` de cada; os totais levam a `href_itens`)."""

    mapa_revisao: int | None
    beneficios: list[BeneficioZF]
    sugestoes: list[SugestaoZF]
    total_sugestoes: int
    itens: list[ItemResumo]
    total_itens: int
    alteracoes: list[ItemResumo]
    total_alteracoes: int
    limite: int
    href_mapa: str
    href_itens: str


class PaginaZonaFranca(Modelo):
    """`/zona-franca`: todos os itens contados no bloco."""

    hoje: date
    atualizacao: Atualizacao
    alteracoes: list[ItemResumo]
    itens: list[ItemResumo]


class AcaoPlano(Modelo):
    acao_id: str
    descricao: str
    href: str
    status: Literal["a_fazer", "em_andamento", "concluida", "cancelada"]
    status_rotulo: str
    executor: str | None
    acompanhante: str | None
    prazo: date | None
    situacao_prazo: str | None = Field(description="A da 006: no_prazo, lembrete_d3, vence_hoje, atrasada, escalar")
    atrasada: bool
    posicao: int | None
    comece_por_aqui: bool
    motivo: str | None


class PlanoAcao(Modelo):
    """Bloco Plano de ação (CA008-06): abertas na ordem sugerida da 006; `minhas`: as da pessoa logada como
    acompanhante. `por_status` conta todas as ações."""

    acoes: list[AcaoPlano]
    minhas: list[AcaoPlano]
    total_abertas: int
    total_minhas: int
    atrasadas: int
    por_status: dict[str, int]
    limite: int
    href: str
    href_minhas: str | None
    aviso: str | None


class SinalizadoResumo(Modelo):
    item_id: str
    titulo: str
    href: str
    data: date | None
    tipo_data: str | None
    tipo_rotulo: str
    dias: int | None = Field(description="Dias de hoje até a data sinalizada")
    relevancia_indicada: str | None


class ResumoDescartados(Modelo):
    """Bloco Descartados (recolhido): contagem e sinalizações de prazo (spec 004 §5.4)."""

    total: int
    total_sinalizados: int
    sinalizados: list[SinalizadoResumo]
    limite: int
    href: str


class PaginaPrioridades(Modelo):
    """`/prioridades`: a lista completa (sem o limite de 15 do bloco)."""

    hoje: date
    atualizacao: Atualizacao
    prioridades: Prioridades


class Dashboard(Modelo):
    hoje: date
    atualizacao: Atualizacao
    presumidos: list[str]
    prioridades: Prioridades
    temas: Temas
    feed: Feeds
    linha_do_tempo: LinhaDoTempo
    zona_franca: ZonaFranca
    plano_acao: PlanoAcao
    descartados: ResumoDescartados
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


class ContagensResumo(Modelo):
    """Contadas por consulta (não pelas frases), no mesmo retrato do resumo: "2 revisões · 12 alertas"."""

    revisoes_pendentes: int = Field(description="Pré-diagnósticos aguardando revisão")
    acoes_atrasadas: int = Field(description="Ações abertas com prazo antes de hoje")
    acoes_vencendo_7d: int = Field(description="Ações abertas com prazo de hoje até hoje + 7 dias")
    alertas_nao_lidos: int = Field(description="Alertas não lidos pela pessoa (sem os resumos diário e semanal)")
    normas_alta_novas: int = Field(
        description="Itens de relevância alta avaliados desde `desde`, fora da linha de base"
    )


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
    contagens: ContagensResumo


# ---- comuns da F2 -------------------------------------------------------------------------------------------


class VersaoHistorico(Modelo):
    """Linha do histórico de versões (correção = nova versão); a mais recente primeiro."""

    numero: int
    criado_em: datetime
    autor: str
    origem: str
    justificativa: str | None
    vigente: bool


class Opcao(Modelo):
    valor: str
    rotulo: str


class Destaque(Modelo):
    codigo: str = Field(
        description="baixa_confianca | a_avaliar | contrato_licitacao | requer_juridico | rn19 | vigencia"
    )
    texto: str


# ---- revisão (006) ------------------------------------------------------------------------------------------

EstadoRevisao = Literal["aguardando_revisao", "aprovado", "ajustado", "descartado"]


class LinhaRevisao(Modelo):
    id: str
    item_id: str
    titulo: str
    relevancia: str | None
    efeito: str
    nivel: str
    estado: EstadoRevisao
    destaques: list[Destaque]
    razoes: list[str] = Field(description="Até 3 frases, por código, do porquê de olhar este diagnóstico")
    criado_em: datetime
    href: str = Field(description="Tela atual da revisão (`/revisao/{id}`)")


class ListaRevisao(Modelo):
    diagnosticos: list[LinhaRevisao]
    estados: list[Opcao]


class DiagVersao(Modelo):
    numero: int
    origem: str
    criado_em: datetime
    adaptador: str | None
    modelo: str | None
    prompt_versao: int | None
    schema_versao: int | None
    perfil_versao: str | None
    regras_versao: str
    tentativas: int | None
    demo: bool


class DiagPrioridade(Modelo):
    nivel: str
    urgencia: str
    esforco: str
    justificativa: str
    data_referencia: date | None
    data_referencia_tipo: str | None
    presumido_id: str


class DiagAcao(Modelo):
    indice: int
    acao: str
    area_sugerida: str
    area_rotulo: str
    esforco: str
    prazo_data: date | None
    prazo_dias: int | None
    origem: str
    prazo_esgotado: bool


class DiagContorno(Modelo):
    alternativa: str
    riscos: str
    envolve: list[str]


class DiagJuridico(Modelo):
    requer: bool
    origem: Literal["categoria", "termo", "ia"] | None
    motivos: list[str]
    termos: list[str]
    destino: str
    presumido_id: str
    destino_presumido_id: str


class DiagFundamento(Modelo):
    ordem: int
    trecho: str
    fonte_nome: str | None
    item_titulo: str
    versao_documento: int | str = Field(description="Número da versão do documento ou `texto do item`")
    capturado_em: datetime | None
    pagina: int | None
    url: str | None


class DiagCampoAfetado(Modelo):
    chave: str
    operacao: str
    antes: str | None
    depois: str | None


class DiagBriefing(Modelo):
    o_que_mudou: str
    campos_afetados: list[DiagCampoAfetado]
    campos_origem: str | None
    homologacao: date | None = Field(description="null = não informado na NT")
    producao: date | None = Field(description="null = não informado na NT")
    prazo_pendente: bool
    texto_pronto: str


class DiagHistorico(Modelo):
    numero: int
    origem: str
    autor: str
    criado_em: datetime
    justificativa: str | None


class Diagnostico(Modelo):
    """O `diag` da 005 (`painel.diagnostico.consulta.detalhe`), o mesmo das telas Jinja."""

    id: str
    item_id: str
    item_titulo: str
    relevancia: str | None
    estado_revisao: EstadoRevisao
    versao: DiagVersao
    efeito: str
    efeito_rotulo: str
    pendencias_avaliacao: list[str]
    como_afeta: str
    prioridade: DiagPrioridade
    acoes: list[DiagAcao]
    contornos: list[DiagContorno]
    juridico: DiagJuridico
    confianca: float
    baixa_confianca: bool
    destaque_contrato: bool
    vigencia_pendente: bool
    fundamentos: list[DiagFundamento]
    briefing: DiagBriefing | None
    historico: list[DiagHistorico]


class DecisaoRevisao(Modelo):
    decisao: Literal["aprovado", "ajustado", "descartado"]
    justificativa: str
    ator: str
    decidido_em: datetime
    versao_decidida_id: uuid.UUID


class DetalheRevisao(Modelo):
    diag: Diagnostico
    decisao: DecisaoRevisao | None = Field(description="null enquanto aguarda revisão")
    versoes: list[VersaoHistorico]
    aguardando_juridico: bool = Field(description="CA006-14: contornos aguardam o jurídico (ação RN16 não concluída)")
    pode_decidir: bool = Field(description="Sem decisão e a sessão tem `revisar_diagnostico`")
    pode_gerar: bool = Field(description="A sessão tem `gerir_acoes` e o plano ainda não foi gerado")
    numero_base: int = Field(description="Enviar nas decisões (controle de conflito): versão vigente do diagnóstico")
    razoes: list[str] = Field(description='"Por que revisar": as mesmas frases da fila')
    destaques: list[Destaque]
    href: str


class DecidirRevisao(BaseModel):
    """Corpo de `POST /api/revisao/{id}/aprovar` e `/descartar`."""

    model_config = ConfigDict(extra="forbid")
    justificativa: str = Field(description="Mínimo configurado em `config/revisao.yaml` (10) e até 1000 caracteres")
    numero_base: int = Field(ge=1, le=999_999, description="`numero_base` exibido (controle de conflito)")


class AjustarRevisao(BaseModel):
    """Corpo de `POST /api/revisao/{id}/ajustar`: nova versão humana + decisão `ajustado`."""

    model_config = ConfigDict(extra="forbid")
    como_afeta: str = Field(description="Até 5000 caracteres; sem valor monetário")
    como_contornar: str = Field("", description="Uma alternativa por linha (até 5000 caracteres no total)")
    justificativa: str
    numero_base: int = Field(ge=1, le=999_999)


class ResultadoRevisao(Modelo):
    mensagem: str
    revisao: DetalheRevisao


class LinhaProposta(Modelo):
    """Linha pré-preenchida do plano (`painel.revisao.geracao.Linha`)."""

    i: int
    origem: Literal["ia", "regra_rn16", "regra_rn19"]
    indice: int | None = Field(description="Devolver como veio (identifica a linha sugerida)")
    descricao: str
    executor_area: str | None
    executor_nome: str | None
    acompanhante: str | None
    prazo: date | None
    esforco: str
    obrigatoria: bool = Field(description="RN16/RN19: não pode ser desmarcada")
    motivo_obrigatoria: str | None


class PropostaAcoes(Modelo):
    diagnostico_id: str
    item_titulo: str
    linhas: list[LinhaProposta]
    acompanhantes: list[Opcao] = Field(description="Administradoras (PRESUMIDO fis-d006-01)")
    areas: list[Opcao]
    esforcos: list[Opcao]
    presumidos: list[Presumido]


class LinhaEnviada(BaseModel):
    model_config = ConfigDict(extra="forbid")
    origem: Literal["ia", "regra_rn16", "regra_rn19"]
    indice: int | None = Field(None, ge=0, le=9999)
    incluir: bool = True
    descricao: str | None = None
    executor_area: str | None = None
    executor_nome: str | None = None
    acompanhante: str | None = None
    prazo: date | None = None
    esforco: Literal["baixo", "medio", "alto"] | None = None


class GerarAcoes(BaseModel):
    """Corpo de `POST /api/revisao/{id}/acoes`: as linhas propostas, editadas (as obrigatórias com `incluir`)."""

    model_config = ConfigDict(extra="forbid")
    justificativa: str
    linhas: list[LinhaEnviada] = Field(max_length=50)


class ResultadoGeracao(Modelo):
    mensagem: str
    acao_ids: list[str]
    href: str = Field(description="Tela atual do plano (`/acoes`)")


# ---- plano de ação (006) ------------------------------------------------------------------------------------

StatusAcao = Literal["a_fazer", "em_andamento", "concluida", "cancelada"]


class LinhaAcao(Modelo):
    id: str
    diagnostico_id: str
    item_id: str
    origem: str
    origem_rotulo: str
    descricao: str
    executor: str
    acompanhante: str
    prazo: date
    esforco: str
    status: StatusAcao
    situacao_prazo: str | None = Field(description="no_prazo | lembrete_d3 | vence_hoje | atrasada | escalar")
    destaque: str | None = Field(description='"Jurídico cancelado" (RN16 cancelada, D006-14)')
    exige_anexo: bool
    qtd_evidencias: int
    numero_base: int = Field(description="Versão vigente da ação: enviar nas mudanças (controle de conflito)")
    criada_em: datetime
    posicao: int | None = Field(description="Posição na ordem da regra (só abertas)")
    comece_por_aqui: bool
    motivo: str | None = Field(description="Motivo da posição, em pt-BR")
    href: str
    item_href: str
    diagnostico_href: str


class LadoSugestao(LinhaAcao):
    em_andamento: bool


class OrdemIA(Modelo):
    descricao: str


class SugestaoOrdem(Modelo):
    """Recomendação da IA sobre a ordem de início; nunca muda a ordem da lista (D006-13)."""

    justificativa: str
    gerada_em: datetime
    demo: bool
    diverge: bool
    por_prazo: LadoSugestao | None = Field(description="Ação da regra, quando diverge (lado a lado)")
    por_esforco: LadoSugestao | None = Field(description="Ação da IA, quando diverge (lado a lado)")
    ordem_ia: list[OrdemIA]


class ListaAcoes(Modelo):
    acoes: list[LinhaAcao] = Field(description="Abertas na ordem da regra, depois as encerradas")
    sugestao_ia: SugestaoOrdem | None
    acompanhantes: list[str] = Field(description="Acompanhantes em uso (opções do filtro)")
    estados: list[Opcao]
    pode_gerir: bool
    hoje: date
    presumidos: list[Presumido]


class Evidencia(Modelo):
    id: str
    tipo: Literal["arquivo", "link"]
    nome_original: str | None
    url: str | None
    descricao: str
    autor: str
    anexada_em: datetime
    sha256_curto: str | None
    sem_antivirus: bool
    sem_copia: bool
    href: str = Field(description="Download pela rota atual (`/acoes/{id}/evidencias/{ev}`); link → 303")


class LimitesEvidencia(Modelo):
    aceita: list[str]
    max_mb: int


class DetalheAcao(Modelo):
    acao: LinhaAcao
    versoes: list[VersaoHistorico]
    evidencias: list[Evidencia]
    transicoes: list[Literal["iniciar", "concluir", "cancelar"]]
    limites: LimitesEvidencia
    pode_gerir: bool


class MudarStatus(BaseModel):
    """Corpo de `POST /api/acoes/{id}/status`: só `em_andamento` (Iniciar ou "Começar por esta")."""

    model_config = ConfigDict(extra="forbid")
    status: Literal["em_andamento"]
    escolha: Literal["regra", "ia", "lista"] | None = Field(None, description="De onde veio o início")
    justificativa: str | None = None
    numero_base: int = Field(ge=1, le=999_999)


class EncerrarAcao(BaseModel):
    """Corpo de `POST /api/acoes/{id}/concluir` e `/cancelar`."""

    model_config = ConfigDict(extra="forbid")
    justificativa: str
    numero_base: int = Field(ge=1, le=999_999)


class CorpoEvidencia(BaseModel):
    """`multipart/form-data` de `POST /api/acoes/{id}/evidencias` (CSRF no cabeçalho, nunca no corpo)."""

    tipo: Literal["arquivo", "link"]
    arquivo: bytes | None = Field(None, json_schema_extra={"format": "binary"}, description="Quando `tipo=arquivo`")
    url: str | None = Field(None, description="Quando `tipo=link`: https://, até 2000 caracteres")
    descricao: str = Field(description="O que a evidência comprova (até 1000 caracteres)")


class ResultadoAcao(Modelo):
    mensagem: str
    acao: DetalheAcao


# ---- alertas (009) ------------------------------------------------------------------------------------------


class EntregaAlerta(Modelo):
    canal: str
    resultado: str
    canal_rotulo: str
    resultado_rotulo: str


class RefAlerta(Modelo):
    id: str
    titulo: str


class Alerta(Modelo):
    id: str
    tipo: str
    tipo_rotulo: str
    categoria: str
    prioridade: str | None
    marcas: list[str]
    titulo: str
    resumo: str | None
    criado_em: datetime
    lido: bool
    para_nome: str | None
    qtd_itens: int
    continuacao_de: RefAlerta | None
    entregas: list[EntregaAlerta]
    link: str | None = Field(description="Tela atual (`/itens/...`, `/revisao/...`, `/acoes/...`)")
    link_rotulo: str | None
    previa: bool
    href: str = Field(description="Tela atual do alerta (`/alertas/{id}`)")


class ResumoAlerta(Modelo):
    id: str
    tipo_rotulo: str
    titulo: str
    criado_em: datetime
    previa: bool
    href: str


class ContagemAlertas(Modelo):
    nao_lidos: int
    total: int


class ListaAlertas(Modelo):
    falhas_envio: list[str] = Field(default_factory=list)
    alertas: list[Alerta]
    contagem: ContagemAlertas
    resumos: list[ResumoAlerta] = Field(description="Prévias dos resumos diário e semanal (as 6 mais recentes)")
    tipos: list[Opcao]
    pagina: int
    tem_proxima: bool
    presumidos: list[Presumido]


class ItemAlerta(Modelo):
    titulo: str
    link: str
    data_referencia: date | None
    trilha: str | None


class Continuacao(Modelo):
    id: str
    titulo: str
    criado_em: datetime
    href: str


class LinkBloco(Modelo):
    rotulo: str
    href: str = Field(description="Só caminho do painel (`/...`) ou https://")


class ItemBloco(Modelo):
    texto: str
    href: str | None
    detalhe: str | None


class CampoBloco(Modelo):
    rotulo: str
    valor: str


class SecaoBloco(Modelo):
    titulo: str
    paragrafos: list[str]
    itens: list[ItemBloco]


class CorpoBlocos(Modelo):
    """O corpo do e-mail em blocos de texto puro, para o front exibir sem injetar HTML."""

    titulo: str
    paragrafos: list[str]
    campos: list[CampoBloco]
    link: LinkBloco | None
    secoes: list[SecaoBloco]
    rodape: str | None


class DetalheAlerta(Modelo):
    alerta: Alerta
    itens: list[ItemAlerta] = Field(description="Itens agrupados (só quando o alerta junta mais de um)")
    continuacoes: list[Continuacao]
    corpo_blocos: CorpoBlocos | None = Field(description="Use este para exibir o corpo")
    corpo_html: str | None = Field(
        description=(
            "SÓ PARA A PRÉVIA do e-mail, como o e-mail sai. Gerado pelo servidor com autoescape e sem `style`, mas "
            "o front NÃO deve injetá-lo no DOM do app (`dangerouslySetInnerHTML`): exiba `corpo_blocos`; se precisar "
            "da prévia fiel, use um `<iframe sandbox>` sem `allow-scripts` com `srcdoc`."
        )
    )


class FiltrosAlertas(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tipo: str | None = Field(None, description="Um dos `tipos` da lista")


class MarcarLidos(BaseModel):
    """Corpo de `POST /api/alertas/marcar-lidos`: `ids` OU `filtros`; sem os dois, marca todos os não lidos."""

    model_config = ConfigDict(extra="forbid")
    ids: list[uuid.UUID] | None = Field(None, max_length=200)
    filtros: FiltrosAlertas | None = None


class ResultadoMarcacao(Modelo):
    mensagem: str
    marcados: int
    nao_lidos: int


# ---- chatbot (007) ------------------------------------------------------------------------------------------


class Pergunta(BaseModel):
    """Corpo de `POST /api/chat/perguntas`. CPF/CNPJ são mascarados antes de buscar e de gravar (D007-08)."""

    model_config = ConfigDict(extra="forbid")
    pergunta: str = Field(description="Até 1000 caracteres (validado pelo serviço)")


class FraseChat(Modelo):
    texto: str
    citacoes: list[int] = Field(description="`n` das citações")


OrigemCitacao = Literal["norma", "diagnostico"]


class CitacaoChat(Modelo):
    n: int
    origem: OrigemCitacao = Field(description="norma (texto oficial) | diagnostico (diagnóstico aprovado, 005/006)")
    fonte_nome: str
    titulo: str
    item_href: str = Field(description="Norma: `/itens/{item}`; diagnóstico: `/revisao/{diagnostico}`")
    versao_numero: int | None = Field(description="Número da versão do documento (só norma com documento)")
    versao_hash: str | None = Field(description="12 primeiros caracteres do SHA-256 da versão")
    versao_href: str | None = Field(description="Original arquivado: `/itens/{item}/versoes/{versao}/original`")
    texto_href: str | None = Field(
        default=None,
        description="Texto arquivado (norma com extração): `/itens/{item}/texto?extracao={id}`; diagnóstico: null",
    )
    vigente: bool = Field(description="Sempre true: só a versão vigente é citada (D007-21)")
    capturado_em: datetime | None = Field(description="Norma: captura da versão; diagnóstico: data da aprovação")
    pagina: int | None
    trecho: str
    rotulo: str | None = Field(description='Diagnóstico: "Diagnóstico aprovado por <usuária> em <dd/mm/aaaa>"')


class RespostaChat(Modelo):
    resultado: str = Field(
        description="respondida | sem_base_limiar | sem_base_modelo | substituida_citacao | substituida_calculo | "
        "tabela_svrs | erro | cancelada; no histórico também recusada_fila_cheia | recusada_em_andamento "
        "(sem_base_oficial só no histórico da demo de 01/12)"
    )
    mensagens_fixas: list[str]
    link_svrs: str | None
    frases: list[FraseChat]
    citacoes: list[CitacaoChat]
    total_ms: int


class MascarasPergunta(Modelo):
    """Quantos trechos de cada tipo foram mascarados na pergunta (D007-08, D007-18); nunca o valor."""

    cnpj: int
    cpf: int
    cliente_publico: int
    cliente_privado: int
    fornecedor: int


class ResultadoPergunta(Modelo):
    pergunta: str = Field(description="A pergunta já mascarada (CPF/CNPJ e nomes), como foi gravada")
    resposta: RespostaChat
    mascaras: MascarasPergunta
    modo_demo: bool = Field(description="Gerador extrativo: resposta montada dos trechos, sem IA generativa")
    aviso_independente: str


class PerguntaGravada(ResultadoPergunta):
    """`GET /api/chat/perguntas/{id}`: uma pergunta já respondida, relida do histórico (só a dona). As citações
    trazem o texto do trecho gravado; `resposta.resultado` pode ser também `cancelada` ou `recusada_*`."""

    pergunta_id: uuid.UUID


# ---- chatbot: fila, streaming e cancelamento (007, lote 2) ---------------------------------------------------


class ErroChat(Erro):
    """Recusa de pergunta (429) ou chatbot indisponível (503). `erro`: `fila_cheia` | `pergunta_em_andamento` (429);
    `armazenamento` | `fonte_referencia` | `encerrando` (503). Na recusa, a pergunta fica registrada no histórico (até
    `fila.max_recusas_gravadas_por_minuto` por usuária; acima disso, 429 sem registro e sem `pergunta_id`)."""

    pergunta_id: uuid.UUID | None = Field(
        None, description="429: id do registro da pergunta recusada (ausente acima do limite de recusas gravadas)"
    )
    em_andamento_id: uuid.UUID | None = Field(
        None, description="429 `pergunta_em_andamento`: a pergunta da usuária que ainda está na fila ou em geração"
    )


class PerguntaCancelada(Modelo):
    estado: Literal["cancelada"]


class ErroCancelamento(Erro):
    """409 `ja_terminou`: a pergunta já tinha resposta pronta; `estado` traz o resultado gravado."""

    estado: str | None = None


class FilaChatEstado(Modelo):
    gerando: bool = Field(description="Há resposta sendo gerada agora")
    aguardando: int = Field(description="Perguntas aguardando (sem contar a em geração)")
    limite: int = Field(description="Máximo de perguntas aguardando (D007-09)")


class MinhaPerguntaChat(Modelo):
    pergunta_id: uuid.UUID
    posicao: int = Field(description="0 = em geração; 1 = a próxima")


class EstadoChat(Modelo):
    ia: Literal["ok", "indisponivel", "demo"] = Field(
        description="demo = gerador extrativo; indisponivel = última verificação ou geração falhou"
    )
    fila: FilaChatEstado
    minha: MinhaPerguntaChat | None = Field(description="Pergunta da usuária aguardando ou em geração")


class EventoRecebida(Modelo):
    pergunta_id: uuid.UUID
    pergunta: str = Field(description="Já mascarada")
    mascaras: MascarasPergunta
    aviso_independente: str
    aviso_apos_s: int = Field(description="Mostrar o aviso de espera (com cancelar) depois deste tempo")
    modo_demo: bool


class EventoFila(Modelo):
    posicao: int = Field(description="0 = em geração; 1 = a próxima. Enviado a cada mudança")


class EventoDocumentos(Modelo):
    citacoes: list[CitacaoChat] = Field(description="Documentos encontrados, antes da resposta")


class EventoGerando(Modelo):
    pass


class EventoFrase(Modelo):
    i: int = Field(description="Ordem da frase (0, 1, ...)")
    texto: str
    citacoes: list[int]


class EventoSubstituir(Modelo):
    """As frases já mostradas devem ser apagadas: a resposta foi substituída (CA007-03)."""

    resultado: str
    mensagens_fixas: list[str]


class EventoFim(Modelo):
    resultado: str
    resposta: RespostaChat
    pergunta_id: uuid.UUID


class EventoCancelada(Modelo):
    por: Literal["usuaria", "desconexao", "encerramento"]
    fase: Literal["fila", "busca", "geracao"]


class EventoErro(Modelo):
    codigo: Literal["ia_indisponivel", "ia_timeout", "interno"]
    mensagem: str


class EventosFluxoChat(Modelo):
    """Documentação dos eventos de `POST /api/chat/perguntas/fluxo` (`text/event-stream`). Cada evento vem como
    `id: <n>`, `event: <nome>` e `data: <JSON>`; o campo abaixo com o nome do evento descreve o JSON. Terminais: `fim`,
    `cancelada`, `erro`. Linhas `: ping` são só batimento."""

    recebida: EventoRecebida | None = None
    fila: EventoFila | None = None
    documentos: EventoDocumentos | None = None
    gerando: EventoGerando | None = None
    frase: EventoFrase | None = None
    substituir: EventoSubstituir | None = None
    fim: EventoFim | None = None
    cancelada: EventoCancelada | None = None
    erro: EventoErro | None = None


class FonteHistoricoChat(Modelo):
    """Trecho recuperado para a pergunta, sem o texto (versão antiga e diagnóstico substituído continuam aqui)."""

    n: int
    origem: OrigemCitacao
    titulo: str
    fonte_nome: str
    item_href: str
    versao_numero: int | None
    versao_hash: str | None
    versao_href: str | None
    texto_href: str | None = None
    capturado_em: datetime | None
    pagina: int | None
    citado: bool
    rotulo: str | None


class LinhaHistoricoChat(Modelo):
    id: uuid.UUID
    criado_em: datetime
    ator_nome: str | None
    perfil: str | None
    pergunta: str
    resultado: str
    n_citacoes: int
    mensagens_fixas: list[str]
    frases: list[FraseChat]
    link_svrs: str | None
    modelo: str | None
    prompt_versao: int | None
    config_sha256: str = Field(description="SHA-256 de config/chatbot.yaml (versão dos limiares de busca)")
    fontes: list[FonteHistoricoChat]


class HistoricoChat(Modelo):
    linhas: list[LinhaHistoricoChat]
    pagina: int
    tem_proxima: bool
    escopo: Literal["proprio", "global"] = Field(description="proprio: só as suas perguntas; global: auditoria")


# ---- referências (003), 20/12/2026 ---------------------------------------------------------------------------
# Tabelas de referência (clientes públicos e fornecedores): situação, resumo agregado para a IA, cargas de CSV
# (proposta → decisão), pendências e registros vigentes. CNPJ e razão social só em `RegistroReferencia`
# (`VER_REFERENCIA_INDIVIDUAL`); erros por linha, idem (`DetalheCargaReferencia.erros_linha` = null sem ela).

TabelaReferencia = Literal["clientes_publicos", "fornecedores"]


class SeloReferencia(Modelo):
    rotulo: str
    tom: Literal["ok", "aviso", "erro", "info", "neutro"]


class TabelaReferenciaInfo(Modelo):
    codigo: TabelaReferencia
    rotulo: str
    cabecalhos: str = Field(description="Cabeçalho esperado do CSV, separado por vírgula")


class SituacaoTabelaReferencia(Modelo):
    tabela: TabelaReferencia
    rotulo: str
    atualizado_em: datetime | None = Field(description="Aprovação mais recente; null: sem carga aprovada")
    href: str | None = Field(description="Registros (`/referencias/tabelas/{t}`); null sem VER_REFERENCIA_INDIVIDUAL")


class CargaReferencia(Modelo):
    """Carga (sem linhas): contagens, validação e decisão. Não traz CNPJ nem razão social."""

    id: int
    tabela: str
    tabela_rotulo: str
    numero: int
    criado_em: datetime | None
    resultado: str = Field(description="aguardando_aprovacao | rejeitada")
    resultado_selo: SeloReferencia
    motivo_rejeicao: str | None
    aceitas: int
    rejeitadas: int
    pendencias: int
    decisao: str | None = Field(description="aprovada | recusada | null (sem decisão)")
    decisao_selo: SeloReferencia | None
    autor: str | None
    href: str = Field(description="Tela atual da carga (`/referencias/cargas/{id}`)")


class ResumoReferenciaApi(Modelo):
    """`painel.referencia.resumo.ResumoReferencia`: contagens inteiras ou faixas `menos_de_<k>`/`entre_<a>_e_<b>`."""

    versao: str
    k_minimo: int
    atualizado_em: date | None
    total_clientes: int | str
    clientes_por_esfera: dict[str, int | str]
    esferas_por_uf: dict[str, list[str]]
    total_fornecedores: int | str
    fornecedores_por_regime: dict[str, int | str]
    compras_por_regime_pct: dict[str, str] | None = Field(description="Percentuais em texto decimal (\"12.50\")")
    pendencias: dict[str, int | str]


class PainelReferencias(Modelo):
    situacao: list[SituacaoTabelaReferencia]
    cargas: list[CargaReferencia] = Field(description="As 50 mais recentes, da mais nova para a mais antiga")
    resumo: ResumoReferenciaApi | None = Field(description="null se a fonte das tabelas estiver indisponível")
    resumo_texto: str | None = Field(description="O texto exato que a IA recebe")
    fonte_indisponivel: bool
    tabelas: list[TabelaReferenciaInfo]
    max_mb: int = Field(description="Limite do arquivo CSV")
    pode_upload: bool
    pode_individual: bool
    presumidos: list[Presumido]


class ComparacaoCarga(Modelo):
    """Totais exatos da proposta contra a vigente (não vão para a IA)."""

    proposta: int
    vigentes: int
    incluidos: int
    alterados: int
    inalterados: int
    ausentes: int
    queda_pct: float = Field(description="Queda se remover os ausentes")
    acima_do_limite: bool = Field(description="queda_pct > limite_queda_pct")


class ErroLinhaCarga(Modelo):
    linha: int
    coluna: str | None
    codigo: str | None
    mensagem: str


class DetalheCargaReferencia(Modelo):
    carga: CargaReferencia
    comparacao: ComparacaoCarga | None
    erros_linha: list[ErroLinhaCarga] | None = Field(description="null sem VER_REFERENCIA_INDIVIDUAL (dado individual)")
    limite_queda_pct: float
    pode_decidir: bool = Field(description="Perfil com UPLOAD_REFERENCIA (a carga ainda precisa estar aguardando)")


class CorpoCargaReferencia(BaseModel):
    """`multipart/form-data` de `POST /api/referencias/cargas` (CSRF no cabeçalho, nunca no corpo)."""

    tabela: TabelaReferencia
    arquivo: bytes = Field(json_schema_extra={"format": "binary"}, description="CSV até 5 MB")
    justificativa: str | None = Field(None, description="Observação opcional (até 1000 caracteres)")


class ResultadoCargaReferencia(Modelo):
    mensagem: str
    carga: DetalheCargaReferencia


class DecidirCarga(BaseModel):
    """Corpo de `POST /api/referencias/cargas/{id}/decisao`."""

    model_config = ConfigDict(extra="forbid")
    decisao: Literal["aprovada", "recusada"]
    justificativa: str | None = None
    remover_ausentes: bool = False
    confirmar_queda: bool = Field(False, description="Obrigatório para aprovar com queda acima do limite ou remoção")


class PendenciaReferencia(Modelo):
    tipo: str
    rotulo: str
    descricao: str
    quantidade: int


class PendenciasReferencia(Modelo):
    pendencias: list[PendenciaReferencia]


class RegistroReferencia(Modelo):
    """Dado individualizado (CNPJ formatado e razão social): só com VER_REFERENCIA_INDIVIDUAL."""

    cnpj: str
    razao_social: str
    esfera: str | None = None
    esfera_rotulo: str | None = None
    uf: str | None = None
    regime: str | None = None
    regime_rotulo: str | None = None
    pendencia: str | None = Field(description="Texto do selo de pendência; null se o registro está completo")


class RegistrosReferencia(Modelo):
    tabela: TabelaReferencia
    rotulo: str
    so_pendentes: bool
    linhas: list[RegistroReferencia] = Field(description="Até `limite` registros")
    limite: int


# ---- perfil e mapa (003), 20/12/2026 -------------------------------------------------------------------------
# Perfil Fiscal (`/api/perfil`) e Mapa de Benefícios (`/api/mapa`): o que as telas Jinja `perfil/*` e `mapa/*`
# mostravam, com os rótulos das macros (`componentes/referencia.html`) vindos na própria resposta.


class OpcaoStatusBeneficio(Opcao):
    tom: Literal["ok", "aviso", "erro", "info", "neutro"] = Field(description="Tom do selo do status")


class RotulosPerfil(Modelo):
    """Rótulos de exibição (código → texto) do Perfil Fiscal e do histórico."""

    secoes: dict[str, str] = Field(description="empresa | operacoes | temas | exclusoes | trilha_zona_franca")
    regimes: dict[str, str]
    documentos: dict[str, str] = Field(description="Documento fiscal das operações (nfe, nfse, ...)")
    origens: dict[str, str] = Field(description="Origem de uma versão no histórico (humano, sistema, ia, regra)")


class PerfilInteresseSimples(Modelo):
    emissao: Literal["interessa", "nao_interessa"]
    recebimento: Literal["interessa", "nao_interessa"]


class PerfilEmpresa(Modelo):
    """Só leitura (texto aprovado pelo fiscal)."""

    regime: str
    optante_simples: bool
    simples: PerfilInteresseSimples
    matriz_uf: str
    texto: str


class PerfilOperacao(Modelo):
    codigo: str
    documento: str
    descricao: str


class PerfilTema(Modelo):
    codigo: str
    nome: str
    ativo: bool
    palavras_chave: list[str]


class PerfilExclusao(Modelo):
    codigo: str
    nome: str
    palavras_chave: list[str]


class PerfilTrilha(Modelo):
    termos: list[str]


class DocumentoPerfil(Modelo):
    versao_formato: int
    aprovado_pelo_fiscal: bool = Field(description="false: mostrar o aviso 'Palavras-chave aguardando aprovação'")
    empresa: PerfilEmpresa
    operacoes: list[PerfilOperacao]
    temas: list[PerfilTema]
    exclusoes: list[PerfilExclusao]
    trilha_zona_franca: PerfilTrilha


class VigentePerfil(Modelo):
    numero: int
    criado_em: datetime
    autor: str
    justificativa: str | None


class VersaoPerfil(VersaoHistorico):
    href: str = Field(description="Tela da versão (`/perfil/versoes/{n}`); na API: `/api/perfil/versoes/{n}`")


class PaginaPerfil(Modelo):
    """`GET /api/perfil`: versão vigente, histórico (a mais nova primeiro) e se a pessoa pode editar."""

    documento: DocumentoPerfil
    vigente: VigentePerfil | None
    versoes: list[VersaoPerfil]
    pode_editar: bool
    secoes_editaveis: list[str] = Field(
        description="temas | exclusoes | trilha_zona_franca (empresa e operações: só leitura)"
    )
    presumidos: list[Presumido]
    rotulos: RotulosPerfil


class VersaoPerfilDetalhe(Modelo):
    """`GET /api/perfil/versoes/{n}`: versão histórica, só leitura."""

    numero: int
    documento: DocumentoPerfil
    secoes_alteradas: list[str] = Field(description="Seções que mudaram em relação à versão anterior")
    presumidos: list[Presumido]
    rotulos: RotulosPerfil


class TemaEdicao(BaseModel):
    model_config = ConfigDict(extra="forbid")
    codigo: str = Field(max_length=100, description="Tema existente (tema não é criado nem removido por aqui)")
    ativo: bool
    palavras_chave: list[str] = Field(description="Uma por item (linhas vazias ignoradas); até 10000 caracteres")


class ExclusaoEdicao(BaseModel):
    model_config = ConfigDict(extra="forbid")
    codigo: str = Field(max_length=100, description="Código existente ou novo (novo: até 60, minúsculas, dígitos e _)")
    nome: str = Field(max_length=200)
    palavras_chave: list[str] = Field(description="Uma por item (linhas vazias ignoradas); até 10000 caracteres")


class EditarSecaoPerfil(BaseModel):
    """Corpo de `POST /api/perfil/secoes/{secao}`: só o campo da seção do caminho (`temas`, `exclusoes` ou `termos`).

    - `temas`: todos os temas do perfil (só `ativo` e `palavras_chave` mudam);
    - `exclusoes`: a lista completa (remover = omitir; código novo = exclusão nova);
    - `termos`: os termos da trilha Zona Franca.
    """

    model_config = ConfigDict(extra="forbid")
    numero_base: int = Field(ge=0, le=999_999_999, description="Versão vigente exibida (controle de conflito)")
    justificativa: str = Field(description="Obrigatória, até 1000 caracteres")
    temas: list[TemaEdicao] | None = None
    exclusoes: list[ExclusaoEdicao] | None = None
    termos: list[str] | None = None


class ResultadoPerfil(Modelo):
    mensagem: str
    perfil: PaginaPerfil


class BeneficioMapa(Modelo):
    codigo: str
    nome: str
    tributo: str
    operacao: str
    regiao: list[str]
    status: str
    status_rotulo: str
    base_legal: str
    substituido_por: str | None
    evidencia_verificada: str | None = Field(description="Conferência do trecho da evidência no texto (003)")
    sem_extracao: bool = Field(description="Evidência em item sem extração de texto (selo 'Sem extração de texto')")
    href: str = Field(description="`/mapa/beneficios/{codigo}`; na API: `/api/mapa/beneficios/{codigo}`")


class SugestaoMapa(Modelo):
    id: uuid.UUID
    beneficio_codigo: str
    beneficio_href: str
    status_sugerido: str
    status_rotulo: str
    trecho: str = Field(description="Trecho citado pela IA (vai como `evidencia_trecho` na decisão)")
    item_id: uuid.UUID | None = Field(description="Item citado (vai como `evidencia_item_id` na decisão)")
    item_titulo: str | None
    item_href: str | None = Field(description="`/itens/{id}` só quando o item tem avaliação; senão null")
    criado_em: datetime


class PaginaMapa(Modelo):
    """`GET /api/mapa`: Mapa vigente e sugestões da IA aguardando decisão."""

    revisao: int
    sha256: str
    beneficios: list[BeneficioMapa]
    sugestoes: list[SugestaoMapa]
    pode_alterar: bool
    status_opcoes: list[OpcaoStatusBeneficio]
    presumidos: list[Presumido]


class ItemOficial(Modelo):
    id: uuid.UUID
    titulo: str | None
    publicado_em: datetime | None


class OpcaoBeneficio(Modelo):
    codigo: str
    nome: str


class LimitesBeneficio(Modelo):
    evidencia_trecho: int
    base_legal: int
    justificativa: int


class DetalheBeneficio(Modelo):
    """`GET /api/mapa/beneficios/{codigo}`: benefício, histórico e o que o formulário de status precisa."""

    beneficio: BeneficioMapa
    historico: list[VersaoHistorico] = Field(description="Justificativa prefixada com o status: '[extinto] ...'")
    itens_oficiais: list[ItemOficial] = Field(description="Itens de fonte oficial para a evidência (30 mais recentes)")
    substitutos: list[OpcaoBeneficio] = Field(description="Outros benefícios do Mapa (opções de 'Substituído por')")
    status_opcoes: list[OpcaoStatusBeneficio]
    pode_alterar: bool
    limites: LimitesBeneficio
    presumidos: list[Presumido]


class MudarStatusBeneficio(BaseModel):
    """Corpo de `POST /api/mapa/beneficios/{codigo}/status`. Evidência (item oficial + trecho literal) é exigida pelo
    serviço, exceto para voltar a `em_duvida`; `substituido_por` é obrigatório com `substituido`."""

    model_config = ConfigDict(extra="forbid")
    status: str = Field(max_length=30, description="mantido | alterado | extinto | substituido | em_duvida")
    justificativa: str = Field(description="Obrigatória, até 1000 caracteres")
    evidencia_item_id: str | None = Field(None, max_length=64, description="UUID de um item de `itens_oficiais`")
    evidencia_trecho: str | None = Field(None, max_length=2000, description="Trecho literal do item")
    base_legal: str | None = Field(None, max_length=500)
    substituido_por: str | None = Field(None, max_length=100, description="Código de outro benefício do Mapa")


class DecidirSugestao(BaseModel):
    """Corpo de `POST /api/mapa/sugestoes/{id}/decisao`: a evidência é a da própria sugestão (`item_id`, `trecho`)."""

    model_config = ConfigDict(extra="forbid")
    decisao: str = Field(max_length=20, description="aceitar | recusar")
    justificativa: str = Field(description="Obrigatória, até 1000 caracteres")
    evidencia_item_id: str | None = Field(None, max_length=64)
    evidencia_trecho: str | None = Field(None, max_length=2000)
    substituido_por: str | None = Field(None, max_length=100, description="Ao aceitar uma sugestão `substituido`")


class ResultadoBeneficio(Modelo):
    mensagem: str
    beneficio: DetalheBeneficio


class ResultadoMapa(Modelo):
    mensagem: str
    mapa: PaginaMapa


# ---- fim: perfil e mapa (003) ---------------------------------------------------------------------------------
