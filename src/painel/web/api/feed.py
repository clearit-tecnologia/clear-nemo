"""Filtro de relevância (004) na API: feed, detalhe do item, Descartados, reclassificação e confirmação de descarte.

Mesmas consultas, serviço e regras das telas Jinja (`painel.web.rotas.feed`): ordem do feed por código, decisão com
auditoria na mesma transação, `RECLASSIFICAR` conferido no servidor pelo `exige` (com CSRF no cabeçalho).
Conflito de versão → 409; justificativa ou decisão inválida → 422 com `campos`.
"""

from __future__ import annotations

from typing import Annotated, Literal

import psycopg
from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request

from painel.acesso.autorizacao import exige
from painel.acesso.contexto import ContextoAcesso
from painel.acesso.perfis import Permissao
from painel.nucleo import tempo
from painel.relevancia import consultas, persistencia, servico
from painel.web.api import esquemas
from painel.web.api.erros import ErroValidacao
from painel.web.banco import conexao
from painel.web.render import MENSAGENS
from painel.web.rotas import feed as telas

roteador = APIRouter(tags=["relevância"])

PAGINA_MAXIMA = 999_999
_RESPOSTAS_DECISAO = {
    404: {"model": esquemas.Erro, "description": "Item inexistente"},
    409: {"model": esquemas.Erro, "description": "A avaliação mudou desde que foi aberta"},
}


def _detalhe(con: psycopg.Connection, item_id: str) -> esquemas.DetalheItem:
    d = consultas.detalhe_item(con, item_id, cfg=telas._cfg())
    if d is None:
        raise HTTPException(404, "Item inexistente ou ainda sem avaliação de relevância.")
    return esquemas.DetalheItem.model_validate(d)


def _justificativa(valor: str, erros: dict[str, str]) -> str:
    """Mesmas regras e mensagens do formulário das telas (`rotas.feed._justificativa`)."""
    valor = valor.strip()
    if not valor:
        erros["justificativa"] = "Informe a justificativa (obrigatória)."
    elif len(valor) < telas.JUSTIFICATIVA_MIN:
        erros["justificativa"] = f"A justificativa precisa de pelo menos {telas.JUSTIFICATIVA_MIN} caracteres."
    elif len(valor) > telas.JUSTIFICATIVA_MAX:
        erros["justificativa"] = f"A justificativa tem {len(valor)} caracteres; o limite é {telas.JUSTIFICATIVA_MAX}."
    return valor


# ---- leitura -----------------------------------------------------------------------------------------


@roteador.get("/feed", response_model=esquemas.Feed)
def feed(
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
    aba: Annotated[Literal["governo", "mercado"], Query()] = "governo",
    tema: Annotated[str | None, Query(max_length=80)] = None,
    pagina: Annotated[int, Query(ge=1, le=PAGINA_MAXIMA)] = 1,
) -> esquemas.Feed:
    temas = telas._temas(con)
    tema = tema or None
    if tema is not None and tema not in {c for c, _ in temas}:
        raise ErroValidacao({"tema": "Tema inexistente no Perfil Fiscal vigente."})
    r = consultas.feed(con, aba, tema, pagina, cfg=telas._cfg())
    return esquemas.Feed(
        aba=aba,
        tema=tema,
        temas=[esquemas.Tema(codigo=c, nome=n) for c, n in temas],
        principais=[esquemas.ItemFeed.model_validate(i) for i in r.principais],
        baixa=[esquemas.ItemFeed.model_validate(i) for i in r.baixa],
        contagens=esquemas.ContagensFeed.model_validate(r.contagens),
        paginacao=esquemas.Paginacao.model_validate(r.paginacao),
    )


@roteador.get("/itens/{item_id}", response_model=esquemas.DetalheItem, responses={404: {"model": esquemas.Erro}})
def item(
    item_id: str,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> esquemas.DetalheItem:
    return _detalhe(con, telas._item_id(item_id))


@roteador.get("/relevancia/descartados", response_model=esquemas.Descartados)
def descartados(
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
    pagina: Annotated[int, Query(ge=1, le=PAGINA_MAXIMA)] = 1,
) -> esquemas.Descartados:
    return esquemas.Descartados.model_validate(consultas.descartados(con, pagina, cfg=telas._cfg()))


# ---- decisões ----------------------------------------------------------------------------------------


@roteador.post("/itens/{item_id}/reclassificar", response_model=esquemas.ResultadoDecisao, responses=_RESPOSTAS_DECISAO)
def reclassificar(
    request: Request,
    item_id: str,
    corpo: Annotated[esquemas.Reclassificar, Body()],
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.RECLASSIFICAR))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> esquemas.ResultadoDecisao:
    item_id = telas._item_id(item_id)
    erros: dict[str, str] = {}
    justificativa = _justificativa(corpo.justificativa, erros)
    if erros:
        raise ErroValidacao(erros)
    try:
        servico.reclassificar(con, ctx, item_id, corpo.numero_base, corpo.relevancia, justificativa,
                              hoje=tempo.hoje_local(request.app.state.relogio), cfg=telas._cfg())  # fmt: skip
    except persistencia.ConflitoDeVersao as erro:
        raise HTTPException(409, str(erro)) from None
    except servico.DecisaoInvalida as erro:
        raise ErroValidacao({"geral": str(erro)}) from None
    return esquemas.ResultadoDecisao(mensagem=MENSAGENS["reclassificado"].texto, item=_detalhe(con, item_id))


@roteador.post(
    "/itens/{item_id}/confirmar-descarte", response_model=esquemas.ResultadoDecisao, responses=_RESPOSTAS_DECISAO
)
def confirmar_descarte(
    item_id: str,
    corpo: Annotated[esquemas.ConfirmarDescarte, Body()],
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.RECLASSIFICAR))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> esquemas.ResultadoDecisao:
    item_id = telas._item_id(item_id)
    erros: dict[str, str] = {}
    justificativa = _justificativa(corpo.justificativa, erros)
    if erros:
        raise ErroValidacao(erros)
    try:
        servico.confirmar_descarte(con, ctx, item_id, str(corpo.avaliacao_id), justificativa)
    except persistencia.ConflitoDeVersao as erro:
        raise HTTPException(409, str(erro)) from None
    except servico.DecisaoInvalida as erro:
        raise ErroValidacao({"geral": str(erro)}) from None
    return esquemas.ResultadoDecisao(mensagem=MENSAGENS["descarte_confirmado"].texto, item=_detalhe(con, item_id))
