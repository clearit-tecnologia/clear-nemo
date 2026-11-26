"""Contrato dos coletores (plano 001 §7.4).

Coletores são funções de "buscar e interpretar": recebem a fonte vigente e um contexto, devolvem
`ResultadoColeta` ou levantam `FalhaColeta`. **Não acessam o banco.**
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, ClassVar, Literal, Protocol

from pydantic import BaseModel

from painel.nucleo.tempo import Relogio

TipoFalha = Literal[
    "rede",
    "timeout",
    "http",
    "acesso_negado",
    "robots",
    "robots_indisponivel",
    "seletor_ausente",
    "conteudo_curto",
    "feed_vazio",
    "credencial_ausente",
    "credencial_recusada",
    "zip_ausente",
    "zip_invalido",
    "formato_invalido",
    "tamanho_excedido",
    "erro_interno",
    "limite_taxa",
    "login_exigido",
    "bloqueio_desafio",
    "lista_reduzida",
]


class FalhaColeta(Exception):
    """Falha esperada e classificada. `detalhe` é pt-BR e nunca contém texto da página nem segredo.

    `bloqueio=True` (D001-17): a fonte bloqueou o robô. Gera evento de segurança e suspende a fonte
    até a retomada manual. `trecho` é um pedaço curto da resposta (página de bloqueio), para análise.
    """

    def __init__(
        self,
        tipo: TipoFalha,
        detalhe: str,
        *,
        tentativas: int | None = None,
        dominio: str | None = None,
        bloqueio: bool = False,
        status: int | None = None,
        trecho: str | None = None,
        url: str | None = None,
    ) -> None:
        super().__init__(f"{tipo}: {detalhe}")
        self.tipo = tipo
        self.detalhe = detalhe
        self.tentativas = tentativas
        self.dominio = dominio
        self.bloqueio = bloqueio
        self.status = status
        self.trecho = trecho
        self.url = url
        self.retry_after_s: float | None = None  # HTTP 429: espera pedida pelo site


@dataclass(frozen=True)
class FonteVigente:
    id: int
    codigo: str
    numero: int
    nome: str
    url: str
    tipo_coletor: str
    papel: Literal["oficial", "complementar"]
    trilha: Literal["geral", "zona_franca"]
    parametros: dict[str, Any]

    @classmethod
    def de_linha(cls, linha: dict[str, Any]) -> FonteVigente:
        return cls(
            id=linha["id"],
            codigo=linha["fonte_codigo"],
            numero=linha["numero"],
            nome=linha["nome"],
            url=linha["url"],
            tipo_coletor=linha["tipo_coletor"],
            papel=linha["papel"],
            trilha=linha["trilha"],
            parametros=dict(linha["parametros"]),
        )


@dataclass(frozen=True)
class Anexo:
    """Original baixado (PDF/XML/HTML) a arquivar como versão de documento."""

    url: str
    conteudo: bytes
    tipo_mime: str | None = None
    nome_original: str | None = None
    metadados: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Candidato:
    """Algo encontrado na fonte que pode virar item ou ocorrência."""

    url: str
    titulo: str
    natureza: Literal["documento", "manchete", "proposicao", "alteracao_capitulo", "versao_calculadora"]
    chave_canonica: str | None = None
    chave_referida: str | None = None
    publicado_em: datetime | None = None
    anexo: Anexo | None = None
    trilha: Literal["geral", "zona_franca"] | None = None
    metadados: dict[str, Any] = field(default_factory=dict)
    # documento de tabela (SVRS): a nova versão gera `coleta.tabela_nova_versao`
    tabela: bool = False
    # legislativo: eventos de tramitação e correspondência entre casas
    tramitacoes: list[TramitacaoColetada] = field(default_factory=list)
    chave_correspondente: str | None = None
    # planalto: capítulos alterados
    capitulo: CapituloColetado | None = None


@dataclass(frozen=True)
class TramitacaoColetada:
    id_externo: str
    ocorrido_em: datetime
    situacao: str | None
    descricao: str
    relevante: bool
    regra_versao: str


@dataclass(frozen=True)
class CapituloColetado:
    ordem: int
    rotulo: str
    titulo: str
    hash_normalizado: str
    texto: str
    trilha: Literal["geral", "zona_franca"]


@dataclass(frozen=True)
class RevalidacaoAnexo:
    """Anexo já conhecido reconsultado (GET condicional ou diário)."""

    documento_url: str
    anexo: Anexo | None  # None = não mudou (304 ou mesmo hash)
    etag: str | None = None
    last_modified: str | None = None


@dataclass(frozen=True)
class EdicaoInlabs:
    """Edição do DOU baixada (D001-15: todo ZIP é arquivado, com as contagens do filtro)."""

    data: date
    secao: str
    zip: Anexo | None  # None na refiltragem: o ZIP já está arquivado (zip_sha256)
    total_materias: int
    etapa1: int
    etapa2: int
    filtro_versao: str
    zip_sha256: str | None = None


@dataclass
class ResultadoColeta:
    hash_normalizado: str
    url: str
    publicado_em: datetime | None = None
    conteudo: Anexo | None = None  # original da própria página (fonte oficial sem anexo)
    candidatos: list[Candidato] = field(default_factory=list)
    revalidacoes: list[RevalidacaoAnexo] = field(default_factory=list)
    capitulos_documento: tuple[Anexo, list[CapituloColetado]] | None = None
    metadados: dict[str, Any] = field(default_factory=dict)
    versao_normalizacao: str = "1/"
    edicoes_inlabs: list[EdicaoInlabs] = field(default_factory=list)
    total_candidatos: int | None = None  # tamanho da lista na fonte (feed vazio, histórico)


@dataclass(frozen=True)
class EstadoAnterior:
    """Estado da última coleta bem-sucedida, somente leitura, montado pelo executor."""

    hash_normalizado: str | None
    versao_normalizacao: str | None
    urls_conhecidas: frozenset[str]
    anexos_conhecidos: dict[str, dict[str, Any]]  # url → {sha256, etag, last_modified, verificado_em}
    itens_historico: list[int]  # nº de candidatos das últimas capturas de sucesso (feed vazio)
    metadados: dict[str, Any]  # metadados da última captura de sucesso (ex.: versão da Calculadora)
    capitulos: list[dict[str, Any]]  # capítulos da última versão (planalto)
    proposicoes: dict[str, dict[str, Any]]  # chave → {ids externos de tramitação já vistos}
    refazer_linha_de_base: bool = False  # D001-14: pedido manual depois da última coleta bem-sucedida


@dataclass
class ContextoColeta:
    http: Any  # ClienteEducado
    relogio: Relogio
    anterior: EstadoAnterior
    segredos: Any = None
    disparo: Literal["agendado", "manual"] = "agendado"


class Coletor(Protocol):
    tipo: ClassVar[str]
    Parametros: ClassVar[type[BaseModel]]

    def coletar(self, fonte: FonteVigente, ctx: ContextoColeta) -> ResultadoColeta: ...
