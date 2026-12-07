"""Chatbot (007) na API: `POST /api/chat/perguntas` e `GET /api/chat/historico`.

Mesmo serviço da tela (`painel.chatbot.resposta.responder`) e a mesma configuração carregada na subida
(`painel.web.rotas.chat`): a pergunta é mascarada (CPF/CNPJ) antes de buscar, gravar e montar o prompt, e a API só
devolve a versão mascarada (D007-08). Perguntar exige `USAR_CHATBOT` (D007-01: leitura também usa), com CSRF no
cabeçalho; o histórico exige `VER_AUDITORIA` (D007-03).
"""

from __future__ import annotations

from typing import Annotated

import psycopg
from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request

from painel.acesso.autorizacao import exige
from painel.acesso.contexto import ContextoAcesso
from painel.acesso.perfis import Permissao
from painel.chatbot import persistencia, resposta
from painel.web.api import esquemas
from painel.web.api.erros import ErroValidacao
from painel.web.banco import conexao
from painel.web.rotas import chat as telas

roteador = APIRouter(tags=["chatbot"])

PAGINA_MAXIMA = 999_999


@roteador.post(
    "/chat/perguntas",
    response_model=esquemas.ResultadoPergunta,
    responses={503: {"model": esquemas.Erro, "description": "Armazenamento de arquivos não configurado"}},
)
def perguntar(
    request: Request,
    corpo: Annotated[esquemas.Pergunta, Body()],
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.USAR_CHATBOT))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> esquemas.ResultadoPergunta:
    armazenamento = request.app.state.armazenamento
    if armazenamento is None:
        raise HTTPException(503, telas.ERRO_ARMAZENAMENTO)
    dep = resposta.Dependencias(
        con=con,
        armazenamento=armazenamento,
        relogio=request.app.state.relogio,
        ambiente=request.app.state.cfg.ambiente,
        cfg=telas._CFG,
        tarefas=telas._TAREFAS,
        embedder=telas._EMBEDDER,
    )
    autor = persistencia.Autor(
        origem="web", ator_id=ctx.ator_id, ator_nome=ctx.nome, perfil=str(ctx.perfil), sessao_id=ctx.sessao_id
    )
    try:
        r = resposta.responder(dep, corpo.pergunta, autor)
    except resposta.PerguntaInvalida as erro:
        raise ErroValidacao({"pergunta": str(erro)}) from None
    return esquemas.ResultadoPergunta(
        pergunta=r.pergunta,
        resposta=esquemas.RespostaChat.model_validate(r.para_template()),
        modo_demo=True,  # gerador extrativo, como a tela
        aviso_independente=telas._CFG.mensagens.independente,
    )


@roteador.get("/chat/historico", response_model=esquemas.HistoricoChat)
def historico(
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER_AUDITORIA))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
    pagina: Annotated[int, Query(ge=1, le=PAGINA_MAXIMA)] = 1,
) -> esquemas.HistoricoChat:
    h = persistencia.historico(con, pagina)
    return esquemas.HistoricoChat.model_validate(h)
