"""Plano de ação (006) na API: lista na ordem da regra com a Sugestão da IA, detalhe, andamento e evidências.

As telas Jinja2 saíram em 20/12/2026 (ADR-100); os presumidos da 006 sobre o plano, o filtro de estados e o
`limite_corpo` ficam aqui. Ler exige `VER` (a leitura acompanha o plano); mudar, `GERIR_ACOES` com CSRF no
cabeçalho. O download da evidência continua no servidor (`/acoes/{id}/evidencias/{ev}`): a API devolve o `href`.

Upload (`multipart/form-data`): a rota não declara `File`/`Form` (o FastAPI leria o corpo antes do `exige`);
`limite_corpo` roda antes de tudo (sem `Content-Length` → 411, acima de 26 MB → 413), depois o `exige` (que na API
não lê o corpo) e só então o formulário. O serviço confere tamanho real, extensão e assinatura.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any, Literal

import psycopg
from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request
from starlette.datastructures import FormData, UploadFile

from painel.acesso.autorizacao import MENSAGEM_PERFIL, administradoras_da_sessao, exige
from painel.acesso.contexto import ContextoAcesso
from painel.acesso.perfis import Permissao
from painel.nucleo import tempo
from painel.referencia.acesso import AcessoNegado
from painel.revisao import (
    PRESUMIDO_ANTIVIRUS,
    PRESUMIDO_EVIDENCIA,
    PRESUMIDO_ORDEM,
    Conflito,
    ErroValidacao,
    acoes,
    config,
    consultas,
    evidencias,
)
from painel.web import presumidos
from painel.web.api import apoio as f
from painel.web.api import esquemas
from painel.web.api.apoio import autor_da_sessao
from painel.web.api.erros import ErroValidacao as ErroValidacaoApi
from painel.web.api.mensagens import MENSAGENS
from painel.web.api.revisao import campos_do_servico, href_revisao, id_ou_404
from painel.web.banco import conexao

roteador = APIRouter(tags=["plano de ação"])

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

MSG_NAO_ENCONTRADA = "Ação não encontrada."
MSG_ARMAZENAMENTO = "Armazenamento de arquivos não configurado (PAINEL_ARQUIVOS_DIR)."
_RESPOSTAS_MUDANCA = {
    404: {"model": esquemas.Erro, "description": "Ação inexistente"},
    409: {"model": esquemas.Erro, "description": "A ação mudou desde que foi aberta, ou já está encerrada"},
}
_CORPO_EVIDENCIA = {
    "requestBody": {
        "required": True,
        "content": {"multipart/form-data": {"schema": esquemas.CorpoEvidencia.model_json_schema()}},
    }
}


def _hoje(request: Request) -> date:
    return tempo.hoje_local(request.app.state.relogio)


def _com_href(x: dict[str, Any]) -> dict[str, Any]:
    return {
        **x,
        "href": f"/acoes/{x['id']}",
        "item_href": f"/itens/{x['item_id']}",
        "diagnostico_href": href_revisao(x["diagnostico_id"]),
    }


def _presumidos() -> list[esquemas.Presumido]:
    return [
        esquemas.Presumido.model_validate(presumidos.PRESUMIDOS[p])
        for p in (PRESUMIDO_ORDEM, PRESUMIDO_EVIDENCIA, PRESUMIDO_ANTIVIRUS)
    ]


def montar_detalhe(request: Request, ctx: ContextoAcesso, con: psycopg.Connection, aid: str) -> esquemas.DetalheAcao:
    """O contexto de `rotas.acoes.tela_acao`, em JSON (com o `href` de download de cada evidência)."""
    a = consultas.acao(con, aid, _hoje(request))
    if a is None:
        raise HTTPException(404, MSG_NAO_ENCONTRADA)
    cfg = config().evidencia
    return esquemas.DetalheAcao(
        acao=esquemas.LinhaAcao.model_validate(_com_href(a)),
        versoes=[esquemas.VersaoHistorico.model_validate(v) for v in consultas.versoes_acao(con, aid)],
        evidencias=[
            esquemas.Evidencia.model_validate({**e, "href": f"/acoes/{aid}/evidencias/{e['id']}"})
            for e in consultas.evidencias(con, aid)
        ],
        transicoes=acoes.transicoes(a["status"]),
        limites=esquemas.LimitesEvidencia(aceita=[e for e in cfg.extensoes if e != "jpeg"], max_mb=cfg.max_mb),
        pode_gerir=ctx.pode(Permissao.GERIR_ACOES),
    )


def _resultado(request: Request, ctx: ContextoAcesso, con: psycopg.Connection, aid: str, msg: str):
    return esquemas.ResultadoAcao(mensagem=MENSAGENS[msg], acao=montar_detalhe(request, ctx, con, aid))


def _existe(request: Request, con: psycopg.Connection, acao_id: str) -> str:
    aid = id_ou_404(acao_id, MSG_NAO_ENCONTRADA)
    if consultas.acao(con, aid, _hoje(request)) is None:
        raise HTTPException(404, MSG_NAO_ENCONTRADA)
    return aid


def limite_corpo(request: Request) -> None:
    """Antes de qualquer leitura do corpo (e antes do `exige`)."""
    bruto = request.headers.get("content-length")
    if bruto is None:
        raise HTTPException(411, "Informe o tamanho do envio (Content-Length).")
    if not bruto.isdigit() or int(bruto) > MAX_CORPO_EVIDENCIA:
        raise HTTPException(413, "Arquivo grande demais.")


# ---- leitura -----------------------------------------------------------------------------------------


@roteador.get("/acoes", response_model=esquemas.ListaAcoes)
def lista(
    request: Request,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
    estado: Annotated[Literal["abertas", "a_fazer", "em_andamento", "concluida", "cancelada"] | None, Query()] = None,
    acompanhante: Annotated[str | None, Query(max_length=200)] = None,
) -> esquemas.ListaAcoes:
    hoje = _hoje(request)
    em_uso = consultas.acompanhantes_em_uso(con)
    acompanhante = acompanhante or None
    if acompanhante is not None and acompanhante not in em_uso:
        raise ErroValidacaoApi({"acompanhante": "Nenhuma ação tem este acompanhante fiscal."})
    todas = [_com_href(x) for x in consultas.acoes(con, hoje)]
    filtradas = [_com_href(x) for x in consultas.acoes(con, hoje, estado=estado, acompanhante=acompanhante)]
    sugestao = consultas.sugestao_tela(con, todas)
    return esquemas.ListaAcoes(
        acoes=[esquemas.LinhaAcao.model_validate(x) for x in filtradas],
        sugestao_ia=esquemas.SugestaoOrdem.model_validate(sugestao) if sugestao else None,
        acompanhantes=em_uso,
        estados=[esquemas.Opcao(valor=v, rotulo=r) for v, r in FILTRO_ESTADOS],
        pode_gerir=ctx.pode(Permissao.GERIR_ACOES),
        hoje=hoje,
        presumidos=_presumidos(),
    )


@roteador.get("/acoes/{acao_id}", response_model=esquemas.DetalheAcao, responses={404: {"model": esquemas.Erro}})
def detalhe(
    request: Request,
    acao_id: str,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> esquemas.DetalheAcao:
    return montar_detalhe(request, ctx, con, id_ou_404(acao_id, MSG_NAO_ENCONTRADA))


# ---- andamento ---------------------------------------------------------------------------------------


def _mudar(
    request: Request,
    ctx: ContextoAcesso,
    con: psycopg.Connection,
    acao_id: str,
    status: str,
    justificativa: str | None,
    numero_base: int,
    escolha: str | None,
    msg: str,
) -> esquemas.ResultadoAcao:
    aid = _existe(request, con, acao_id)
    try:
        acoes.mudar_status(
            con,
            acao_id=aid,
            status=status,
            justificativa=justificativa,
            autor=autor_da_sessao(ctx),
            agora=request.app.state.relogio.agora(),
            administradoras=administradoras_da_sessao(ctx, Permissao.GERIR_ACOES),
            numero_base=numero_base,
            escolha=escolha,
        )
    except ErroValidacao as erro:
        raise ErroValidacaoApi(campos_do_servico(erro)) from None
    except Conflito as erro:
        raise HTTPException(409, str(erro)) from None
    except AcessoNegado:
        raise HTTPException(403, MENSAGEM_PERFIL) from None
    return _resultado(request, ctx, con, aid, msg)


@roteador.post("/acoes/{acao_id}/status", response_model=esquemas.ResultadoAcao, responses=_RESPOSTAS_MUDANCA)
def status(
    request: Request,
    acao_id: str,
    corpo: Annotated[esquemas.MudarStatus, Body()],
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.GERIR_ACOES))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> esquemas.ResultadoAcao:
    """Só `em_andamento` (Iniciar ou "Começar por esta"); concluir e cancelar têm rotas próprias."""
    return _mudar(request, ctx, con, acao_id, corpo.status, corpo.justificativa, corpo.numero_base, corpo.escolha,
                  "acao_iniciada")  # fmt: skip


@roteador.post("/acoes/{acao_id}/concluir", response_model=esquemas.ResultadoAcao, responses=_RESPOSTAS_MUDANCA)
def concluir(
    request: Request,
    acao_id: str,
    corpo: Annotated[esquemas.EncerrarAcao, Body()],
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.GERIR_ACOES))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> esquemas.ResultadoAcao:
    return _mudar(request, ctx, con, acao_id, "concluida", corpo.justificativa, corpo.numero_base, None,
                  "acao_concluida")  # fmt: skip


@roteador.post("/acoes/{acao_id}/cancelar", response_model=esquemas.ResultadoAcao, responses=_RESPOSTAS_MUDANCA)
def cancelar(
    request: Request,
    acao_id: str,
    corpo: Annotated[esquemas.EncerrarAcao, Body()],
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.GERIR_ACOES))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> esquemas.ResultadoAcao:
    return _mudar(request, ctx, con, acao_id, "cancelada", corpo.justificativa, corpo.numero_base, None,
                  "acao_cancelada")  # fmt: skip


# ---- evidências --------------------------------------------------------------------------------------


def _texto(form: FormData, nome: str) -> str | None:
    valor = form.get(nome)
    return valor if isinstance(valor, str) else None


@roteador.post(
    "/acoes/{acao_id}/evidencias",
    response_model=esquemas.ResultadoAcao,
    responses={
        **_RESPOSTAS_MUDANCA,
        411: {"model": esquemas.Erro, "description": "Sem Content-Length"},
        413: {"model": esquemas.Erro, "description": "Acima do limite (26 MB no corpo; 25 MB no arquivo)"},
        503: {"model": esquemas.Erro, "description": "Armazenamento de arquivos não configurado"},
    },
    openapi_extra=_CORPO_EVIDENCIA,
    dependencies=[Depends(limite_corpo)],  # resolvida antes dos parâmetros e do `exige`
)
def anexar(
    request: Request,
    acao_id: str,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.GERIR_ACOES))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
    form: Annotated[FormData, Depends(f.formulario)],
) -> esquemas.ResultadoAcao:
    aid = _existe(request, con, acao_id)
    tipo = form.get("tipo") if form.get("tipo") in ("arquivo", "link") else ""
    cfg = config().evidencia
    recebido = None
    if tipo == "arquivo":
        arquivo = form.get("arquivo")
        if not isinstance(arquivo, UploadFile) or not arquivo.filename:
            raise ErroValidacaoApi({"arquivo": "Escolha o arquivo da evidência."})
        conteudo = arquivo.file.read(cfg.max_bytes + 1)
        if len(conteudo) > cfg.max_bytes:
            raise HTTPException(413, "Arquivo grande demais.")
        recebido = evidencias.ArquivoRecebido(arquivo.filename, conteudo)
    arm = request.app.state.armazenamento
    if tipo == "arquivo" and arm is None:
        raise HTTPException(503, MSG_ARMAZENAMENTO)
    try:
        evidencias.anexar(
            con,
            acao_id=aid,
            tipo=tipo,
            descricao=_texto(form, "descricao"),
            autor=autor_da_sessao(ctx),
            agora=request.app.state.relogio.agora(),
            administradoras=administradoras_da_sessao(ctx, Permissao.GERIR_ACOES),
            armazenamento=arm,
            arquivo=recebido,
            url=_texto(form, "url"),
        )
    except ErroValidacao as erro:
        raise ErroValidacaoApi(campos_do_servico(erro)) from None
    except Conflito as erro:
        raise HTTPException(409, str(erro)) from None
    except AcessoNegado:
        raise HTTPException(403, MENSAGEM_PERFIL) from None
    return _resultado(request, ctx, con, aid, "evidencia_anexada")
