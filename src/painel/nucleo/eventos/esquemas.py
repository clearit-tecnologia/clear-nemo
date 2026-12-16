"""Esquemas versionados dos eventos (plano 001 §6).

Cada tipo tem categoria e versão fixas. Mudança incompatível = nova versão do esquema.
Eventos `operacional` e `seguranca` têm esquema fechado e nunca carregam texto de norma nem
dado de cliente/fornecedor (Princípio 10).
"""

from __future__ import annotations

from datetime import date, datetime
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


Processo = Literal["coletor", "vigia", "trabalhador:consumidor", "trabalhador:geral", "trabalhador:ia", "despachante"]


class ProcessoParado(Evento):
    tipo = "coleta.processo_parado"
    categoria = "operacional"
    processo: Processo
    ultimo_batimento_em: datetime | None


class ProcessoRetomado(Evento):
    """Plano 009 §2.3: encerra o episódio aberto por `coleta.processo_parado` (o vigia publica)."""

    tipo = "coleta.processo_retomado"
    categoria = "operacional"
    processo: Processo
    parado_desde: datetime | None
    voltou_em: datetime


class FilaAtrasada(Evento):
    tipo = "fila.atrasada"
    categoria = "operacional"
    fila: Literal["ia", "geral"]
    pendentes: int
    idade_mais_antigo_min: float
    limiar_min: float
    trabalho_mais_antigo_id: int


class FilaNormalizada(Evento):
    """Plano 009 §2.3: encerra o episódio aberto por `fila.atrasada` (o vigia publica)."""

    tipo = "fila.normalizada"
    categoria = "operacional"
    fila: Literal["ia", "geral"]
    pendentes: int
    atrasada_desde: datetime
    voltou_em: datetime


# ---- alertas (feature 009, plano 009 §2.3) — sem conteúdo nem destinatário ---------------------------------

CanalAlerta = Literal["arquivo", "email_graph", "teams_workflows"]


class CanalFalhou(Evento):
    """Falha definitiva de envio num canal (CA009-05): vai à equipe ClearAI pelo outro canal."""

    tipo = "alertas.canal_falhou"
    categoria = "operacional"
    canal: CanalAlerta
    lista: Literal["fiscal", "equipe_clearai"]
    codigo: str | None
    tentativas: int
    falhou_em: datetime


class CanalNormalizado(Evento):
    tipo = "alertas.canal_normalizado"
    categoria = "operacional"
    canal: CanalAlerta
    lista: Literal["fiscal", "equipe_clearai"]
    falhou_desde: datetime
    voltou_em: datetime


class BloqueadoPrivacidade(Evento):
    """O corpo de um alerta foi barrado pela `GuardaPrivacidade` (P4). Só o tipo de origem, nunca o texto."""

    tipo = "alertas.bloqueado_privacidade"
    categoria = "operacional"
    tipo_origem: str
    tipo_alerta: str
    ocorrencias: int
    bloqueado_em: datetime


class SemRota(Evento):
    """Evento sem regra no `regras.py` (P5: falha alta, nunca "envia para todos")."""

    tipo = "alertas.sem_rota"
    categoria = "operacional"
    tipo_origem: str
    evento_id: int
    ocorrido_em: datetime


# ---- classificação (feature 002, plano 002 §6.2) ------------------------------------------


class TextoExtraido(Evento):
    tipo = "classificacao.texto_extraido"
    categoria = "conteudo"
    item_id: str
    extracao_id: int
    documento_versao_id: int | None
    capitulo_versao_id: int | None = None  # plano 007
    papel: Literal["oficial", "complementar"]
    paginas: int
    metodo: str


class ExtracaoFalhou(Evento):
    tipo = "classificacao.extracao_falhou"
    categoria = "conteudo"
    item_id: str
    documento_versao_id: int | None
    tipo_falha: str
    titulo: str


