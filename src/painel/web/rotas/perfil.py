"""Endereços do Perfil Fiscal (spec 003 §5.1) no servidor: só redirecionam para o React (ADR-100).

As telas Jinja2 (ver, versão e edição por seção) e o formulário `POST /perfil/editar/{secao}` saíram em 20/12/2026; o
React usa a API (`painel.web.api.perfil`), com o mesmo serviço da 003. Os endereços antigos continuam válidos
(favoritos e os `href` da API) e exigem sessão e a mesma permissão de antes, sempre com a mesma consulta:

- `GET /perfil` → `/app/perfil` (`VER`);
- `GET /perfil/versoes/{n}` → `/app/perfil/versoes/{n}` (`VER`; `n` que não é número → 404);
- `GET /perfil/editar/{secao}` → `/app/perfil/editar/{secao}` (`EDITAR_PERFIL`; seção não editável → 404).
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse

from painel.acesso.autorizacao import exige
from painel.acesso.contexto import ContextoAcesso
from painel.acesso.perfis import Permissao
from painel.web.api.perfil import SECOES_EDITAVEIS
from painel.web.rotas.app_react import para_o_app

roteador = APIRouter()


@roteador.get("/perfil", include_in_schema=False)
def ver(request: Request, ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))]) -> RedirectResponse:
    return para_o_app(request, "/perfil")


@roteador.get("/perfil/versoes/{numero}", include_in_schema=False)
def versao(
    request: Request, numero: str, ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))]
) -> RedirectResponse:
    if not numero.isdigit() or len(numero) > 9:
        raise HTTPException(404, "Versão do Perfil Fiscal inexistente.")
    return para_o_app(request, f"/perfil/versoes/{int(numero)}")


@roteador.get("/perfil/editar/{secao}", include_in_schema=False)
def editar(
    request: Request, secao: str, ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.EDITAR_PERFIL))]
) -> RedirectResponse:
    if secao not in SECOES_EDITAVEIS:
        raise HTTPException(404, "Seção do Perfil Fiscal inexistente ou não editável.")
    return para_o_app(request, f"/perfil/editar/{secao}")
