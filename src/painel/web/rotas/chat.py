"""Chatbot (spec 007; versão da demo): `GET`/`POST /chat` e `GET /chat/historico`.

- `POST /chat` é um formulário simples (sem SSE): a resposta extrativa sai em menos de 1 s. CSRF e permissão
  `USAR_CHATBOT` pelo `exige` (D007-01: leitura também usa).
- A pergunta é mascarada (CPF/CNPJ) antes de buscar, gravar e montar o prompt; a tela mostra só a versão mascarada
  (D007-08). Cada pergunta é independente (D007-05).
- `GET /chat/historico` exige `VER_AUDITORIA` (D007-03: só administradoras).
"""

from __future__ import annotations

from typing import Annotated, Any

import psycopg
from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, Response
from starlette.datastructures import FormData

from painel import chatbot
from painel.acesso.autorizacao import exige
from painel.acesso.contexto import ContextoAcesso
from painel.acesso.perfis import Permissao
from painel.chatbot import embeddings, persistencia, resposta
from painel.nucleo.ia.configuracao import carregar_tarefas
from painel.web import presumidos
from painel.web.banco import conexao
from painel.web.componentes import Pagina
from painel.web.render import renderizar
from painel.web.rotas import _formulario as f

roteador = APIRouter()

# Falha alta na subida se a configuração estiver inválida (Princípio 5).
_CFG = chatbot.carregar()
_TAREFAS = carregar_tarefas()
_EMBEDDER = embeddings.carregar()
if _CFG.tabelas_svrs.presumido:
    # PRESUMIDO(fis-d001-12-svrs): link oficial da consulta de CST/cClassTrib no SVRS
    presumidos.registrar(_CFG.tabelas_svrs.presumido, "Link oficial da consulta de CST e cClassTrib no portal do SVRS")

ERRO_ARMAZENAMENTO = (
    "O chatbot está indisponível: o armazenamento de arquivos não foi configurado (PAINEL_ARQUIVOS_DIR)."
)


def _tela(request: Request, ctx: ContextoAcesso, *, status: int = 200, **extra: Any) -> HTMLResponse:
    contexto = {
        "titulo": "Chatbot",
        "pergunta": None,
        "resposta": None,
        "erro": None,
        "aviso_independente": _CFG.mensagens.independente,
        "modo_demo": True,  # gerador extrativo: resposta montada dos trechos, sem IA generativa
        "pode_ver_historico": ctx.pode(Permissao.VER_AUDITORIA),
    }
    return renderizar(request, "chat/index.html", contexto | extra, status=status)


@roteador.get("/chat", response_class=HTMLResponse, include_in_schema=False)
def chat(request: Request, ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.USAR_CHATBOT))]) -> Response:
    return _tela(request, ctx)


@roteador.post("/chat", response_class=HTMLResponse, include_in_schema=False)
def perguntar(
    request: Request,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.USAR_CHATBOT))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
    form: Annotated[FormData, Depends(f.formulario)],
) -> Response:
    erros: dict[str, str] = {}
    texto = f.texto(form, "pergunta", erros, maximo=_CFG.pergunta.max_caracteres)
    if erros:
        return _tela(request, ctx, status=422, erro=erros["pergunta"])
    armazenamento = request.app.state.armazenamento
    if armazenamento is None:
        return _tela(request, ctx, status=503, erro=ERRO_ARMAZENAMENTO)
    dep = resposta.Dependencias(
        con=con,
        armazenamento=armazenamento,
        relogio=request.app.state.relogio,
        ambiente=request.app.state.cfg.ambiente,
        cfg=_CFG,
        tarefas=_TAREFAS,
        embedder=_EMBEDDER,
    )
    autor = persistencia.Autor(
        origem="web", ator_id=ctx.ator_id, ator_nome=ctx.nome, perfil=str(ctx.perfil), sessao_id=ctx.sessao_id
    )
    try:
        r = resposta.responder(dep, texto or "", autor)
    except resposta.PerguntaInvalida as erro:
        return _tela(request, ctx, status=422, erro=str(erro))
    return _tela(request, ctx, pergunta=r.pergunta, resposta=r.para_template())


@roteador.get("/chat/historico", response_class=HTMLResponse, include_in_schema=False)
def historico(
    request: Request,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER_AUDITORIA))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> Response:
    bruto = request.query_params.get("pagina")
    pagina = int(bruto) if bruto and bruto.isdigit() and 0 < len(bruto) <= 6 and int(bruto) >= 1 else 1
    h = persistencia.historico(con, pagina)
    proxima = f"/chat/historico?pagina={h.pagina + 1}" if h.tem_proxima else None
    primeira = "/chat/historico" if h.pagina > 1 else None
    return renderizar(
        request,
        "chat/historico.html",
        {
            "titulo": "Histórico de perguntas",
            "linhas": h.linhas,
            "paginacao": Pagina(proxima, primeira) if (proxima or primeira) else None,
        },
    )
