"""Filtro de relevância (004) na API: feed, detalhe do item, texto extraído do item (visualizador da 008),
Descartados, reclassificação e confirmação de descarte.

A configuração da 004 (carregada na subida) e a regra da justificativa ficam aqui desde que as telas Jinja2 saíram
(20/12/2026, ADR-100). Ordem do feed por código, decisão com auditoria na mesma transação, `RECLASSIFICAR` conferido no
servidor pelo `exige` (com CSRF no cabeçalho). Conflito de versão → 409; justificativa ou decisão inválida → 422 com
`campos`.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Annotated, Literal

import psycopg
from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request

from painel.acesso.autorizacao import exige
from painel.acesso.contexto import ContextoAcesso
from painel.acesso.perfis import Permissao
from painel.dashboard import origem
from painel.dashboard import texto as dtexto
from painel.nucleo import tempo
from painel.relevancia import config as rconfig
from painel.relevancia import consultas, persistencia, servico
from painel.relevancia.config import PRESUMIDO_365
from painel.web import presumidos
from painel.web.api import apoio, esquemas
from painel.web.api.apoio import item_id as _item_id
from painel.web.api.erros import ErroValidacao
from painel.web.api.mensagens import MENSAGENS
from painel.web.banco import conexao

roteador = APIRouter(tags=["relevância"])

_CFG = rconfig.carregar()  # falha alta na subida se o arquivo estiver inválido (Princípio 5)
# PRESUMIDO(fis-d004-12): faixa de 31 a 365 dias só sobe para média com alteração estrutural
presumidos.registrar(PRESUMIDO_365, _CFG.presumidos[PRESUMIDO_365])

PAGINA_MAXIMA = 999_999
LIMITE_BIGINT = 2**63 - 1  # ids bigserial (extração e versão do documento)
_RESPOSTAS_DECISAO = {
    404: {"model": esquemas.Erro, "description": "Item inexistente"},
    409: {"model": esquemas.Erro, "description": "A avaliação mudou desde que foi aberta"},
}


def _detalhe(con: psycopg.Connection, item_id: str) -> esquemas.DetalheItem:
    d = consultas.detalhe_item(con, item_id, cfg=_CFG)
    if d is None:
        raise HTTPException(404, "Item inexistente ou ainda sem avaliação de relevância.")
    campos = {nome: getattr(d, nome) for nome in d.__dataclass_fields__}
    # 008-T07 (CA008-08): versões arquivadas (hash, captura, original) e diagnóstico, os da página do item
    o = origem.origem(con, item_id)
    # fis-d008-visualizador-texto: o link principal é o documento (versão mais recente); a página da fonte continua
    # em `item.url_fonte`; o texto vigente abre no visualizador da SPA
    return esquemas.DetalheItem.model_validate(
        SimpleNamespace(
            **campos,
            origem=o,
            url_documento=o.versoes[0].url if o.versoes else None,
            texto_href=origem.texto_href(item_id) if dtexto.tem_texto(con, item_id) else None,
        )
    )


def _justificativa(valor: str, erros: dict[str, str]) -> str:
    """Obrigatória, entre `JUSTIFICATIVA_MIN` e `JUSTIFICATIVA_MAX` caracteres (`apoio.justificativa`)."""
    return apoio.justificativa(valor, erros)


def _temas(con: psycopg.Connection) -> tuple[tuple[str, str], ...]:
    from painel.referencia.perfil import LeitorPerfil, PerfilAusente

    try:
        p = LeitorPerfil().vigente(con)
    except PerfilAusente:
        return ()
    return tuple((c, t.nome) for c, t in p.temas.items())


# ---- leitura -----------------------------------------------------------------------------------------


@roteador.get("/feed", response_model=esquemas.Feed)
def feed(
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
    aba: Annotated[Literal["governo", "mercado"], Query()] = "governo",
    tema: Annotated[str | None, Query(max_length=80)] = None,
    pagina: Annotated[int, Query(ge=1, le=PAGINA_MAXIMA)] = 1,
    fonte: Annotated[str | None, Query(max_length=80)] = None,
    relevancia: Annotated[Literal["alta", "media", "baixa"] | None, Query()] = None,
    efeito: Annotated[esquemas.Efeito | None, Query()] = None,
) -> esquemas.Feed:
    """Filtros da spec 008 (D008-13, CA008-14, CA008-22): `fonte`, `relevancia` e, só no Governo, `efeito`."""
    temas = _temas(con)
    fontes = consultas.fontes_do_feed(con, aba)
    tema, fonte = tema or None, fonte or None
    erros: dict[str, str] = {}
    if tema is not None and tema not in {c for c, _ in temas}:
        erros["tema"] = "Tema inexistente no Perfil Fiscal vigente."
    if fonte is not None and fonte not in {c for c, _ in fontes}:
        erros["fonte"] = "Fonte sem itens nesta aba."
    if efeito is not None and aba != "governo":
        erros["efeito"] = "O filtro por efeito vale só para o Feed Governo."
    if erros:
        raise ErroValidacao(erros)
    r = consultas.feed(con, aba, tema, pagina, cfg=_CFG, fonte=fonte, relevancia=relevancia, efeito=efeito)
    return esquemas.Feed(
        aba=aba,
        tema=tema,
        temas=[esquemas.Tema(codigo=c, nome=n) for c, n in temas],
        fonte=fonte,
        relevancia=relevancia,
        efeito=efeito,
        fontes=[esquemas.Tema(codigo=c, nome=n) for c, n in fontes],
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
    return _detalhe(con, _item_id(item_id))


@roteador.get(
    "/itens/{item_id}/texto",
    response_model=esquemas.TextoItem,
    responses={404: {"model": esquemas.Erro, "description": "Item, extração ou arquivo do texto inexistente"}},
)
def texto_item(
    request: Request,
    item_id: str,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
    extracao: Annotated[int | None, Query(ge=1, le=LIMITE_BIGINT, description="Id da extração")] = None,
    versao: Annotated[
        int | None,
        Query(ge=1, le=LIMITE_BIGINT, description="Id da versão do documento: a extração mais recente dela"),
    ] = None,
) -> esquemas.TextoItem:
    """Texto extraído (só texto puro; PRESUMIDO fis-d008-visualizador-texto). Sem parâmetro: o texto vigente do item.
    A extração (ou a versão) tem de ser do item, direto ou pelo capítulo; senão 404."""
    item_id = _item_id(item_id)
    if extracao is not None and versao is not None:
        raise ErroValidacao({"geral": "Informe a extração ou a versão, não as duas."})
    arm = request.app.state.armazenamento
    if arm is None:
        raise HTTPException(503, "Armazenamento de arquivos não configurado (PAINEL_ARQUIVOS_DIR).")
    try:
        t = dtexto.texto_do_item(con, arm, item_id, extracao_id=extracao, versao_id=versao)
    except dtexto.TextoIndisponivel:
        raise HTTPException(404, "O texto extraído não está disponível; avise a equipe ClearAI.") from None
    if t is None:
        raise HTTPException(404, "Item sem texto extraído para esta extração ou versão.")
    return esquemas.TextoItem.model_validate(t)


@roteador.get("/relevancia/descartados", response_model=esquemas.Descartados)
def descartados(
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
    pagina: Annotated[int, Query(ge=1, le=PAGINA_MAXIMA)] = 1,
) -> esquemas.Descartados:
    return esquemas.Descartados.model_validate(consultas.descartados(con, pagina, cfg=_CFG))


# ---- decisões ----------------------------------------------------------------------------------------


@roteador.post("/itens/{item_id}/reclassificar", response_model=esquemas.ResultadoDecisao, responses=_RESPOSTAS_DECISAO)
def reclassificar(
    request: Request,
    item_id: str,
    corpo: Annotated[esquemas.Reclassificar, Body()],
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.RECLASSIFICAR))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> esquemas.ResultadoDecisao:
    item_id = _item_id(item_id)
    erros: dict[str, str] = {}
    justificativa = _justificativa(corpo.justificativa, erros)
    if erros:
        raise ErroValidacao(erros)
    try:
        servico.reclassificar(con, ctx, item_id, corpo.numero_base, corpo.relevancia, justificativa,
                              hoje=tempo.hoje_local(request.app.state.relogio), cfg=_CFG)  # fmt: skip
    except persistencia.ConflitoDeVersao as erro:
        raise HTTPException(409, str(erro)) from None
    except servico.DecisaoInvalida as erro:
        raise ErroValidacao({"geral": str(erro)}) from None
    return esquemas.ResultadoDecisao(mensagem=MENSAGENS["reclassificado"], item=_detalhe(con, item_id))


@roteador.post(
    "/itens/{item_id}/confirmar-descarte", response_model=esquemas.ResultadoDecisao, responses=_RESPOSTAS_DECISAO
)
def confirmar_descarte(
    item_id: str,
    corpo: Annotated[esquemas.ConfirmarDescarte, Body()],
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.RECLASSIFICAR))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> esquemas.ResultadoDecisao:
    item_id = _item_id(item_id)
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
    return esquemas.ResultadoDecisao(mensagem=MENSAGENS["descarte_confirmado"], item=_detalhe(con, item_id))
