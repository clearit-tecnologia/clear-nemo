"""Estruturas de tela comuns às consultas do domínio e à API.

As telas Jinja2 (e com elas os componentes de tabela, filtro, paginação e mensagem) saíram do servidor em 20/12/2026
(ADR-100); fica a linha do histórico de versões, que as consultas da 003 e da 006 montam e a API entrega ao React.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class Versao:
    """Linha do componente de histórico (padrão "correção = nova versão", plano 010 §5.4; CA010-07)."""

    numero: int
    criado_em: datetime
    autor: str
    origem: str
    justificativa: str | None
    vigente: bool
