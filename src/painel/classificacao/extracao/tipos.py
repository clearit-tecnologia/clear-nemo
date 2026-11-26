"""Tipos comuns das extrações de texto (PDF, HTML, XML do INLABS; spec 002 §5.1).

Contrato compartilhado: toda extração devolve um `ResultadoExtracao`. Falha não é exceção nem
texto vazio (Princípio 5): vem em `tipo_falha`, com `detalhe` em pt-BR que nunca reproduz o
conteúdo do documento (só contagens, números de página e nomes de erro).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

TipoFalhaExtracao = Literal[
    "texto_nao_extraivel",
    "pdf_protegido",
    "arquivo_corrompido",
    "formato_nao_suportado",
    "texto_curto",
    "limite_excedido",
    "erro_interno",
]

MetodoExtracao = Literal["pdf_texto", "pdf_ocr", "html", "xml_inlabs", "texto", "tabela_csv"]


@dataclass(frozen=True)
class Pagina:
    """Página numerada a partir de 1; `tabelas` = tabelas → linhas → células (None = célula vazia)."""

    n: int
    texto: str
    tabelas: tuple[tuple[tuple[str | None, ...], ...], ...] = ()


@dataclass(frozen=True)
class ResultadoExtracao:
    metodo: MetodoExtracao
    extrator_versao: str
    paginas: tuple[Pagina, ...]
    tipo_falha: TipoFalhaExtracao | None = None
    detalhe: str | None = None  # pt-BR, nunca com texto do documento

    @property
    def ok(self) -> bool:
        return self.tipo_falha is None

    @property
    def texto(self) -> str:
        """Texto completo, páginas separadas por quebra de página (\\f)."""
        return "\f".join(p.texto for p in self.paginas)
