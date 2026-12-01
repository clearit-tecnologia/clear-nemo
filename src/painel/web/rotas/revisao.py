"""Telas da revisão (spec 006 §5.1, §5.5): fila, detalhe com decisão, ajuste e geração do plano de ação.

Os caminhos usam `{diagnostico_id:uuid}`: `/revisao/diagnosticos/{id}` (tela só leitura da 005) não é capturado.
Todo POST: `exige(...)` (sessão, perfil e CSRF) + serviço que confere a administradora fora de transação.
Sucesso → 303 com `?msg=`; erro de validação → 422 com `erros` (lista) e `form`; corrida/estado → 409.
"""

from __future__ import annotations

import logging
from typing import Annotated, Any
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, Response
from starlette.datastructures import FormData

from painel.acesso.autorizacao import administradoras_da_sessao, exige
from painel.acesso.contexto import ContextoAcesso
from painel.acesso.perfis import Permissao
from painel.diagnostico import consulta as dconsulta
from painel.nucleo import tempo
from painel.referencia.acesso import AcessoNegado, administradoras
from painel.revisao import (
    AREAS,
    PRESUMIDO_ACOMPANHANTE,
    PRESUMIDO_APROVACAO,
    Autor,
    Conflito,
    ErroValidacao,
    NaoEncontrado,
    consultas,
    decisao,
    geracao,
)
from painel.web import presumidos
from painel.web.banco import conexao
from painel.web.componentes import CampoFiltro
from painel.web.render import renderizar
from painel.web.rotas import _formulario as f

log = logging.getLogger(__name__)
roteador = APIRouter()

presumidos.registrar(PRESUMIDO_APROVACAO, "Uma administradora aprova o diagnóstico; sem dupla aprovação.")
presumidos.registrar(
    PRESUMIDO_ACOMPANHANTE,
    "Executor de qualquer área; acompanhante fiscal obrigatório, escolhido entre as administradoras.",
)

ESTADOS = (
    ("aguardando_revisao", "Aguardando revisão"),
    ("aprovado", "Aprovado"),
    ("ajustado", "Ajustado"),
    ("descartado", "Descartado"),
)
ESFORCOS = [
    {"valor": "baixo", "rotulo": "Baixo"},
    {"valor": "medio", "rotulo": "Médio"},
    {"valor": "alto", "rotulo": "Alto"},
]
MAX_LINHAS = 50


def autor_da_sessao(ctx: ContextoAcesso) -> Autor:
    return Autor(ator=ctx.ator, ator_id=ctx.ator_id, perfil=str(ctx.perfil), ip=ctx.ip, sessao_id=ctx.sessao_id)


def acompanhantes(ctx: ContextoAcesso) -> frozenset[str]:
    """PRESUMIDO(fis-d006-01): administradoras da lista `PAINEL_ADMINISTRADORAS` + a própria sessão, se ela é
    administradora pelo perfil (o login de teste e o SSO não dependem da lista)."""
    lista = set(administradoras())
    if ctx.pode(Permissao.REVISAR_DIAGNOSTICO):
        lista.add(ctx.ator.strip().casefold())
    return frozenset(lista)


def _uuid(valor: UUID) -> str:
    return str(valor)


def numero_base(form: FormData) -> int | None:
    v = form.get("numero_base")
    return int(v) if isinstance(v, str) and v.isdigit() and len(v) <= 6 else None


# ---- fila e detalhe --------------------------------------------------------------------------------------


