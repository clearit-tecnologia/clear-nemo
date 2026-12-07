"""`GET /api/sessao` (quem está no painel, permissões e token CSRF) e `GET /api/estado` (última atualização e saúde
da coleta). Reaproveita a sessão do `exige` e as consultas do Dashboard (008)."""

from __future__ import annotations

from typing import Annotated

import psycopg
from fastapi import APIRouter, Depends, Request

from painel.acesso.autorizacao import exige
from painel.acesso.contexto import ContextoAcesso
from painel.acesso.perfis import MATRIZ, Permissao
from painel.dashboard import consultas as dashboard_consultas
from painel.dashboard import servico as dashboard
from painel.resumo_dia.frases import primeiro_nome
from painel.web.api import esquemas
from painel.web.banco import conexao

roteador = APIRouter(tags=["sessão"])

AMBIENTES_FICTICIOS = frozenset({"dev", "demo"})  # mesmos dos rótulos "dados fictícios" do `render`


@roteador.get("/sessao", response_model=esquemas.Sessao)
def sessao(request: Request, ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))]) -> esquemas.Sessao:
    ambiente = request.app.state.cfg.ambiente
    return esquemas.Sessao(
        nome=ctx.nome or ctx.ator,
        primeiro_nome=primeiro_nome(ctx.nome, ctx.ator),
        perfil=ctx.perfil.value,
        permissoes=sorted(str(p) for p in MATRIZ[ctx.perfil]),
        csrf_token=ctx.csrf_token,
        ambiente=ambiente,
        demo=ambiente in AMBIENTES_FICTICIOS,
    )


@roteador.get("/estado", response_model=esquemas.Estado)
def estado(
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> esquemas.Estado:
    with con.transaction():
        con.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        atualizacao = dashboard_consultas.atualizacao(con)
        saude = dashboard.montar_saude(
            dashboard_consultas.fontes_saude(con), dashboard_consultas.fontes_silenciosas(con)
        )
    return esquemas.Estado(
        atualizacao=esquemas.Atualizacao.model_validate(atualizacao),
        saude=esquemas.Saude.model_validate(saude),
    )
