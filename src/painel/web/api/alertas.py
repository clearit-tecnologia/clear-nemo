"""Alertas (009) na API: caixa da lista `fiscal`, detalhe e estado de leitura por pessoa.

Mesmas consultas das telas Jinja (`painel.web.rotas.alertas`): abrir o alerta pelo detalhe marca como lido (como a
tela); alerta da equipe ClearAI ou inexistente → 404. O estado de leitura é da própria pessoa, então `VER` basta
(com CSRF no cabeçalho nos POSTs), como nas telas.

O corpo do e-mail vem em `corpo_blocos` (texto puro, para o front exibir sem injetar HTML) e em `corpo_html`, só para
a prévia fiel (ver a descrição do campo em `esquemas.DetalheAlerta`).
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

import psycopg
from fastapi import APIRouter, Body, Depends, HTTPException, Query

from painel.acesso.autorizacao import exige
from painel.acesso.contexto import ContextoAcesso
from painel.acesso.perfis import Permissao
from painel.alertas import consultas, corpo
from painel.alertas import presumidos as presumidos_009
from painel.web import presumidos
from painel.web.api import esquemas
from painel.web.api.erros import ErroValidacao
from painel.web.api.revisao import id_ou_404
from painel.web.banco import conexao
from painel.web.render import MENSAGENS
from painel.web.rotas import alertas as telas  # noqa: F401  # registra os presumidos da 009 (como a tela)

roteador = APIRouter(tags=["alertas"])

PAGINA_MAXIMA = 999_999
MSG_NAO_ENCONTRADO = "Alerta não encontrado."
TIPOS_FILTRO = tuple((k, v) for k, v in consultas.TIPOS_ROTULO.items() if k not in consultas.TIPOS_RESUMO)


def _href(alerta_id: str) -> str:
    return f"/alertas/{alerta_id}"


def _alerta(a: dict[str, Any]) -> esquemas.Alerta:
    return esquemas.Alerta.model_validate({**a, "href": _href(a["id"])})


def _nao_lidos(con: psycopg.Connection, ctx: ContextoAcesso) -> int:
    return sum(consultas.nao_lidos_por_tipo(con, ctx.ator_id).values())


@roteador.get("/alertas", response_model=esquemas.ListaAlertas)
def lista(
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
    estado: Annotated[Literal["nao_lidos", "lidos", "todos"], Query()] = "todos",
    tipo: Annotated[str | None, Query(max_length=40)] = None,
    pagina: Annotated[int, Query(ge=1, le=PAGINA_MAXIMA)] = 1,
) -> esquemas.ListaAlertas:
    tipo = tipo or None
    if tipo is not None and tipo not in dict(TIPOS_FILTRO):
        raise ErroValidacao({"tipo": "Tipo de alerta inexistente."})
    r = consultas.listar(con, ctx.ator_id, estado=estado, tipo=tipo, pagina=pagina)
    return esquemas.ListaAlertas(
        falhas_envio=consultas.falhas_envio(con),
        alertas=[_alerta(a) for a in r.alertas],
        contagem=esquemas.ContagemAlertas(nao_lidos=r.nao_lidos, total=r.total),
        resumos=[esquemas.ResumoAlerta.model_validate({**x, "href": _href(x["id"])}) for x in r.resumos],
        tipos=[esquemas.Opcao(valor=v, rotulo=rot) for v, rot in TIPOS_FILTRO],
        pagina=pagina,
        tem_proxima=r.tem_proxima,
        presumidos=[esquemas.Presumido.model_validate(presumidos.PRESUMIDOS[p]) for p in presumidos_009.IDS_TELA],
    )


@roteador.get("/alertas/{alerta_id}", response_model=esquemas.DetalheAlerta, responses={404: {"model": esquemas.Erro}})
def detalhe(
    alerta_id: str,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> esquemas.DetalheAlerta:
    """Abrir marca como lido para quem abriu (como a tela)."""
    aid = id_ou_404(alerta_id, MSG_NAO_ENCONTRADO)
    if not consultas.marcar(con, aid, ctx.ator_id, lido=True):
        raise HTTPException(404, MSG_NAO_ENCONTRADO)
    d = consultas.detalhe(con, aid, ctx.ator_id)
    if d is None:
        raise HTTPException(404, MSG_NAO_ENCONTRADO)
    blocos = corpo.blocos(d["corpo_html"])
    return esquemas.DetalheAlerta(
        alerta=_alerta(d["alerta"]),
        itens=[esquemas.ItemAlerta.model_validate(i) for i in d["itens"]],
        continuacoes=[esquemas.Continuacao.model_validate({**c, "href": _href(c["id"])}) for c in d["continuacoes"]],
        corpo_blocos=esquemas.CorpoBlocos.model_validate(blocos) if blocos else None,
        corpo_html=d["corpo_html"],
    )


@roteador.post(
    "/alertas/{alerta_id}/nao-lido",
    response_model=esquemas.ResultadoMarcacao,
    responses={404: {"model": esquemas.Erro}},
)
def nao_lido(
    alerta_id: str,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> esquemas.ResultadoMarcacao:
    aid = id_ou_404(alerta_id, MSG_NAO_ENCONTRADO)
    if not consultas.marcar(con, aid, ctx.ator_id, lido=False):
        raise HTTPException(404, MSG_NAO_ENCONTRADO)
    return esquemas.ResultadoMarcacao(
        mensagem=MENSAGENS["alerta_nao_lido"].texto, marcados=1, nao_lidos=_nao_lidos(con, ctx)
    )


@roteador.post("/alertas/marcar-lidos", response_model=esquemas.ResultadoMarcacao)
def marcar_lidos(
    corpo_: Annotated[esquemas.MarcarLidos, Body()],
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> esquemas.ResultadoMarcacao:
    """`ids`: só estes (os de fora da lista do painel são ignorados); `filtros.tipo`: todos os não lidos do tipo;
    sem os dois: todos os não lidos (como o botão da tela)."""
    if corpo_.ids is not None and corpo_.filtros is not None:
        raise ErroValidacao({"geral": "Envie `ids` ou `filtros`, não os dois."})
    if corpo_.ids is not None:
        with con.transaction():
            marcados = sum(consultas.marcar(con, str(i), ctx.ator_id, lido=True) for i in dict.fromkeys(corpo_.ids))
    else:
        tipo = corpo_.filtros.tipo if corpo_.filtros else None
        if tipo is not None and tipo not in consultas.TIPOS_ROTULO:
            raise ErroValidacao({"filtros.tipo": "Tipo de alerta inexistente."})
        marcados = consultas.marcar_todos_lidos(con, ctx.ator_id, tipo=tipo)
    return esquemas.ResultadoMarcacao(
        mensagem=MENSAGENS["alertas_lidos"].texto, marcados=marcados, nao_lidos=_nao_lidos(con, ctx)
    )
