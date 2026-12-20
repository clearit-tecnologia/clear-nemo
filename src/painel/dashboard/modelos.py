"""Modelos do Dashboard: o contrato com a API (`/api/dashboard`, `painel.web.api.esquemas`), que o React exibe."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Literal

TipoPrioridade = Literal["item", "diagnostico", "acao"]
ROTULOS_TIPO: dict[str, str] = {"item": "Item normativo", "diagnostico": "Diagnóstico", "acao": "Ação"}
SELO_SUBSTITUICAO = "substitui diagnóstico anterior"  # D008-12; só com o anterior aprovado ou ajustado (D006-28)


@dataclass(frozen=True)
class LinhaPrioridade:
    tipo: TipoPrioridade
    ref_id: str
    titulo: str
    href: str
    prazo: date | None
    tipo_prazo: str | None  # vigencia | producao | prazo_acao (rótulo na tela React)
    dias_ate_prazo: int | None
    atrasada: bool
    relevancia: str | None  # alta | media | baixa (ação: a do diagnóstico)
    criado_em: datetime | None
    motivo: str = ""
    status: str | None = None
    item_id: str | None = None
    item_href: str | None = None
    acompanhante: str | None = None
    em_avaliacao: bool = False
    demo: bool = False
    razoes: list[str] = field(default_factory=list)  # 1 a 2 frases por código ("você precisa ver isso porque…")
    trecho: str | None = None  # citação literal do item que sustenta a avaliação
    origem_acao: str | None = None  # ação: ia | regra_rn16 | regra_rn19 | humano
    substitui_anterior: bool = False  # diagnóstico que substitui outro aprovado ou ajustado (selo; D008-12, D006-28)

    @property
    def tipo_rotulo(self) -> str:
        return ROTULOS_TIPO[self.tipo]


@dataclass(frozen=True)
class Prioridades:
    linhas: list[LinhaPrioridade]
    total: int
    limite: int
    janela_dias: int
    aviso_acoes: str | None = None


@dataclass(frozen=True)
class UltimoItem:
    titulo: str
    href: str
    publicado_em: datetime | None


@dataclass(frozen=True)
class CartaoTema:
    codigo: str
    nome: str
    novidades: int
    em_avaliacao: int
    diag_pendentes: int
    ultimo: UltimoItem | None
    href_lista: str  # "Ver no feed" (feed do Governo filtrado pelo tema)
    href_novidades: str = ""  # a contagem: a lista dos mesmos itens contados (CA008-20)


@dataclass(frozen=True)
class Temas:
    cartoes: list[CartaoTema]
    recolhidos: list[CartaoTema]
    janela_dias: int


ROTULOS_DATA: dict[str, str] = {
    "vigencia": "Vigência",
    "homologacao": "Homologação",
    "producao": "Produção",
    "prazo": "Prazo",
}


@dataclass(frozen=True)
class DataLinha:
    """Uma data da linha do tempo (CA008-05): item, tipo da data (002) e o trecho literal da fonte."""

    item_id: str
    titulo: str
    href: str
    tipo_data: str
    data: date
    dias: int  # negativos: já passou
    trecho: str | None

    @property
    def tipo_rotulo(self) -> str:
        return ROTULOS_DATA.get(self.tipo_data, self.tipo_data)


@dataclass(frozen=True)
class ItemSemVigencia:
    item_id: str
    titulo: str
    href: str


@dataclass(frozen=True)
class LinhaDoTempo:
    """Bloco 5 do Dashboard e `/vigencias`. `recentes`: últimos `janela_dias`; `proximos`: de hoje a hoje +
    `janela_dias` (o destaque); `depois`: além disso (só na página completa). `completo`: lista sem cortes."""

    recentes: list[DataLinha]
    proximos: list[DataLinha]
    depois: list[DataLinha]
    nao_identificadas: list[ItemSemVigencia]
    total_proximos: int
    total_nao_identificadas: int
    janela_dias: int
    completo: bool


@dataclass(frozen=True)
class PaginaVigencias:
    hoje: date
    atualizacao: dict[str, Any]
    linha_do_tempo: LinhaDoTempo


@dataclass(frozen=True)
class NovidadeTema:
    """Um item contado no cartão: o item do feed (fonte, link e captura) e a última versão do documento."""

    item: Any  # relevancia.consultas.ItemFeed
    versao_id: int | None
    versao_numero: int | None
    versao_capturada_em: datetime | None


@dataclass(frozen=True)
class NovidadesTema:
    """`/temas/{codigo}`: os itens da contagem do cartão (últimos `janela_dias`, de `desde` até `hoje`)."""

    codigo: str
    nome: str
    hoje: date
    desde: date
    janela_dias: int
    atualizacao: dict[str, Any]
    itens: list[NovidadeTema]


@dataclass(frozen=True)
class ContagensFeed:
    alta: int = 0
    media: int = 0
    baixa: int = 0
    em_avaliacao: int = 0


@dataclass(frozen=True)
class ItemResumo:
    item_id: str
    titulo: str
    href: str
    relevancia: str | None
    em_avaliacao: bool
    sinal_buscar_ato: bool
    fonte_nome: str | None
    publicado_em: datetime | None


@dataclass(frozen=True)
class ResumoFeed:
    papel: Literal["governo", "mercado"]
    rotulo: str
    href: str
    contagens: ContagensFeed
    linha_de_base: int
    itens: list[ItemResumo]


@dataclass(frozen=True)
class FilaRevisao:
    vigencia_nao_identificada: int = 0
    classificacao_pendente: int = 0
    tipo_outro: int = 0


@dataclass(frozen=True)
class Pendencias:
    """Só para administradoras (D008-07). `links`: chave da linha → href (ausente/None = sem tela de destino)."""

    fila: FilaRevisao
    linha_de_base_agrupada: int
    extracao_falhou: int
    diagnostico_falhou: int
    fontes_silenciosas: int
    fontes_suspensas: int
    links: dict[str, str | None] = field(default_factory=dict)


@dataclass(frozen=True)
class ItemPendencia:
    item_id: str
    titulo: str
    href: str
    detalhe: str | None


@dataclass(frozen=True)
class PaginaPendencia:
    """`/pendencias/{tipo}`: os itens contados numa linha do cartão de pendências (CA008-17; só administradoras)."""

    hoje: date
    atualizacao: dict[str, Any]
    tipo: str
    rotulo: str
    itens: list[ItemPendencia]


@dataclass(frozen=True)
class FonteSaude:
    codigo: str
    nome: str
    papel: str
    estado: str  # ok | com_falha | suspensa | silenciosa | nunca_coletada
    estado_rotulo: str
    ultimo_sucesso_em: datetime | None
    tipo_falha_atual: str | None
    falhas_consecutivas: int
    limiar_estourado: bool


@dataclass(frozen=True)
class Saude:
    total: int
    com_falha: int
    fontes: list[FonteSaude]


@dataclass(frozen=True)
class Feeds:
    governo: ResumoFeed
    mercado: ResumoFeed


@dataclass(frozen=True)
class PaginaPrioridades:
    """`/prioridades`: a lista completa do bloco, sem o limite de 15 (plano 008 §6.2)."""

    hoje: date
    atualizacao: dict[str, Any]
    prioridades: Prioridades


ROTULOS_STATUS_BENEFICIO: dict[str, str] = {
    "mantido": "Mantido",
    "alterado": "Alterado",
    "extinto": "Extinto",
    "substituido": "Substituído",
    "em_duvida": "Em dúvida",
}


@dataclass(frozen=True)
class BeneficioZF:
    """Um benefício do Mapa vigente da 003: status, base legal e se a evidência foi conferida no texto."""

    codigo: str
    nome: str
    tributo: str
    status: str
    base_legal: str
    evidencia_verificada: str | None
    href: str

    @property
    def status_rotulo(self) -> str:
        return ROTULOS_STATUS_BENEFICIO.get(self.status, self.status)


@dataclass(frozen=True)
class SugestaoZF:
    """Sugestão de status da IA (003) ainda sem decisão; a decisão é na tela do Mapa."""

    beneficio_codigo: str
    beneficio_nome: str
    status_sugerido: str
    item_titulo: str | None
    item_href: str | None

    @property
    def status_rotulo(self) -> str:
        return ROTULOS_STATUS_BENEFICIO.get(self.status_sugerido, self.status_sugerido)


@dataclass(frozen=True)
class ZonaFranca:
    """Bloco 3 (DSH-03, CA008-03): Mapa de Benefícios, sugestões pendentes, itens da trilha e alterações da LC 214
    por capítulo. `itens`/`alteracoes`: os mais recentes (até `limite`); os totais levam a `href_itens`."""

    mapa_revisao: int | None
    beneficios: list[BeneficioZF]
    sugestoes: list[SugestaoZF]
    total_sugestoes: int
    itens: list[ItemResumo]
    total_itens: int
    alteracoes: list[ItemResumo]
    total_alteracoes: int
    limite: int
    href_mapa: str = "/mapa"
    href_itens: str = "/zona-franca"


@dataclass(frozen=True)
class PaginaZonaFranca:
    """`/zona-franca`: todos os itens contados no bloco (as alterações da LC 214 primeiro)."""

    hoje: date
    atualizacao: dict[str, Any]
    alteracoes: list[ItemResumo]
    itens: list[ItemResumo]


ROTULOS_STATUS_ACAO: dict[str, str] = {
    "a_fazer": "A fazer",
    "em_andamento": "Em andamento",
    "concluida": "Concluída",
    "cancelada": "Cancelada",
}


@dataclass(frozen=True)
class AcaoPlano:
    acao_id: str
    descricao: str
    href: str
    status: str
    executor: str | None
    acompanhante: str | None
    prazo: date | None
    situacao_prazo: str | None  # a da 006: no_prazo | lembrete_d3 | vence_hoje | atrasada | escalar
    posicao: int | None
    comece_por_aqui: bool
    motivo: str | None

    @property
    def status_rotulo(self) -> str:
        return ROTULOS_STATUS_ACAO.get(self.status, self.status)

    @property
    def atrasada(self) -> bool:
        return self.situacao_prazo in ("atrasada", "escalar")


@dataclass(frozen=True)
class PlanoAcao:
    """Bloco 6 (DSH-06, CA008-06): ações abertas na ordem sugerida da 006 ("Comece por aqui" na primeira) e, à
    parte, as da pessoa logada como acompanhante ("minhas ações"). `por_status`: contagem de todas as ações."""

    acoes: list[AcaoPlano]
    minhas: list[AcaoPlano]
    total_abertas: int
    total_minhas: int
    atrasadas: int
    por_status: dict[str, int]
    limite: int
    href: str
    href_minhas: str | None
    aviso: str | None = None


@dataclass(frozen=True)
class SinalizadoResumo:
    """Descartado com sinalização de prazo (spec 004 §5.4): a data próxima que pede a decisão do fiscal."""

    item_id: str
    titulo: str
    href: str
    data: date | None
    tipo_data: str | None
    dias: int | None
    relevancia_indicada: str | None

    @property
    def tipo_rotulo(self) -> str:
        return ROTULOS_DATA.get(self.tipo_data or "", self.tipo_data or "data")


@dataclass(frozen=True)
class ResumoDescartados:
    """Bloco 7 (recolhido): quantos descartados e quantos com sinalização de prazo; leva à aba da 004."""

    total: int
    total_sinalizados: int
    sinalizados: list[SinalizadoResumo]
    limite: int
    href: str = "/relevancia/descartados"


@dataclass(frozen=True)
class PainelDashboard:
    hoje: date
    atualizacao: dict[str, Any]
    presumidos: list[str]
    prioridades: Prioridades
    temas: Temas
    feed: Feeds
    linha_do_tempo: LinhaDoTempo
    zona_franca: ZonaFranca
    plano_acao: PlanoAcao
    descartados: ResumoDescartados
    pendencias: Pendencias | None
    saude: Saude
