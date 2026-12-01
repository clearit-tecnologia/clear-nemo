"""Telas das tabelas de referência (spec 003 §5.3 e §5.4; 003-T13): situação, resumo agregado, cargas
(upload como proposta, comparação e decisão), pendências e registros vigentes.

Privacidade (Princípio 4; D003-14): `leitura` vê só agregados (resumo com supressão, contagens e o histórico
de cargas sem linhas). CNPJ e razão social (registros vigentes) e os erros por linha ficam só com
`VER_REFERENCIA_INDIVIDUAL`.
"""

from __future__ import annotations

import logging
import re
from typing import Annotated, Any

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, Response
from starlette.datastructures import FormData, UploadFile

from painel.acesso.autorizacao import administradoras_da_sessao, exige
from painel.acesso.contexto import ContextoAcesso
from painel.acesso.perfis import Permissao
from painel.referencia import cargas, consultas_web, csv_contrato, resumo
from painel.referencia.acesso import AcessoNegado, TextoLivreRecusado
from painel.referencia.fontes import FonteIndisponivel
from painel.web import presumidos
from painel.web.banco import conexao
from painel.web.render import renderizar
from painel.web.rotas import _formulario as f

log = logging.getLogger(__name__)
roteador = APIRouter()

MAX_ARQUIVO = csv_contrato.MAX_BYTES_PADRAO
# Corpo multipart = arquivo + campos + delimitadores: folga de 0,5 MiB sobre o limite do arquivo.
MAX_CORPO_UPLOAD = MAX_ARQUIVO + 512 * 1024
_NOME_ARQUIVO_PROIBIDO = re.compile(r"[\x00-\x1f\x7f/\\]")

# PRESUMIDO(003-d009-ufs): k mínimo e recortes por UF/esfera do resumo para a IA aguardam o fiscal (D003-09)
presumidos.registrar(
    "003-d009-ufs",
    "Resumo para a IA por esfera, UF e regime, com contagens menores que 3 suprimidas; aguarda validação fiscal.",
)


def limite_upload(request: Request) -> None:
    """Antes de qualquer leitura do corpo (e antes do `exige`): sem `Content-Length` ou acima do limite → 413."""
    bruto = request.headers.get("content-length")
    if bruto is None or not bruto.isdigit() or int(bruto) > MAX_CORPO_UPLOAD:
        raise HTTPException(413, "Arquivo grande demais ou tamanho não informado.")


def _fonte(request: Request):
    return request.app.state.fonte


def _id(valor: str) -> int:
    if not valor.isdigit() or len(valor) > 18:
        raise HTTPException(404, "Carga inexistente.")
    return int(valor)


@roteador.get("/referencias", response_class=HTMLResponse, include_in_schema=False)
def ver(
    request: Request,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> Response:
    agregado = None
    try:
        agregado = resumo.resumo_agregado(con, _fonte(request), k_minimo=resumo.k_minimo_configurado())
    except FonteIndisponivel:
        log.warning("fonte de referência indisponível na tela de referências", extra={"rota": "/referencias"})
    return renderizar(
        request,
        "referencias/index.html",
        {
            "situacao": consultas_web.situacao_tabelas(con),
            "cargas": cargas.listar(con, limite=50),
            "resumo": agregado,
            "resumo_texto": agregado.como_texto() if agregado is not None else None,
            "pode_upload": ctx.pode(Permissao.UPLOAD_REFERENCIA),
            "pode_individual": ctx.pode(Permissao.VER_REFERENCIA_INDIVIDUAL),
        },
    )


def _tela_upload(request: Request, *, erros=None, valores=None, status: int = 200) -> Response:
    return renderizar(
        request, "referencias/upload.html", {"erros": erros or {}, "valores_form": valores or {}}, status=status
    )


@roteador.get("/referencias/cargas", response_class=HTMLResponse, include_in_schema=False)
def upload_formulario(
    request: Request, ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.UPLOAD_REFERENCIA))]
) -> Response:
    return _tela_upload(request)


