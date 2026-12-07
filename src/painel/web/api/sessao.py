"""`GET /api/sessao` (quem está no painel, permissões e token CSRF) e `GET /api/estado` (última atualização e saúde
da coleta). Reaproveita a sessão do `exige` e as consultas do Dashboard (008).

Entrada e saída da SPA (`/app/entrar`), com a mesma regra do formulário (`painel.web.rotas.acesso.autenticar`):

- `GET /api/sessao/entrada` e `POST /api/sessao` são as únicas rotas públicas da API (antes do login não há
  sessão para o `exige`). O CSRF é o de pré-sessão (cookie `painel_login`), só pelo cabeçalho `X-CSRF-Token`, e o
  `POST` confere `Origin`/`Referer`, o limite de tentativas e audita recusa e sucesso.
- `POST /api/sessao/sair` exige sessão e o CSRF da sessão, como qualquer `POST` da API.
"""

from __future__ import annotations

from typing import Annotated

import psycopg
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, Response

from painel.acesso import csrf
from painel.acesso.autorizacao import contexto_opcional, exige
from painel.acesso.contexto import ContextoAcesso
from painel.acesso.perfis import MATRIZ, Permissao
from painel.dashboard import consultas as dashboard_consultas
from painel.dashboard import servico as dashboard
from painel.resumo_dia.frases import primeiro_nome
from painel.web.api import erros, esquemas
from painel.web.banco import conexao
from painel.web.rotas import acesso

roteador = APIRouter(tags=["sessão"])

AMBIENTES_FICTICIOS = frozenset({"dev", "demo"})  # mesmos dos rótulos "dados fictícios" do `render`
DESTINO_PADRAO = erros.PREFIXO_SPA  # sem destino (ou destino recusado), a entrada da SPA leva ao início da SPA
_RESPOSTAS_ENTRAR = {
    401: {"model": esquemas.Erro, "description": "Usuário ou senha inválidos (`credencial`)"},
    403: {"model": esquemas.Erro, "description": "CSRF de pré-sessão ou origem inválidos (`csrf`)"},
    429: {"model": esquemas.Erro, "description": "Bloqueio por tentativas sem sucesso (`bloqueio`)"},
}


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


@roteador.get("/sessao/entrada", response_model=esquemas.Entrada, response_model_exclude_none=True)
def entrada(
    request: Request,
    ctx: Annotated[ContextoAcesso | None, Depends(contexto_opcional)],
    destino: str | None = None,
) -> Response:
    """Pública. Sem sessão: cria ou renova o cookie de pré-sessão e devolve o token CSRF dele. Com sessão: só
    `ja_autenticado` e o destino (a tela vai direto para ele)."""
    alvo = acesso.destino_seguro(destino, DESTINO_PADRAO)
    if ctx is not None:
        return JSONResponse(
            esquemas.Entrada(ja_autenticado=True, destino=alvo).model_dump(mode="json", exclude_none=True)
        )
    pre_sessao = acesso.pre_sessao_atual_ou_nova(request)
    corpo = esquemas.Entrada(
        ja_autenticado=False,
        destino=alvo,
        csrf=csrf.token_de_pre_sessao(pre_sessao),
        provedor=request.app.state.provedor.nome,
        modo="usuario_senha",
    )
    resposta = JSONResponse(corpo.model_dump(mode="json", exclude_none=True))
    acesso.definir_pre_sessao(resposta, request, pre_sessao)
    return resposta


@roteador.post("/sessao", response_model=esquemas.ResultadoEntrada, responses=_RESPOSTAS_ENTRAR)
def entrar(request: Request, corpo: esquemas.Entrar, con: Annotated[psycopg.Connection, Depends(conexao)]) -> Response:
    """Pública. Mesma regra do `POST /entrar` (`acesso.autenticar`); o CSRF de pré-sessão vem só no cabeçalho."""
    alvo = acesso.destino_seguro(corpo.destino, DESTINO_PADRAO)
    request.state.ctx = None
    resultado = acesso.autenticar(
        request,
        con,
        usuario=acesso.aparar_usuario(corpo.usuario),
        senha=corpo.senha,
        csrf_enviado=request.headers.get(csrf.CABECALHO),
    )
    if resultado.token is None:
        return erros.resposta(resultado.status, resultado.motivo, resultado.mensagem)
    resposta = JSONResponse(esquemas.ResultadoEntrada(destino=alvo).model_dump(mode="json"))
    acesso.definir_sessao_nova(resposta, request, resultado.token)
    return resposta


@roteador.post("/sessao/sair", response_model=esquemas.ResultadoSaida)
def sair(
    request: Request,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> Response:
    acesso.encerrar_sessao(request, con, ctx)
    resposta = JSONResponse(esquemas.ResultadoSaida(entrar=acesso.url_entrar(msg="saiu")).model_dump(mode="json"))
    acesso.apagar_sessao(resposta, request)
    return resposta