@roteador.get("/revisao", response_class=HTMLResponse, include_in_schema=False)
def fila(
    request: Request,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> Response:
    q = request.query_params
    estado = q.get("estado") if q.get("estado") in dict(ESTADOS) else None
    relevancia = q.get("relevancia") if q.get("relevancia") in ("alta", "media") else None
    return renderizar(
        request,
        "revisao/fila.html",
        {
            "diagnosticos": consultas.fila(con, estado=estado, relevancia=relevancia),
            "filtros": [
                CampoFiltro("estado", "Estado", "selecao", ESTADOS),
                CampoFiltro("relevancia", "Relevância", "selecao", (("alta", "Alta"), ("media", "Média"))),
            ],
            "valores": {"estado": estado, "relevancia": relevancia},
        },
    )


def _detalhe(con: psycopg.Connection, diagnostico_id: str) -> dict[str, Any]:
    d = dconsulta.detalhe(con, diagnostico_id)
    if d is None:
        raise HTTPException(404, "Pré-diagnóstico não encontrado.")
    return d


def tela_detalhe(
    request: Request,
    ctx: ContextoAcesso,
    con: psycopg.Connection,
    diagnostico_id: str,
    *,
    erros: list[str] | None = None,
    form: dict[str, Any] | None = None,
    status: int = 200,
) -> Response:
    d = _detalhe(con, diagnostico_id)
    dec = consultas.decisao(con, diagnostico_id)
    return renderizar(
        request,
        "revisao/detalhe.html",
        {
            "d": d,
            "decisao": dec,
            "versoes": consultas.versoes_diagnostico(d),
            "juridico": consultas.juridico_pendente(con, diagnostico_id, d),
            "pode_decidir": dec is None and ctx.pode(Permissao.REVISAR_DIAGNOSTICO),
            "pode_gerar": ctx.pode(Permissao.GERIR_ACOES) and not consultas.tem_acoes(con, diagnostico_id),
            "numero_base": d["versao"]["numero"],
            "erros": erros or [],
            "form": form or {},
        },
        status=status,
    )


@roteador.get("/revisao/{diagnostico_id:uuid}", response_class=HTMLResponse, include_in_schema=False)
def detalhe(
    request: Request,
    diagnostico_id: UUID,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> Response:
    return tela_detalhe(request, ctx, con, _uuid(diagnostico_id))


# ---- decisão ---------------------------------------------------------------------------------------------


def _decidir(request: Request, ctx: ContextoAcesso, con: psycopg.Connection, diagnostico_id: str,
             form: FormData, qual: str) -> Response:  # fmt: skip
    _detalhe(con, diagnostico_id)  # 404 antes de qualquer validação
    eco = {"decisao": "aprovar" if qual == "aprovado" else "descartar", **f.valores_form(form)}
    try:
        decisao.decidir(
            con,
            diagnostico_id=diagnostico_id,
            decisao=qual,
            justificativa=form.get("justificativa") if isinstance(form.get("justificativa"), str) else None,
            autor=autor_da_sessao(ctx),
            agora=request.app.state.relogio.agora(),
            administradoras=administradoras_da_sessao(ctx, Permissao.REVISAR_DIAGNOSTICO),
            numero_base=numero_base(form),
        )
    except ErroValidacao as erro:
        return tela_detalhe(request, ctx, con, diagnostico_id, erros=erro.mensagens, form=eco, status=422)
    except Conflito as erro:
        return tela_detalhe(request, ctx, con, diagnostico_id, erros=[str(erro)], form=eco, status=409)
    except AcessoNegado:
        raise HTTPException(403, "O seu perfil não tem permissão para esta ação.") from None
    msg = "diagnostico_aprovado" if qual == "aprovado" else "diagnostico_descartado"
    return f.redirecionar(f"/revisao/{diagnostico_id}", msg)


@roteador.post("/revisao/{diagnostico_id:uuid}/aprovar", include_in_schema=False)
def aprovar(
    request: Request,
    diagnostico_id: UUID,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.REVISAR_DIAGNOSTICO))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
    form: Annotated[FormData, Depends(f.formulario)],
) -> Response:
    return _decidir(request, ctx, con, _uuid(diagnostico_id), form, "aprovado")


@roteador.post("/revisao/{diagnostico_id:uuid}/descartar", include_in_schema=False)
def descartar(
    request: Request,
    diagnostico_id: UUID,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.REVISAR_DIAGNOSTICO))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
    form: Annotated[FormData, Depends(f.formulario)],
) -> Response:
    return _decidir(request, ctx, con, _uuid(diagnostico_id), form, "descartado")


# ---- ajuste ----------------------------------------------------------------------------------------------


def _tela_ajuste(request: Request, d: dict[str, Any], form: dict[str, Any], erros: list[str], status: int) -> Response:
    return renderizar(
        request,
        "revisao/ajustar.html",
        {"d": d, "numero_base": d["versao"]["numero"], "form": form, "erros": erros},
        status=status,
    )


def _contornos_texto(d: dict[str, Any]) -> str:
    return "\n".join(c["alternativa"] for c in d.get("contornos") or [])


@roteador.get("/revisao/{diagnostico_id:uuid}/ajustar", response_class=HTMLResponse, include_in_schema=False)
def ver_ajuste(
    request: Request,
    diagnostico_id: UUID,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.REVISAR_DIAGNOSTICO))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> Response:
    did = _uuid(diagnostico_id)
    d = _detalhe(con, did)
    if consultas.decisao(con, did) is not None:
        return tela_detalhe(request, ctx, con, did, erros=[decisao.MSG_JA_DECIDIDO], status=409)
    return _tela_ajuste(request, d, {"como_afeta": d["como_afeta"], "como_contornar": _contornos_texto(d)}, [], 200)


