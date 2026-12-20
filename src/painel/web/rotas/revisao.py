"""Endereços da revisão (spec 006 §5.1, §5.5) no servidor: só redirecionam para o React (ADR-100).

As telas Jinja2 (fila, detalhe, ajuste e geração do plano) e os formulários de aprovar, descartar, ajustar e gerar
ações saíram em 20/12/2026; o React usa a API (`painel.web.api.revisao`), com os mesmos serviços. Os endereços
antigos continuam válidos e exigem sessão e a mesma permissão de antes, sempre com a mesma consulta:

- `GET /revisao` → `/app/revisao` (`VER`);
- `GET /revisao/{id}` → `/app/revisao/{id}` (`VER`);
- `GET /revisao/{id}/ajustar` → `/app/revisao/{id}` (`REVISAR_DIAGNOSTICO`; o ajuste fica no detalhe do React);
- `GET /revisao/{id}/gerar-acoes` → `/app/revisao/{id}/gerar-acoes` (`GERIR_ACOES`).

Os caminhos usam `{diagnostico_id:uuid}`: `/revisao/diagnosticos/{id}` (`rotas.diagnostico`) não é capturado.
Ficam aqui os auxiliares que a API reaproveita (autor da sessão, acompanhantes, estados e esforços).
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse

from painel.acesso.autorizacao import exige
from painel.acesso.contexto import ContextoAcesso
from painel.acesso.perfis import Permissao
from painel.referencia.acesso import administradoras
from painel.revisao import PRESUMIDO_ACOMPANHANTE, PRESUMIDO_APROVACAO, Autor
from painel.web import presumidos
from painel.web.rotas.app_react import para_o_app

roteador = APIRouter()

presumidos.registrar(PRESUMIDO_APROVACAO, "Uma administradora aprova o diagnóstico; sem dupla aprovação.")
presumidos.registrar(
    PRESUMIDO_ACOMPANHANTE,
    "Executor de qualquer área; acompanhante fiscal obrigatório, escolhido entre as administradoras.",
)

ESTADOS = (
    ("aguardando_revisao", "Aguardando revisão"),
    ("aprovado", "Aprovado"),
    ("ajustado", "Ajustado"),
    ("descartado", "Descartado"),
)
ESFORCOS = [
    {"valor": "baixo", "rotulo": "Baixo"},
    {"valor": "medio", "rotulo": "Médio"},
    {"valor": "alto", "rotulo": "Alto"},
]


def autor_da_sessao(ctx: ContextoAcesso) -> Autor:
    return Autor(ator=ctx.ator, ator_id=ctx.ator_id, perfil=str(ctx.perfil), ip=ctx.ip, sessao_id=ctx.sessao_id)


def acompanhantes(ctx: ContextoAcesso) -> frozenset[str]:
    """PRESUMIDO(fis-d006-01): administradoras da lista `PAINEL_ADMINISTRADORAS` + a própria sessão, se ela é
    administradora pelo perfil (o login de teste e o SSO não dependem da lista)."""
    lista = set(administradoras())
    if ctx.pode(Permissao.REVISAR_DIAGNOSTICO):
        lista.add(ctx.ator.strip().casefold())
    return frozenset(lista)


@roteador.get("/revisao", include_in_schema=False)
def fila(request: Request, ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))]) -> RedirectResponse:
    return para_o_app(request, "/revisao")


@roteador.get("/revisao/{diagnostico_id:uuid}", include_in_schema=False)
def detalhe(
    request: Request, diagnostico_id: UUID, ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))]
) -> RedirectResponse:
    return para_o_app(request, f"/revisao/{diagnostico_id}")


@roteador.get("/revisao/{diagnostico_id:uuid}/ajustar", include_in_schema=False)
def ver_ajuste(
    request: Request,
    diagnostico_id: UUID,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.REVISAR_DIAGNOSTICO))],
) -> RedirectResponse:
    return para_o_app(request, f"/revisao/{diagnostico_id}")


@roteador.get("/revisao/{diagnostico_id:uuid}/gerar-acoes", include_in_schema=False)
def ver_gerar(
    request: Request, diagnostico_id: UUID, ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.GERIR_ACOES))]
) -> RedirectResponse:
    return para_o_app(request, f"/revisao/{diagnostico_id}/gerar-acoes")
