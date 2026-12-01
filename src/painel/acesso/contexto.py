"""Quem está agindo numa requisição web (plano 010 §6)."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from painel.acesso.perfis import Perfil, Permissao, pode


@dataclass(frozen=True)
class Identidade:
    """O que o provedor de login devolve. `ator` é o identificador gravado na auditoria; `ator_id` é estável
    (no Entra ID, o `oid`; no provedor de teste, `teste:<usuario>`)."""

    ator: str
    ator_id: str
    nome: str
    perfil: Perfil


@dataclass(frozen=True)
class ContextoAcesso:
    ator: str
    ator_id: str
    nome: str
    perfil: Perfil
    sessao_id: UUID
    ip: str | None
    csrf_token: str

    def pode(self, permissao: Permissao) -> bool:
        return pode(self.perfil, permissao)
