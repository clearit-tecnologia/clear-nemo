"""Placeholders "em construção" das áreas da navegação. Cada feature, ao entregar a sua tela, tira a área de
`EM_CONSTRUCAO` e registra o próprio roteador."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse

from painel.acesso.autorizacao import exige
from painel.web.navegacao import AREAS, Area
from painel.web.render import renderizar

ENTREGUES = frozenset({"perfil", "mapa", "referencias"})  # 003: rotas próprias em `perfil`, `mapa`, `referencias`
ENTREGUES |= {"feed", "descartados"}  # 004: rotas próprias em `feed`
ENTREGUES |= {"dashboard"}  # 008: rota própria em `dashboard` (registrada antes deste roteador)
ENTREGUES |= {"revisao", "acoes"}  # 006: rotas próprias em `revisao` e `acoes`
ENTREGUES |= {"alertas"}  # 009: rotas próprias em `alertas`
ENTREGUES |= {"chat"}  # 007: rotas próprias em `chat`
EM_CONSTRUCAO: tuple[Area, ...] = tuple(a for a in AREAS if a.item.area not in ENTREGUES)


def _rota_para(area: Area):
    def pagina(request: Request) -> HTMLResponse:
        return renderizar(
            request,
            "comum/em_construcao.html",
            {"area": area.item.rotulo, "spec": area.spec, "titulo": area.item.rotulo},
        )

    pagina.__name__ = f"area_{area.item.area}"
    return pagina


def criar_roteador(areas: tuple[Area, ...] = EM_CONSTRUCAO) -> APIRouter:
    roteador = APIRouter()
    for area in areas:
        roteador.add_api_route(
            area.item.href,
            _rota_para(area),
            methods=["GET"],
            response_class=HTMLResponse,
            dependencies=[Depends(exige(area.permissao))],
            include_in_schema=False,
            name=f"area_{area.item.area}",
        )
    return roteador
