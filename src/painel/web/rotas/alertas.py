"""Tela dos alertas (spec 009): caixa da lista `fiscal` (P10), detalhe e estado de leitura por pessoa.

- `GET /alertas?estado=&tipo=&pagina=` → `alertas/lista.html`;
- `GET /alertas/{id}` → `alertas/detalhe.html` e marca o alerta como lido para quem abriu;
- `POST /alertas/{id}/nao-lido` e `POST /alertas/marcar-lidos` (CSRF pelo `exige`) → 303 para `/alertas`.
Alerta da equipe ClearAI ou inexistente → 404 (o painel nunca mostra a lista operacional).
"""

from __future__ import annotations

from typing import Annotated
from urllib.parse import urlencode
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from starlette.datastructures import FormData

from painel.acesso.autorizacao import exige
from painel.acesso.contexto import ContextoAcesso
from painel.acesso.perfis import Permissao
from painel.alertas import consultas
from painel.alertas import presumidos as presumidos_009
from painel.web.banco import conexao
from painel.web.componentes import CampoFiltro, Pagina
from painel.web.render import renderizar
from painel.web.rotas import _formulario as f

roteador = APIRouter()

presumidos_009.registrar()  # PRESUMIDO(m365-teams), PRESUMIDO(m365-email), PRESUMIDO(m365-clearai), C4

FILTROS = [
    CampoFiltro("estado", "Situação", "selecao", (("nao_lidos", "Não lidos"), ("lidos", "Lidos"))),
    CampoFiltro(
        "tipo",
        "Tipo",
        "selecao",
        tuple((k, v) for k, v in consultas.TIPOS_ROTULO.items() if k not in consultas.TIPOS_RESUMO),
    ),
]


def _pagina(valor: str | None) -> int:
    return int(valor) if valor and valor.isdigit() and 0 < len(valor) <= 6 and int(valor) >= 1 else 1


def _url(**params) -> str:
    validos = {k: v for k, v in params.items() if v not in (None, "")}
    return "/alertas" + (f"?{urlencode(validos)}" if validos else "")


@roteador.get("/alertas", response_class=HTMLResponse, include_in_schema=False)
def lista(
    request: Request,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> Response:
    q = request.query_params
    estado = q.get("estado") if q.get("estado") in ("nao_lidos", "lidos") else None
    tipo = q.get("tipo") if q.get("tipo") in consultas.TIPOS_ROTULO else None
    pagina = _pagina(q.get("pagina"))
    r = consultas.listar(con, ctx.ator_id, estado=estado or "todos", tipo=tipo, pagina=pagina)
    proxima = _url(estado=estado, tipo=tipo, pagina=pagina + 1) if r.tem_proxima else None
    primeira = _url(estado=estado, tipo=tipo) if pagina > 1 else None
    return renderizar(
        request,
        "alertas/lista.html",
        {
            "alertas": r.alertas,
            "falhas_envio": consultas.falhas_envio(con),
            "filtros": FILTROS,
            "valores": {"estado": estado or "", "tipo": tipo or ""},
            "contagem": {"nao_lidos": r.nao_lidos, "total": r.total},
            "paginacao": Pagina(proxima, primeira) if (proxima or primeira) else None,
            "resumos": r.resumos,
            "presumidos_ids": presumidos_009.IDS_TELA,
        },
    )


@roteador.get("/alertas/{alerta_id:uuid}", response_class=HTMLResponse, include_in_schema=False)
def detalhe(
    request: Request,
    alerta_id: UUID,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> Response:
    if not consultas.marcar(con, str(alerta_id), ctx.ator_id, lido=True):
        raise HTTPException(404, "Alerta não encontrado.")
    d = consultas.detalhe(con, str(alerta_id), ctx.ator_id)
    if d is None:
        raise HTTPException(404, "Alerta não encontrado.")
    return renderizar(request, "alertas/detalhe.html", d)


@roteador.post("/alertas/{alerta_id:uuid}/nao-lido", include_in_schema=False)
def nao_lido(
    alerta_id: UUID,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> Response:
    if not consultas.marcar(con, str(alerta_id), ctx.ator_id, lido=False):
        raise HTTPException(404, "Alerta não encontrado.")
    return f.redirecionar("/alertas", "alerta_nao_lido")


@roteador.post("/alertas/marcar-lidos", include_in_schema=False)
def marcar_lidos(
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
    form: Annotated[FormData, Depends(f.formulario)],
) -> Response:
    erros: dict[str, str] = {}
    tipo = f.texto(form, "tipo", erros, maximo=40)
    tipo = tipo if tipo in consultas.TIPOS_ROTULO else None
    consultas.marcar_todos_lidos(con, ctx.ator_id, tipo=tipo)
    destino = _url(tipo=tipo)
    return RedirectResponse(destino + ("&" if "?" in destino else "?") + "msg=alertas_lidos", status_code=303)
