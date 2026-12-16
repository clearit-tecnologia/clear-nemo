"""`GET /api/dashboard`: o `PainelDashboard` da 008 serializado (pendências `null` para o perfil leitura);
`GET /api/prioridades`: a lista completa das Prioridades da semana; `GET /api/vigencias`: a linha do tempo completa
(CA008-05); `GET /api/zona-franca`: os itens contados no bloco Zona Franca (CA008-03); `GET /api/temas/{codigo}`:
os itens contados no cartão do tema (CA008-20); `GET /api/pendencias/{tipo}`: os itens contados numa linha do cartão
de pendências (CA008-17; só administradoras)."""

from __future__ import annotations

from typing import Annotated

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request

from painel.acesso.autorizacao import exige
from painel.acesso.contexto import ContextoAcesso
from painel.acesso.perfis import Permissao
from painel.dashboard import servico
from painel.nucleo import tempo
from painel.web.api import esquemas
from painel.web.banco import conexao

roteador = APIRouter(tags=["dashboard"])


@roteador.get("/dashboard", response_model=esquemas.Dashboard)
def dashboard(
    request: Request,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> esquemas.Dashboard:
    p = servico.montar(con, ctx, hoje=tempo.hoje_local(request.app.state.relogio))
    return esquemas.Dashboard.model_validate(p)


@roteador.get("/prioridades", response_model=esquemas.PaginaPrioridades)
def prioridades(
    request: Request,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> esquemas.PaginaPrioridades:
    p = servico.montar_prioridades(con, hoje=tempo.hoje_local(request.app.state.relogio))
    return esquemas.PaginaPrioridades.model_validate(p)


@roteador.get("/vigencias", response_model=esquemas.PaginaVigencias)
def vigencias(
    request: Request,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> esquemas.PaginaVigencias:
    p = servico.montar_vigencias(con, hoje=tempo.hoje_local(request.app.state.relogio))
    return esquemas.PaginaVigencias.model_validate(p)


@roteador.get("/zona-franca", response_model=esquemas.PaginaZonaFranca)
def zona_franca(
    request: Request,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> esquemas.PaginaZonaFranca:
    p = servico.montar_zona_franca(con, hoje=tempo.hoje_local(request.app.state.relogio))
    return esquemas.PaginaZonaFranca.model_validate(p)


@roteador.get("/temas/{codigo}", response_model=esquemas.NovidadesTema, responses={404: {"model": esquemas.Erro}})
def novidades_tema(
    codigo: str,
    request: Request,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> esquemas.NovidadesTema:
    n = servico.novidades_tema(con, codigo[:80], hoje=tempo.hoje_local(request.app.state.relogio))
    if n is None:
        raise HTTPException(404, "Tema inexistente no Perfil Fiscal vigente.")
    return esquemas.NovidadesTema.model_validate(n)


@roteador.get("/pendencias/{tipo}", response_model=esquemas.PaginaPendencia)
def pendencia(
    tipo: str,
    request: Request,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.RECLASSIFICAR))],  # o cartão é só das administradoras
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> esquemas.PaginaPendencia:
    p = servico.montar_pendencia(con, tipo[:80], hoje=tempo.hoje_local(request.app.state.relogio))
    if p is None:
        raise HTTPException(404, "Tipo de pendência inexistente.")
    return esquemas.PaginaPendencia.model_validate(p)
