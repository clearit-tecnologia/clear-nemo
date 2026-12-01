"""Telas do Mapa de Benefícios (spec 003 §5.2; 003-T12): Mapa vigente, detalhe do benefício, mudança de status
e decisão das sugestões da IA. As regras (evidência oficial, trecho literal, substituto, ciclo) ficam no
serviço da 003 (`referencia.mapa`); a rota só lê o formulário e leva os erros ao campo.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Annotated, Any
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, Response
from starlette.datastructures import FormData

from painel.acesso.autorizacao import administradoras_da_sessao, exige
from painel.acesso.contexto import ContextoAcesso
from painel.acesso.perfis import Permissao
from painel.referencia import consultas_web, mapa
from painel.referencia.acesso import AcessoNegado, TextoLivreRecusado
from painel.web import presumidos
from painel.web.banco import conexao
from painel.web.render import renderizar
from painel.web.rotas import _formulario as f

roteador = APIRouter()

ROTULOS_STATUS = {
    "mantido": "Mantido",
    "alterado": "Alterado",
    "extinto": "Extinto",
    "substituido": "Substituído",
    "em_duvida": "Em dúvida",
}
STATUS_OPCOES = tuple((s, ROTULOS_STATUS.get(s, s)) for s in mapa.STATUS)
LIMITE_TRECHO = 2_000
LIMITE_BASE_LEGAL = 500

# PRESUMIDO(003-d006-beneficios), PRESUMIDO(003-d011-trecho)
presumidos.registrar(
    "003-d006-beneficios",
    "Benefícios da Zona Franca derivados do Perfil Fiscal; nascem 'em dúvida' até a validação do fiscal.",
)
presumidos.registrar(
    "003-d011-trecho",
    "Trecho da evidência conferido no texto extraído do item; item sem extração é aceito com a marca 'sem extração'.",
)


def _mapa(con: psycopg.Connection) -> dict[str, Any]:
    """Mapa vigente para a tela: os campos do `MapaVigente` e, por benefício, a marca `sem_extracao`."""
    vigente = mapa.mapa_vigente(con)
    return {
        "revisao": vigente.revisao,
        "sha256": vigente.sha256,
        "beneficios": [
            asdict(b) | {"sem_extracao": b.evidencia_verificada == "sem_extracao"} for b in vigente.beneficios
        ],
    }


def _armazenamento(request: Request):
    arm = request.app.state.armazenamento
    if arm is None:
        raise HTTPException(503, "Armazenamento de arquivos não configurado (PAINEL_ARQUIVOS_DIR).")
    return arm


def _uuid(valor: str | None) -> UUID | None:
    try:
        return UUID(valor) if valor else None
    except ValueError:
        return None


@roteador.get("/mapa", response_class=HTMLResponse, include_in_schema=False)
def ver(
    request: Request,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> Response:
    return _tela_mapa(request, con, ctx)


def _tela_mapa(
    request: Request,
    con: psycopg.Connection,
    ctx: ContextoAcesso,
    *,
    erros: dict[str, str] | None = None,
    valores: dict[str, Any] | None = None,
    sugestao_id: str | None = None,
    status: int = 200,
) -> Response:
    return renderizar(
        request,
        "mapa/index.html",
        {
            "mapa": _mapa(con),
            "sugestoes": consultas_web.sugestoes_pendentes(con),
            "pode_alterar": ctx.pode(Permissao.ALTERAR_MAPA),
            "erros": erros or {},
            "valores_form": valores or {},
            "erros_sugestao_id": sugestao_id,
        },
        status=status,
    )


def _tela_beneficio(
    request: Request,
    con: psycopg.Connection,
    ctx: ContextoAcesso,
    codigo: str,
    *,
    erros: dict[str, str] | None = None,
    valores: dict[str, Any] | None = None,
    status: int = 200,
) -> Response:
    atual = _mapa(con)
    beneficio = next((b for b in atual["beneficios"] if b["codigo"] == codigo), None)
    if beneficio is None:
        raise HTTPException(404, "Benefício inexistente no Mapa.")
    return renderizar(
        request,
        "mapa/beneficio.html",
        {
            "beneficio": beneficio,
            "historico": consultas_web.historico_beneficio(con, codigo),
            "itens_oficiais": consultas_web.itens_oficiais_recentes(con),
            "codigos": [(b["codigo"], b["nome"]) for b in atual["beneficios"] if b["codigo"] != codigo],
            "status_opcoes": STATUS_OPCOES,
            "erros": erros or {},
            "valores_form": valores or {},
            "pode_alterar": ctx.pode(Permissao.ALTERAR_MAPA),
        },
        status=status,
    )


@roteador.get("/mapa/beneficios/{codigo}", response_class=HTMLResponse, include_in_schema=False)
def beneficio(
    request: Request,
    codigo: str,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> Response:
    return _tela_beneficio(request, con, ctx, codigo)


def _erros_mapa(erro: mapa.MapaInvalido) -> dict[str, str]:
    """Leva a mensagem do serviço ao campo mais provável (sem campo → `geral`)."""
    mensagem = str(erro)
    if isinstance(erro, mapa.EvidenciaInvalida):
        chave = "evidencia_item_id" if "item" in mensagem and "trecho" not in mensagem else "evidencia_trecho"
    elif "substitu" in mensagem.casefold():
        chave = "substituido_por"
    elif "justificativa" in mensagem.casefold():
        chave = "justificativa"
    else:
        chave = "geral"
    return {chave: mensagem}


def _evidencia(form: FormData, erros: dict[str, str]) -> tuple[UUID | None, str | None]:
    bruto = f.texto(form, "evidencia_item_id", erros, maximo=64)
    item_id = _uuid(bruto)
    if bruto and item_id is None:
        erros["evidencia_item_id"] = "Item da evidência inválido; escolha um item oficial da lista."
    return item_id, f.texto(form, "evidencia_trecho", erros, maximo=LIMITE_TRECHO)


def _substituto(form: FormData, erros: dict[str, str], codigos: set[str]) -> str | None:
    valor = f.texto(form, "substituido_por", erros, maximo=100)
    if valor is not None and valor not in codigos:
        erros["substituido_por"] = "Benefício substituto inexistente no Mapa."
    return valor


@roteador.post("/mapa/beneficios/{codigo}/status", response_class=HTMLResponse, include_in_schema=False)
def mudar_status(
    request: Request,
    codigo: str,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.ALTERAR_MAPA))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
    form: Annotated[FormData, Depends(f.formulario)],
) -> Response:
    codigos = {b.codigo for b in mapa.mapa_vigente(con).beneficios}
    if codigo not in codigos:
        raise HTTPException(404, "Benefício inexistente no Mapa.")
    erros: dict[str, str] = {}
    valores = f.valores_form(form)
    status = f.texto(form, "status", erros, maximo=30)
    if status not in mapa.STATUS:
        erros["status"] = "Escolha um status da lista."
    item_id, trecho = _evidencia(form, erros)
    base_legal = f.texto(form, "base_legal", erros, maximo=LIMITE_BASE_LEGAL)
    substituido_por = _substituto(form, erros, codigos)
    justificativa = f.justificativa(form, erros)

    def falha(erros_: dict[str, str], http: int) -> Response:
        return _tela_beneficio(request, con, ctx, codigo, erros=erros_, valores=valores, status=http)

    if erros:
        return falha(erros, 422)
    # Fora de `con.transaction()`: o serviço confere o acesso com a conexão parada e abre a própria transação.
    try:
        mapa.mudar_status(
            con,
            _armazenamento(request),
            codigo=codigo,
            status=status,  # type: ignore[arg-type]
            ator=ctx.ator,
            justificativa=justificativa,
            evidencia_item_id=item_id,
            evidencia_trecho=trecho,
            substituido_por=substituido_por,
            base_legal=base_legal,
            administradoras=administradoras_da_sessao(ctx, Permissao.ALTERAR_MAPA),
            origem="web",
        )
    except TextoLivreRecusado as erro:
        return falha({"justificativa": str(erro)}, 422)
    except mapa.MapaInvalido as erro:
        return falha(_erros_mapa(erro), 422)
    except mapa.BeneficioInexistente as erro:
        raise HTTPException(404, str(erro)) from None
    except AcessoNegado:
        raise HTTPException(403, "O seu perfil não tem permissão para esta ação.") from None
    return f.redirecionar(f"/mapa/beneficios/{codigo}", "status_alterado")


@roteador.post("/mapa/sugestoes/{sugestao_id}/decisao", response_class=HTMLResponse, include_in_schema=False)
def decidir_sugestao(
    request: Request,
    sugestao_id: str,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.ALTERAR_MAPA))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
    form: Annotated[FormData, Depends(f.formulario)],
) -> Response:
    sid = _uuid(sugestao_id)
    if sid is None:
        raise HTTPException(404, "Sugestão inexistente.")
    codigos = {b.codigo for b in mapa.mapa_vigente(con).beneficios}
    erros: dict[str, str] = {}
    valores = f.valores_form(form)
    decisao = f.texto(form, "decisao", erros, maximo=20)
    if decisao not in ("aceitar", "recusar"):
        erros["geral"] = "Escolha aceitar ou recusar a sugestão."
    item_id, trecho = _evidencia(form, erros)
    substituido_por = _substituto(form, erros, codigos)
    justificativa = f.justificativa(form, erros)

    def falha(erros_: dict[str, str], http: int) -> Response:
        return _tela_mapa(request, con, ctx, erros=erros_, valores=valores, sugestao_id=str(sid), status=http)

    if erros:
        return falha(erros, 422)
    try:
        mapa.decidir_sugestao(
            con,
            _armazenamento(request),
            sugestao_id=sid,
            decisao=decisao,  # type: ignore[arg-type]
            ator=ctx.ator,
            justificativa=justificativa,
            evidencia_item_id=item_id,
            evidencia_trecho=trecho,
            substituido_por=substituido_por,
            administradoras=administradoras_da_sessao(ctx, Permissao.ALTERAR_MAPA),
            origem="web",
        )
    except TextoLivreRecusado as erro:
        return falha({"justificativa": str(erro)}, 422)
    except mapa.SugestaoJaDecidida as erro:
        return falha({"geral": str(erro)}, 409)
    except mapa.MapaInvalido as erro:
        return falha(_erros_mapa(erro), 422)
    except (mapa.SugestaoInexistente, mapa.BeneficioInexistente) as erro:
        raise HTTPException(404, str(erro)) from None
    except AcessoNegado:
        raise HTTPException(403, "O seu perfil não tem permissão para esta ação.") from None
    return f.redirecionar("/mapa", "sugestao_aceita" if decisao == "aceitar" else "sugestao_recusada")
