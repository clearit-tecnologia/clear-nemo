"""Telas do plano de ação (spec 006 §5.2, §5.4, §5.6): lista na ordem da regra com a Sugestão da IA, detalhe da
ação, andamento (iniciar, concluir, cancelar), evidências e download.

Upload de evidência: a rota não declara `File`; `limite_corpo` roda **antes** do `exige` (que lê o corpo para o
CSRF): sem `Content-Length` → 411, acima de 26 MB → 413. Depois, o serviço confere o tamanho real, a extensão e a
assinatura. O download sai como `attachment` + `nosniff`.
"""

from __future__ import annotations

import logging
from typing import Annotated, Any
from urllib.parse import quote
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from starlette.datastructures import FormData, UploadFile

from painel.acesso.autorizacao import administradoras_da_sessao, exige
from painel.acesso.contexto import ContextoAcesso
from painel.acesso.perfis import Permissao
from painel.nucleo import tempo
from painel.nucleo.arquivos import ArquivoCorrompido
from painel.referencia.acesso import AcessoNegado
from painel.revisao import (
    PRESUMIDO_ANTIVIRUS,
    PRESUMIDO_EVIDENCIA,
    PRESUMIDO_ORDEM,
    Conflito,
    ErroValidacao,
    NaoEncontrado,
    acoes,
    config,
    consultas,
    evidencias,
)
from painel.web import presumidos
from painel.web.banco import conexao
from painel.web.componentes import CampoFiltro
from painel.web.render import renderizar
from painel.web.rotas import _formulario as f
from painel.web.rotas.revisao import autor_da_sessao, numero_base

log = logging.getLogger(__name__)
roteador = APIRouter()

presumidos.registrar(
    PRESUMIDO_ORDEM,
    "Ordem de início: atrasadas, vencendo em até 2 dias, depois faixa de urgência e menor esforço primeiro.",
)
presumidos.registrar(PRESUMIDO_EVIDENCIA, "Tipos e tamanho das evidências (até 25 MB) e guarda de 5 anos.")
presumidos.registrar(PRESUMIDO_ANTIVIRUS, "Sem antivírus na demo; a verificação de arquivos cabe à TI da ClearIT.")

MAX_CORPO_EVIDENCIA = 26 * 1024 * 1024
FILTRO_ESTADOS = (
    ("abertas", "Abertas"),
    ("a_fazer", "A fazer"),
    ("em_andamento", "Em andamento"),
    ("concluida", "Concluídas"),
    ("cancelada", "Canceladas"),
)
ESCOLHAS = frozenset({"regra", "ia", "lista"})


def limite_corpo(request: Request) -> None:
    """Antes de qualquer leitura do corpo (e antes do `exige`)."""
    bruto = request.headers.get("content-length")
    if bruto is None:
        raise HTTPException(411, "Informe o tamanho do envio (Content-Length).")
    if not bruto.isdigit() or int(bruto) > MAX_CORPO_EVIDENCIA:
        raise HTTPException(413, "Arquivo grande demais.")


def _id(valor: UUID) -> str:
    return str(valor)


def _hoje(request: Request):
    return tempo.hoje_local(request.app.state.relogio)


# ---- lista ------------------------------------------------------------------------------------------------


