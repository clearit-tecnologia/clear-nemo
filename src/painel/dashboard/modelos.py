"""Modelos do Dashboard: o contrato com `templates/dashboard/*.html` (os nomes dos campos são os do template)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Literal

TipoPrioridade = Literal["item", "diagnostico", "acao"]
ROTULOS_TIPO: dict[str, str] = {"item": "Item normativo", "diagnostico": "Diagnóstico", "acao": "Ação"}


@dataclass(frozen=True)
class LinhaPrioridade:
    tipo: TipoPrioridade
    ref_id: str
    titulo: str
    href: str
    prazo: date | None
    tipo_prazo: str | None  # vigencia | producao | prazo_acao (rótulo no template)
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
    href_lista: str


@dataclass(frozen=True)
class Temas:
    cartoes: list[CartaoTema]
    recolhidos: list[CartaoTema]
    janela_dias: int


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
class PainelDashboard:
    hoje: date
    atualizacao: dict[str, Any]
    presumidos: list[str]
    prioridades: Prioridades
    temas: Temas
    feed: Feeds
    pendencias: Pendencias | None
    saude: Saude