def _nome_arquivo(arquivo: UploadFile) -> str:
    nome = (arquivo.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    nome = _NOME_ARQUIVO_PROIBIDO.sub("", nome).strip()[:200]
    return nome or "carga.csv"


@roteador.post(
    "/referencias/cargas",
    response_class=HTMLResponse,
    include_in_schema=False,
    dependencies=[Depends(limite_upload)],  # resolvida antes dos parâmetros: o `exige` ainda não leu o corpo
)
def upload(
    request: Request,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.UPLOAD_REFERENCIA))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
    form: Annotated[FormData, Depends(f.formulario)],
) -> Response:
    erros: dict[str, str] = {}
    valores = f.valores_form(form)
    tabela = f.texto(form, "tabela", erros, maximo=40)
    if tabela not in csv_contrato.TABELAS:
        erros["tabela"] = "Escolha a tabela da carga."
    # Observação opcional: validada (limite), mas o serviço de carga audita uma justificativa fixa.
    f.justificativa(form, erros, obrigatoria=False)
    arquivo = form.get("arquivo")
    conteudo = b""
    if not isinstance(arquivo, UploadFile) or not arquivo.filename:
        erros["arquivo"] = "Escolha o arquivo CSV."
    else:
        conteudo = arquivo.file.read(MAX_ARQUIVO + 1)
        if len(conteudo) > MAX_ARQUIVO:
            raise HTTPException(413, "Arquivo grande demais.")
        if not conteudo:
            erros["arquivo"] = "O arquivo está vazio."
    if erros:
        return _tela_upload(request, erros=erros, valores=valores, status=422)
    arm = request.app.state.armazenamento
    if arm is None:
        raise HTTPException(503, "Armazenamento de arquivos não configurado (PAINEL_ARQUIVOS_DIR).")
    # Fora de `con.transaction()`: o serviço confere o acesso com a conexão parada e abre a própria transação.
    try:
        carga_id = cargas.carregar(
            con,
            arm,
            tabela=tabela,  # type: ignore[arg-type]
            conteudo=conteudo,
            nome_arquivo=_nome_arquivo(arquivo),  # type: ignore[arg-type]
            ator=ctx.ator,
            agora=request.app.state.relogio.agora(),
            administradoras=administradoras_da_sessao(ctx, Permissao.UPLOAD_REFERENCIA),
            origem="web",
        )
    except (cargas.CargaInvalida, TextoLivreRecusado) as erro:
        return _tela_upload(request, erros={"geral": str(erro)}, valores=valores, status=422)
    except AcessoNegado:
        raise HTTPException(403, "O seu perfil não tem permissão para esta ação.") from None
    registro = consultas_web.carga(con, carga_id)
    rejeitada = registro is not None and registro["resultado"] == "rejeitada"
    return f.redirecionar(f"/referencias/cargas/{carga_id}", "carga_rejeitada" if rejeitada else "carga_recebida")


def _tela_carga(
    request: Request,
    con: psycopg.Connection,
    ctx: ContextoAcesso,
    carga_id: int,
    *,
    erros: dict[str, str] | None = None,
    valores: dict[str, Any] | None = None,
    erro_queda: bool | str = False,
    status: int = 200,
) -> Response:
    registro = consultas_web.carga(con, carga_id)
    if registro is None:
        raise HTTPException(404, "Carga inexistente.")
    individual = ctx.pode(Permissao.VER_REFERENCIA_INDIVIDUAL)
    return renderizar(
        request,
        "referencias/carga.html",
        {
            "carga": registro,
            "comparacao": registro["comparacao"] or None,
            "erros_linha": cargas.erros(con, carga_id) if individual else None,
            "limite_queda_pct": cargas.limite_queda_configurado(),
            "pode_decidir": ctx.pode(Permissao.UPLOAD_REFERENCIA),
            "erro_queda": erro_queda,
            "erros": erros or {},
            "valores_form": valores or {},
        },
        status=status,
    )


