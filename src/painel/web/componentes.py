"""Contrato dos componentes de tela entre as rotas (Python) e os templates (Jinja2).

As rotas montam estas estruturas; os templates em `web/templates/` só as exibem. Mudar um campo aqui é
mudar o contrato com os templates.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

TipoColuna = Literal["texto", "data", "data_hora", "numero", "selo", "link"]
TipoCampo = Literal["texto", "data", "selecao", "busca"]
NivelMensagem = Literal["sucesso", "aviso", "erro", "info"]


@dataclass(frozen=True)
class Coluna:
    """Coluna de tabela. `href_chave` (tipo `link`): chave da linha que traz a URL do link."""

    chave: str
    rotulo: str
    tipo: TipoColuna = "texto"
    href_chave: str | None = None


@dataclass(frozen=True)
class CampoFiltro:
    """Campo de filtro (GET). `opcoes`: pares (valor, rótulo) para o tipo `selecao`."""

    nome: str
    rotulo: str
    tipo: TipoCampo = "texto"
    opcoes: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class Pagina:
    """Paginação por cursor: só "próxima" e "voltar ao início" (URLs já montadas, ou None)."""

    proxima_url: str | None
    primeira_url: str | None


@dataclass(frozen=True)
class Mensagem:
    nivel: NivelMensagem
    texto: str


@dataclass(frozen=True)
class Versao:
    """Linha do componente de histórico (padrão "correção = nova versão", plano 010 §5.4; CA010-07)."""

    numero: int
    criado_em: datetime
    autor: str
    origem: str
    justificativa: str | None
    vigente: bool