@roteador.post("/revisao/{diagnostico_id:uuid}/ajustar", include_in_schema=False)
def ajustar(
    request: Request,
    diagnostico_id: UUID,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.REVISAR_DIAGNOSTICO))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
    form: Annotated[FormData, Depends(f.formulario)],
) -> Response:
    did = _uuid(diagnostico_id)
    d = _detalhe(con, did)
    eco = f.valores_form(form)
    erros_campo: dict[str, str] = {}
    como_afeta = f.texto(form, "como_afeta", erros_campo, maximo=decisao.LIMITE_TEXTO)
    como_contornar = f.texto(form, "como_contornar", erros_campo, maximo=decisao.LIMITE_TEXTO)
    if erros_campo:
        return _tela_ajuste(request, d, eco, list(erros_campo.values()), 422)
    try:
        decisao.ajustar(
            con,
            diagnostico_id=did,
            numero_base=numero_base(form),
            como_afeta=como_afeta,
            como_contornar=como_contornar,
            justificativa=form.get("justificativa") if isinstance(form.get("justificativa"), str) else None,
            autor=autor_da_sessao(ctx),
            agora=request.app.state.relogio.agora(),
            administradoras=administradoras_da_sessao(ctx, Permissao.REVISAR_DIAGNOSTICO),
        )
    except ErroValidacao as erro:
        return _tela_ajuste(request, d, eco, erro.mensagens, 422)
    except Conflito as erro:
        return _tela_ajuste(request, d, eco, [str(erro)], 409)
    except AcessoNegado:
        raise HTTPException(403, "O seu perfil não tem permissão para esta ação.") from None
    return f.redirecionar(f"/revisao/{did}", "diagnostico_ajustado")


# ---- geração do plano de ação ----------------------------------------------------------------------------


def _tela_gerar(
    request: Request,
    ctx: ContextoAcesso,
    con: psycopg.Connection,
    did: str,
    *,
    form: dict[str, Any] | None = None,
    erros: list[str] | None = None,
    status: int = 200,
) -> Response:
    d = _detalhe(con, did)
    hoje = tempo.hoje_local(request.app.state.relogio)
    try:
        linhas = geracao.linhas_sugeridas(con, did, hoje)
    except Conflito as erro:
        return tela_detalhe(request, ctx, con, did, erros=[str(erro)], status=409)
    return renderizar(
        request,
        "revisao/gerar_acoes.html",
        {
            "d": d,
            "linhas": linhas,
            "acompanhantes": [{"valor": a, "rotulo": a} for a in sorted(acompanhantes(ctx))],
            "areas": [{"valor": a, "rotulo": consultas.ROTULO_AREA.get(a, a)} for a in AREAS],
            "esforcos": ESFORCOS,
            "erros": erros or [],
            "form": form or {},
        },
        status=status,
    )


@roteador.get("/revisao/{diagnostico_id:uuid}/gerar-acoes", response_class=HTMLResponse, include_in_schema=False)
def ver_gerar(
    request: Request,
    diagnostico_id: UUID,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.GERIR_ACOES))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> Response:
    did = _uuid(diagnostico_id)
    if consultas.tem_acoes(con, did):
        return f.redirecionar("/acoes")
    return _tela_gerar(request, ctx, con, did)


def linhas_do_form(form: FormData) -> list[geracao.LinhaEnviada]:
    bruto = form.get("qtd_linhas")
    qtd = int(bruto) if isinstance(bruto, str) and bruto.isdigit() and int(bruto) <= MAX_LINHAS else 0

    def campo(p: str, nome: str) -> str | None:
        v = form.get(f"{p}-{nome}")
        return v if isinstance(v, str) else None

    linhas = []
    for i in range(qtd):
        p = f"linha-{i}"
        indice = campo(p, "indice")
        linhas.append(
            geracao.LinhaEnviada(
                origem=campo(p, "origem") or "",
                indice=int(indice) if indice and indice.isdigit() and len(indice) <= 4 else None,
                incluir=f.marcado(form, f"{p}-incluir"),
                descricao=campo(p, "descricao"),
                executor_area=campo(p, "executor_area"),
                executor_nome=campo(p, "executor_nome"),
                acompanhante=campo(p, "acompanhante"),
                prazo=campo(p, "prazo"),
                esforco=campo(p, "esforco"),
            )
        )
    return linhas


@roteador.post("/revisao/{diagnostico_id:uuid}/acoes", include_in_schema=False)
def gerar(
    request: Request,
    diagnostico_id: UUID,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.GERIR_ACOES))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
    form: Annotated[FormData, Depends(f.formulario)],
) -> Response:
    did = _uuid(diagnostico_id)
    _detalhe(con, did)
    eco = f.valores_form(form)
    relogio = request.app.state.relogio
    try:
        geracao.criar_acoes(
            con,
            diagnostico_id=did,
            enviadas=linhas_do_form(form),
            justificativa=form.get("justificativa") if isinstance(form.get("justificativa"), str) else "",
            autor=autor_da_sessao(ctx),
            agora=relogio.agora(),
            hoje=tempo.hoje_local(relogio),
            acompanhantes=acompanhantes(ctx),
            administradoras=administradoras_da_sessao(ctx, Permissao.GERIR_ACOES),
        )
    except ErroValidacao as erro:
        return _tela_gerar(request, ctx, con, did, form=eco, erros=erro.mensagens, status=422)
    except Conflito as erro:  # sem aprovação, ou o plano já foi gerado (inclusive em corrida)
        return tela_detalhe(request, ctx, con, did, erros=[str(erro)], status=409)
    except NaoEncontrado:
        raise HTTPException(404, "Pré-diagnóstico não encontrado.") from None
    except AcessoNegado:
        raise HTTPException(403, "O seu perfil não tem permissão para esta ação.") from None
    return f.redirecionar("/acoes", "acoes_criadas")