@roteador.get("/acoes", response_class=HTMLResponse, include_in_schema=False)
def lista(
    request: Request,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> Response:
    q = request.query_params
    hoje = _hoje(request)
    estado = q.get("estado") if q.get("estado") in dict(FILTRO_ESTADOS) else None
    em_uso = consultas.acompanhantes_em_uso(con)
    acompanhante = q.get("acompanhante") if q.get("acompanhante") in em_uso else None
    todas = consultas.acoes(con, hoje)
    filtradas = consultas.acoes(con, hoje, estado=estado, acompanhante=acompanhante)
    return renderizar(
        request,
        "acoes/lista.html",
        {
            "acoes": filtradas,
            "sugestao_ia": consultas.sugestao_tela(con, todas),
            "filtros": [
                CampoFiltro("estado", "Status", "selecao", FILTRO_ESTADOS),
                CampoFiltro("acompanhante", "Acompanhante fiscal", "selecao", tuple((a, a) for a in em_uso)),
            ],
            "valores": {"estado": estado, "acompanhante": acompanhante},
            "hoje": hoje,
            "pode_gerir": ctx.pode(Permissao.GERIR_ACOES),
        },
    )


# ---- detalhe ----------------------------------------------------------------------------------------------


def tela_acao(
    request: Request,
    ctx: ContextoAcesso,
    con: psycopg.Connection,
    acao_id: str,
    *,
    erros: list[str] | None = None,
    form: dict[str, Any] | None = None,
    status: int = 200,
) -> Response:
    a = consultas.acao(con, acao_id, _hoje(request))
    if a is None:
        raise HTTPException(404, "Ação não encontrada.")
    cfg = config().evidencia
    return renderizar(
        request,
        "acoes/detalhe.html",
        {
            "acao": a,
            "versoes": consultas.versoes_acao(con, acao_id),
            "evidencias": consultas.evidencias(con, acao_id),
            "transicoes": acoes.transicoes(a["status"]),
            "limites": {"aceita": [e for e in cfg.extensoes if e != "jpeg"], "max_mb": cfg.max_mb},
            "pode_gerir": ctx.pode(Permissao.GERIR_ACOES),
            "erros": erros or [],
            "form": form or {},
        },
        status=status,
    )


@roteador.get("/acoes/{acao_id:uuid}", response_class=HTMLResponse, include_in_schema=False)
def detalhe(
    request: Request,
    acao_id: UUID,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> Response:
    return tela_acao(request, ctx, con, _id(acao_id))


# ---- andamento --------------------------------------------------------------------------------------------


def _mudar(
    request: Request,
    ctx: ContextoAcesso,
    con: psycopg.Connection,
    acao_id: str,
    form: FormData,
    status: str,
    transicao: str,
    msg: str,
) -> Response:
    if consultas.acao(con, acao_id, _hoje(request)) is None:
        raise HTTPException(404, "Ação não encontrada.")
    eco = {"transicao": transicao, **f.valores_form(form)}
    escolha = form.get("escolha") if form.get("escolha") in ESCOLHAS else None
    justificativa = form.get("justificativa")
    try:
        acoes.mudar_status(
            con,
            acao_id=acao_id,
            status=status,
            justificativa=justificativa if isinstance(justificativa, str) else None,
            autor=autor_da_sessao(ctx),
            agora=request.app.state.relogio.agora(),
            administradoras=administradoras_da_sessao(ctx, Permissao.GERIR_ACOES),
            numero_base=numero_base(form),
            escolha=escolha,
        )
    except ErroValidacao as erro:
        return tela_acao(request, ctx, con, acao_id, erros=erro.mensagens, form=eco, status=422)
    except Conflito as erro:
        return tela_acao(request, ctx, con, acao_id, erros=[str(erro)], form=eco, status=409)
    except AcessoNegado:
        raise HTTPException(403, "O seu perfil não tem permissão para esta ação.") from None
    return f.redirecionar(f"/acoes/{acao_id}", msg)


@roteador.post("/acoes/{acao_id:uuid}/status", include_in_schema=False)
def status(
    request: Request,
    acao_id: UUID,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.GERIR_ACOES))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
    form: Annotated[FormData, Depends(f.formulario)],
) -> Response:
    """Só `em_andamento` (Iniciar ou "Começar por esta"); concluir e cancelar têm rotas próprias."""
    if form.get("status") != "em_andamento":
        return tela_acao(request, ctx, con, _id(acao_id), erros=["Use os botões Concluir ou Cancelar."], status=422)
    return _mudar(request, ctx, con, _id(acao_id), form, "em_andamento", "iniciar", "acao_iniciada")


@roteador.post("/acoes/{acao_id:uuid}/concluir", include_in_schema=False)
def concluir(
    request: Request,
    acao_id: UUID,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.GERIR_ACOES))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
    form: Annotated[FormData, Depends(f.formulario)],
) -> Response:
    return _mudar(request, ctx, con, _id(acao_id), form, "concluida", "concluir", "acao_concluida")