class DataClassificada(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    tipo: Literal["vigencia", "homologacao", "producao", "prazo"]
    data: date


class ClassificacaoConcluida(Evento):
    tipo = "classificacao.concluida"
    categoria = "conteudo"
    item_id: str
    classificacao_id: str
    numero: int
    origem: Literal["automatica", "humano"]
    tipo_item: str
    tributos: list[str]
    temas: list[str]
    vigencia_estado: Literal["identificada", "nao_identificada", "nao_aplicavel"]
    datas: list[DataClassificada]
    nt_numero: str | None
    nt_versao: str | None
    linha_de_base: bool


class ClassificacaoPendente(Evento):
    tipo = "classificacao.pendente"
    categoria = "conteudo"
    item_id: str
    motivo: str
    tentativas: int
    titulo: str


class VigenciaNaoIdentificada(Evento):
    tipo = "classificacao.vigencia_nao_identificada"
    categoria = "conteudo"
    item_id: str
    classificacao_id: str
    linha_de_base: bool


class DiffNtGerado(Evento):
    tipo = "classificacao.diff_nt_gerado"
    categoria = "conteudo"
    item_id: str
    item_anterior_id: str
    diff_id: int
    nt_numero: str
    versao_anterior: str | None
    versao_nova: str | None
    qtd_campos: int
    qtd_regras: int
    qtd_datas: int
    sem_alteracao_estrutural: bool
    producao_nova: date | None
    linha_de_base: bool


class DiffNtFalhou(Evento):
    tipo = "classificacao.diff_nt_falhou"
    categoria = "conteudo"
    item_id: str
    motivo: str


class DiffTabelaGerado(Evento):
    tipo = "classificacao.diff_tabela_gerado"
    categoria = "conteudo"
    item_id: str
    diff_id: int
    qtd_incluidos: int
    qtd_removidos: int
    qtd_alterados: int


class IaIndisponivel(Evento):
    tipo = "ia.indisponivel"
    categoria = "operacional"
    adaptador: str
    url_servico: str
    desde: datetime
    tentativas: int


class IaNormalizada(Evento):
    tipo = "ia.normalizada"
    categoria = "operacional"
    adaptador: str
    voltou_em: datetime
    indisponivel_desde: datetime


# ---- referência (feature 003, plano 003 §6) — nunca CNPJ nem razão social --------------------


class PerfilNovaVersao(Evento):
    tipo = "perfil.nova_versao"
    categoria = "conteudo"
    numero: int
    numero_anterior: int | None
    sha256: str
    secoes_alteradas: list[str]


class MapaStatusAlterado(Evento):
    tipo = "mapa.status_alterado"
    categoria = "conteudo"
    beneficio_codigo: str
    status_anterior: str | None
    status_novo: str
    substituido_por_codigo: str | None
    revisao: int
    sugestao_id: str | None


class MapaSugestaoRegistrada(Evento):
    tipo = "mapa.sugestao_registrada"
    categoria = "conteudo"
    sugestao_id: str
    beneficio_codigo: str
    status_sugerido: str


class MapaSugestaoDecidida(Evento):
    tipo = "mapa.sugestao_decidida"
    categoria = "conteudo"
    sugestao_id: str
    beneficio_codigo: str
    status_sugerido: str
    decisao: Literal["aceita", "recusada"]


class ReferenciaCargaRecebida(Evento):
    """Upload validado: a carga é uma proposta aguardando aprovação (D003-01) ou foi rejeitada."""

    tipo = "referencia.carga_recebida"
    categoria = "conteudo"
    tabela: Literal["clientes_publicos", "fornecedores"]
    carga_id: int
    resultado: Literal["aguardando_aprovacao", "rejeitada"]
    aceitas: int
    rejeitadas: int
    pendencias: int


class ReferenciaCargaDecidida(Evento):
    """Proposta aprovada ou recusada: contagens da carga e da vigente antes e depois (nunca linhas)."""

    tipo = "referencia.carga_decidida"
    categoria = "conteudo"
    tabela: Literal["clientes_publicos", "fornecedores"]
    carga_id: int
    decisao: Literal["aprovada", "recusada"]
    remover_ausentes: bool
    aceitas: int
    rejeitadas: int
    pendencias: int
    vigentes_antes: int
    vigentes_depois: int


# ---- relevância (feature 004, plano 004 §6.1) ----------------------------------------------


class RelevanciaAvaliada(Evento):
    """Publicado só quando a relevância final ou os motivos mudam. `gatilho = reavaliacao_diaria` permite à 009
    agrupar as elevações do mesmo dia (D004-13). A sinalização de prazo nunca publica evento (CA004-16)."""

    tipo = "relevancia.avaliada"
    categoria = "conteudo"
    item_id: str
    avaliacao_id: str
    numero: int
    papel: Literal["oficial", "complementar"]
    natureza: str
    linha_de_base: bool
    relevancia_final: Literal["alta", "media", "baixa", "nao_se_aplica"]
    relevancia_anterior: Literal["alta", "media", "baixa", "nao_se_aplica"] | None
    origem: Literal["regra", "ia", "humano"]
    gatilho: Literal["classificacao", "diff", "reavaliacao_diaria", "reclassificacao", "reprocessamento"]
    motivo_principal: str
    motivos: list[str]
    data_referencia: date | None
    titulo: str


class RelevanciaPendente(Evento):
    """Camada 2 falhou de vez (P5): o item fica sem avaliação e o fiscal é avisado."""

    tipo = "relevancia.pendente"
    categoria = "conteudo"
    item_id: str
    motivo: str
    tentativas: int
    titulo: str
    desde: datetime


# ---- diagnóstico (feature 005, plano 005 §6.1) ---------------------------------------------


class DiagnosticoGerado(Evento):
    """Versão 1 (origem `ia`) gravada; nasce `aguardando_revisao` (spec 006)."""

    tipo = "diagnostico.gerado"
    categoria = "conteudo"
    item_id: str
    diagnostico_id: str
    versao_id: str
    pedido_id: str
    relevancia: Literal["alta", "media"]
    efeito: Literal["positivo", "negativo", "neutro", "misto", "a_avaliar"]
    nivel: Literal["alta", "media", "baixa"]
    requer_juridico: bool
    baixa_confianca: bool
    vigencia_pendente: bool
    tem_briefing: bool
    rn19_aplicada: bool
    qtd_sugestoes_beneficio: int
    linha_de_base: bool
    titulo: str
    # Diagnóstico anterior do mesmo item, em qualquer estado (migração 0021; D006-28/29, D008-12). Opcional: eventos
    # gravados antes da 0021 não têm o campo. Quem lê decide se conta como substituição (anterior aprovado/ajustado).
    substitui_diagnostico_id: str | None = None


class DiagnosticoFalhou(Evento):
    """Tentativas esgotadas (D005-14). `motivo`: saida_invalida, timeout, indisponivel, erro_interno ou
    `descartado:<motivo do descarte>`."""

    tipo = "diagnostico.falhou"
    categoria = "conteudo"
    item_id: str
    pedido_id: str
    motivo: str
    tentativas: int
    titulo: str


# ---- revisão e plano de ação (feature 006, plano 006 §6.2): só ids e enums ------------------


class RevisaoDecidida(Evento):
    """Decisão definitiva sobre o diagnóstico (D006-08). Só aprovado/ajustado entra no conhecimento (007)."""

    tipo = "revisao.decidida"
    categoria = "conteudo"
    diagnostico_id: str
    versao_id: str
    item_id: str
    decisao: Literal["aprovado", "ajustado", "descartado"]


class RevisaoAcoesCriadas(Evento):
    tipo = "revisao.acoes_criadas"
    categoria = "conteudo"
    diagnostico_id: str
    item_id: str
    acao_ids: list[str]


class AcaoVersaoCriada(Evento):
    tipo = "acao.versao_criada"
    categoria = "conteudo"
    acao_id: str
    numero: int
    motivo: Literal["criacao", "status"]
    status: Literal["a_fazer", "em_andamento", "concluida", "cancelada"]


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
        ProcessoRetomado,
        FonteEmSilencio,
        FilaAtrasada,
        FilaNormalizada,
        CredencialAusente,
        CredencialRecusada,
        AcessoBloqueado,
        TextoExtraido,
        ExtracaoFalhou,
        ClassificacaoConcluida,
        ClassificacaoPendente,
        VigenciaNaoIdentificada,
        DiffNtGerado,
        DiffNtFalhou,
        DiffTabelaGerado,
        IaIndisponivel,
        IaNormalizada,
        PerfilNovaVersao,
        MapaStatusAlterado,
        MapaSugestaoRegistrada,
        MapaSugestaoDecidida,
        ReferenciaCargaRecebida,
        ReferenciaCargaDecidida,
        RelevanciaAvaliada,
        RelevanciaPendente,
        DiagnosticoGerado,
        DiagnosticoFalhou,
        RevisaoDecidida,
        RevisaoAcoesCriadas,
        AcaoVersaoCriada,
        CanalFalhou,
        CanalNormalizado,
        BloqueadoPrivacidade,
        SemRota,
    )
}