@roteador.get("/referencias/cargas/{carga_id}", response_class=HTMLResponse, include_in_schema=False)
def ver_carga(
    request: Request,
    carga_id: str,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> Response:
    return _tela_carga(request, con, ctx, _id(carga_id))


_DECISOES = {"aprovada": "aprovada", "aprovar": "aprovada", "recusada": "recusada", "recusar": "recusada"}


@roteador.post("/referencias/cargas/{carga_id}/decisao", response_class=HTMLResponse, include_in_schema=False)
def decidir_carga(
    request: Request,
    carga_id: str,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.UPLOAD_REFERENCIA))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
    form: Annotated[FormData, Depends(f.formulario)],
) -> Response:
    cid = _id(carga_id)
    erros: dict[str, str] = {}
    valores = f.valores_form(form)
    decisao = _DECISOES.get(f.texto(form, "decisao", erros, maximo=20) or "")
    if decisao is None:
        erros["geral"] = "Escolha aprovar ou recusar a carga."
    justificativa = f.justificativa(form, erros)
    remover_ausentes = f.marcado(form, "remover_ausentes")
    confirmar_queda = f.marcado(form, "confirmar_queda")
    if erros:
        return _tela_carga(request, con, ctx, cid, erros=erros, valores=valores, status=422)
    try:
        cargas.decidir(
            con,
            carga_id=cid,
            decisao=decisao,  # type: ignore[arg-type]
            ator=ctx.ator,
            justificativa=justificativa,
            remover_ausentes=remover_ausentes,
            confirmar_queda=confirmar_queda,
            agora=request.app.state.relogio.agora(),
            administradoras=administradoras_da_sessao(ctx, Permissao.UPLOAD_REFERENCIA),
            origem="web",
        )
    except TextoLivreRecusado as erro:
        return _tela_carga(request, con, ctx, cid, erros={"justificativa": str(erro)}, valores=valores, status=422)
    except cargas.CargaInexistente as erro:
        raise HTTPException(404, str(erro)) from None
    except cargas.CargaInvalida as erro:
        mensagem = str(erro)
        if "confirm" in mensagem:  # queda acima do limite ou remoção dos ausentes sem confirmação (D003-15)
            return _tela_carga(request, con, ctx, cid, erro_queda=mensagem, valores=valores, status=422)
        return _tela_carga(request, con, ctx, cid, erros={"geral": mensagem}, valores=valores, status=422)
    except AcessoNegado:
        raise HTTPException(403, "O seu perfil não tem permissão para esta ação.") from None
    return f.redirecionar(f"/referencias/cargas/{cid}", "carga_aprovada" if decisao == "aprovada" else "carga_recusada")


@roteador.get("/referencias/pendencias", response_class=HTMLResponse, include_in_schema=False)
def pendencias(
    request: Request,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER_REFERENCIA_INDIVIDUAL))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> Response:
    try:
        lista = consultas_web.pendencias_agregadas(con, _fonte(request))
    except FonteIndisponivel:
        raise HTTPException(503, "Fonte das tabelas de referência indisponível.") from None
    return renderizar(request, "referencias/pendencias.html", {"pendencias": lista})


@roteador.get("/referencias/tabelas/{tabela}", response_class=HTMLResponse, include_in_schema=False)
def tabela(
    request: Request,
    tabela: str,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER_REFERENCIA_INDIVIDUAL))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
    so_pendentes: str | None = None,
) -> Response:
    if tabela not in consultas_web.TABELAS:
        raise HTTPException(404, "Tabela de referência inexistente.")
    pendentes = so_pendentes in ("1", "true", "on", "sim")
    try:
        linhas = consultas_web.vigentes(con, _fonte(request), tabela, so_pendentes=pendentes)
    except FonteIndisponivel:
        raise HTTPException(503, "Fonte das tabelas de referência indisponível.") from None
    return renderizar(
        request, "referencias/tabela.html", {"tabela": tabela, "linhas": linhas, "so_pendentes": pendentes}
    )
