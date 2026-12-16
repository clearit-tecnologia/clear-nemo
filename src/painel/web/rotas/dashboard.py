"""Dashboard (`GET /`, spec 008): prioridades da semana, feeds Governo × Mercado, cartões por tema, pendências de
processamento (só administradoras) e saúde da coleta. Só leitura; a montagem é do `painel.dashboard.servico`."""

from __future__ import annotations

from typing import Annotated

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse

from painel.acesso.autorizacao import exige
from painel.acesso.contexto import ContextoAcesso
from painel.acesso.perfis import Permissao
from painel.dashboard import servico
from painel.nucleo import tempo
from painel.web.banco import conexao
from painel.web.render import renderizar

roteador = APIRouter()


@roteador.get("/", response_class=HTMLResponse, include_in_schema=False)
def dashboard(
    request: Request,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> HTMLResponse:
    p = servico.montar(con, ctx, hoje=tempo.hoje_local(request.app.state.relogio))
    minhas = request.query_params.get("acoes") == "minhas"  # filtro "minhas ações" do Plano de ação (sem JS)
    contexto = {"titulo": "Dashboard", "painel": p, "atualizacao": p.atualizacao, "so_minhas": minhas}
    return renderizar(request, "dashboard/index.html", contexto)


@roteador.get("/prioridades", response_class=HTMLResponse, include_in_schema=False)
def prioridades(
    request: Request,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> HTMLResponse:
    """Lista completa das Prioridades da semana (o bloco do Dashboard para em 15)."""
    p = servico.montar_prioridades(con, hoje=tempo.hoje_local(request.app.state.relogio))
    contexto = {"titulo": "Prioridades da semana", "painel": p, "atualizacao": p.atualizacao, "pagina_completa": True}
    return renderizar(request, "dashboard/prioridades.html", contexto)


@roteador.get("/vigencias", response_class=HTMLResponse, include_in_schema=False)
def vigencias(
    request: Request,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> HTMLResponse:
    """Linha do tempo completa (CA008-05): recentes, próximos 30 dias, depois e vigência não identificada."""
    p = servico.montar_vigencias(con, hoje=tempo.hoje_local(request.app.state.relogio))
    contexto = {"titulo": "Linha do tempo de vigências", "painel": p, "atualizacao": p.atualizacao}
    return renderizar(request, "dashboard/vigencias.html", contexto)


@roteador.get("/zona-franca", response_class=HTMLResponse, include_in_schema=False)
def zona_franca(
    request: Request,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> HTMLResponse:
    """Os itens contados no bloco Zona Franca / Suframa (as alterações da LC 214 por capítulo primeiro)."""
    p = servico.montar_zona_franca(con, hoje=tempo.hoje_local(request.app.state.relogio))
    contexto = {"titulo": "Zona Franca / Suframa: itens", "pagina": p, "atualizacao": p.atualizacao}
    return renderizar(request, "dashboard/zona_franca.html", contexto)


@roteador.get("/temas/{codigo}", response_class=HTMLResponse, include_in_schema=False)
def novidades_tema(
    codigo: str,
    request: Request,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> HTMLResponse:
    """A contagem do cartão do tema: os mesmos itens, cada um com fonte, versão e captura (CA008-20)."""
    n = servico.novidades_tema(con, codigo[:80], hoje=tempo.hoje_local(request.app.state.relogio))
    if n is None:
        raise HTTPException(404, "Tema inexistente no Perfil Fiscal vigente.")
    contexto = {"titulo": f"Novidades: {n.nome}", "novidades": n, "atualizacao": n.atualizacao}
    return renderizar(request, "dashboard/tema.html", contexto)
