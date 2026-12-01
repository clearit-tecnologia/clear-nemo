"""Áreas do painel e menu de navegação, filtrado pelo perfil da sessão.

O menu só esconde o que o perfil não pode ver; a checagem que vale é a do servidor (`exige`) em cada rota.
"""

from __future__ import annotations

from dataclasses import dataclass

from painel.acesso.contexto import ContextoAcesso
from painel.acesso.perfis import Permissao


@dataclass(frozen=True)
class ItemNav:
    rotulo: str
    href: str
    area: str


@dataclass(frozen=True)
class Area:
    """Definição de uma área: o item do menu, a permissão para vê-la e a spec que a entrega."""

    item: ItemNav
    permissao: Permissao
    spec: str


AREAS: tuple[Area, ...] = (
    Area(ItemNav("Dashboard", "/", "dashboard"), Permissao.VER, "008"),
    Area(ItemNav("Feed", "/feed", "feed"), Permissao.VER, "008"),
    Area(ItemNav("Descartados", "/relevancia/descartados", "descartados"), Permissao.VER, "004"),
    Area(ItemNav("Diagnósticos", "/revisao", "revisao"), Permissao.VER, "006"),
    Area(ItemNav("Plano de ação", "/acoes", "acoes"), Permissao.VER, "006"),
    Area(ItemNav("Alertas", "/alertas", "alertas"), Permissao.VER, "009"),
    Area(ItemNav("Chatbot", "/chat", "chat"), Permissao.USAR_CHATBOT, "007"),
    Area(ItemNav("Perfil", "/perfil", "perfil"), Permissao.VER, "003"),
    Area(ItemNav("Mapa", "/mapa", "mapa"), Permissao.VER, "003"),
    Area(ItemNav("Referências", "/referencias", "referencias"), Permissao.VER, "003"),
    Area(ItemNav("Auditoria", "/auditoria", "auditoria"), Permissao.VER_AUDITORIA, "010"),
)

AREAS_POR_CODIGO: dict[str, Area] = {a.item.area: a for a in AREAS}


def itens_para(ctx: ContextoAcesso | None) -> list[ItemNav]:
    """Menu do perfil da sessão. Sem sessão, menu vazio."""
    if ctx is None:
        return []
    return [a.item for a in AREAS if ctx.pode(a.permissao)]


def area_do_caminho(caminho: str) -> str | None:
    """Área ativa pelo prefixo mais longo do caminho (`/mapa/x` → `mapa`; `/` só para o próprio `/`)."""
    melhor: Area | None = None
    for a in AREAS:
        href = a.item.href
        casou = caminho == href if href == "/" else caminho == href or caminho.startswith(href + "/")
        if casou and (melhor is None or len(href) > len(melhor.item.href)):
            melhor = a
    return melhor.item.area if melhor else None