@roteador.post("/acoes/{acao_id:uuid}/cancelar", include_in_schema=False)
def cancelar(
    request: Request,
    acao_id: UUID,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.GERIR_ACOES))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
    form: Annotated[FormData, Depends(f.formulario)],
) -> Response:
    return _mudar(request, ctx, con, _id(acao_id), form, "cancelada", "cancelar", "acao_cancelada")


# ---- evidências -------------------------------------------------------------------------------------------


@roteador.post(
    "/acoes/{acao_id:uuid}/evidencias",
    include_in_schema=False,
    dependencies=[Depends(limite_corpo)],  # resolvida antes dos parâmetros: o `exige` ainda não leu o corpo
)
def anexar(
    request: Request,
    acao_id: UUID,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.GERIR_ACOES))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
    form: Annotated[FormData, Depends(f.formulario)],
) -> Response:
    aid = _id(acao_id)
    if consultas.acao(con, aid, _hoje(request)) is None:
        raise HTTPException(404, "Ação não encontrada.")
    eco = f.valores_form(form)
    tipo = form.get("tipo") if form.get("tipo") in ("arquivo", "link") else ""
    cfg = config().evidencia
    recebido = None
    if tipo == "arquivo":
        arquivo = form.get("arquivo")
        if not isinstance(arquivo, UploadFile) or not arquivo.filename:
            return tela_acao(request, ctx, con, aid, erros=["Escolha o arquivo da evidência."], form=eco, status=422)
        conteudo = arquivo.file.read(cfg.max_bytes + 1)
        if len(conteudo) > cfg.max_bytes:
            raise HTTPException(413, "Arquivo grande demais.")
        recebido = evidencias.ArquivoRecebido(arquivo.filename, conteudo)
    arm = request.app.state.armazenamento
    if tipo == "arquivo" and arm is None:
        raise HTTPException(503, "Armazenamento de arquivos não configurado (PAINEL_ARQUIVOS_DIR).")
    url = form.get("url")
    descricao = form.get("descricao")
    try:
        evidencias.anexar(
            con,
            acao_id=aid,
            tipo=tipo,
            descricao=descricao if isinstance(descricao, str) else None,
            autor=autor_da_sessao(ctx),
            agora=request.app.state.relogio.agora(),
            administradoras=administradoras_da_sessao(ctx, Permissao.GERIR_ACOES),
            armazenamento=arm,
            arquivo=recebido,
            url=url if isinstance(url, str) else None,
        )
    except ErroValidacao as erro:
        return tela_acao(request, ctx, con, aid, erros=erro.mensagens, form=eco, status=422)
    except Conflito as erro:
        return tela_acao(request, ctx, con, aid, erros=[str(erro)], form=eco, status=409)
    except AcessoNegado:
        raise HTTPException(403, "O seu perfil não tem permissão para esta ação.") from None
    return f.redirecionar(f"/acoes/{aid}", "evidencia_anexada")


@roteador.get("/acoes/{acao_id:uuid}/evidencias/{evidencia_id:uuid}", include_in_schema=False)
def baixar(
    request: Request,
    acao_id: UUID,
    evidencia_id: UUID,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> Response:
    try:
        ev = evidencias.ler(con, _id(acao_id), _id(evidencia_id))
    except NaoEncontrado:
        raise HTTPException(404, "Evidência não encontrada.") from None
    if ev["tipo"] == "link":
        return RedirectResponse(ev["url"], status_code=303)
    arm = request.app.state.armazenamento
    if arm is None:
        raise HTTPException(503, "Armazenamento de arquivos não configurado (PAINEL_ARQUIVOS_DIR).")
    try:
        conteudo = arm.abrir(ev["arquivo_sha256"])
    except (FileNotFoundError, ArquivoCorrompido):
        log.error("evidência ausente ou corrompida no armazenamento", extra={"evidencia_id": str(ev["id"])})
        raise HTTPException(404, "O arquivo da evidência não está disponível; avise a equipe ClearAI.") from None
    nome = ev["nome_original"] or "evidencia"
    ascii_ = "".join(c if c.isascii() and (c.isalnum() or c in "._-") else "_" for c in nome)
    return Response(
        conteudo,
        media_type=ev["tipo_mime"] or "application/octet-stream",
        headers={
            "Content-Disposition": f"attachment; filename=\"{ascii_}\"; filename*=UTF-8''{quote(nome)}",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )
