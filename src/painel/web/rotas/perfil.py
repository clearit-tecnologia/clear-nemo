"""Telas do Perfil Fiscal (spec 003 §5.1; 003-T11): ver, histórico de versões e edição por seção.

A edição é por seção (`temas`, `exclusoes`, `trilha_zona_franca`), nunca o YAML inteiro: a rota monta o
documento completo a partir da versão vigente mais a seção enviada e grava a versão N+1 pelo serviço da 003
(`perfil.nova_versao`, com concorrência otimista por `numero_base`). Empresa e operações são só leitura.
"""

from __future__ import annotations

import re
from typing import Annotated, Any

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, Response
from starlette.datastructures import FormData

from painel.acesso.autorizacao import administradoras_da_sessao, exige
from painel.acesso.contexto import ContextoAcesso
from painel.acesso.perfis import Permissao
from painel.referencia import consultas_web, perfil
from painel.referencia.acesso import AcessoNegado, TextoLivreRecusado
from painel.web import presumidos
from painel.web.banco import conexao
from painel.web.render import renderizar
from painel.web.rotas import _formulario as f

roteador = APIRouter()

SECOES_EDITAVEIS = ("temas", "exclusoes", "trilha_zona_franca")
_CAMINHO = re.compile(r"^(?P<secao>[a-z_]+)(?:\[(?P<i>\d+)\])?(?:\.(?P<campo>[a-z_]+))?")

# PRESUMIDO(003-d010-perfil), PRESUMIDO(003-d004-exclusoes): conteúdo redigido pela equipe (D003-10)
presumidos.registrar(
    "003-d010-perfil",
    "Temas, palavras-chave e termos da trilha Zona Franca redigidos pela equipe; aguardam aprovação do fiscal.",
)
presumidos.registrar(
    "003-d004-exclusoes", "Lista de exclusão (temas que não se aplicam à ClearIT) aguarda validação do fiscal."
)


def _documento(con: psycopg.Connection, numero: int | None = None) -> perfil.DocumentoPerfil:
    try:
        return perfil.documento(con, numero)
    except perfil.PerfilAusente:
        if numero is None:
            raise HTTPException(404, "O Perfil Fiscal ainda não foi gravado (rode a semente da 003).") from None
        raise HTTPException(404, f"A versão {numero} do Perfil Fiscal não existe.") from None


@roteador.get("/perfil", response_class=HTMLResponse, include_in_schema=False)
def ver(
    request: Request,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> Response:
    documento = _documento(con)
    return renderizar(
        request,
        "perfil/index.html",
        {
            "documento": documento,
            "vigente": consultas_web.vigente_perfil(con),
            "versoes": consultas_web.versoes_perfil(con),
            "pode_editar": ctx.pode(Permissao.EDITAR_PERFIL),
        },
    )


@roteador.get("/perfil/versoes/{numero}", response_class=HTMLResponse, include_in_schema=False)
def versao(
    request: Request,
    numero: str,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> Response:
    if not numero.isdigit() or len(numero) > 9:
        raise HTTPException(404, "Versão do Perfil Fiscal inexistente.")
    n = int(numero)
    documento = _documento(con, n)
    anterior = _documento(con, n - 1) if n > 0 else None
    return renderizar(
        request,
        "perfil/versao.html",
        {"documento": documento, "numero": n, "secoes_alteradas": perfil.secoes_alteradas(anterior, documento)},
    )


def _secao(secao: str) -> str:
    if secao not in SECOES_EDITAVEIS:
        raise HTTPException(404, "Seção do Perfil Fiscal inexistente ou não editável.")
    return secao


def _tela_editar(
    request: Request,
    secao: str,
    documento: perfil.DocumentoPerfil,
    numero_base: int | None,
    *,
    erros: dict[str, str] | None = None,
    valores: dict[str, Any] | None = None,
    status: int = 200,
) -> Response:
    return renderizar(
        request,
        "perfil/editar.html",
        {
            "secao": secao,
            "documento": documento,
            "numero_base": numero_base,
            "erros": erros or {},
            "valores_form": valores or {},
        },
        status=status,
    )


@roteador.get("/perfil/editar/{secao}", response_class=HTMLResponse, include_in_schema=False)
def editar_formulario(
    request: Request,
    secao: str,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.EDITAR_PERFIL))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> Response:
    secao = _secao(secao)
    vigente = consultas_web.vigente_perfil(con)
    documento = _documento(con)
    return _tela_editar(request, secao, documento, vigente["numero"] if vigente else None)


# ---- montagem do documento a partir da seção enviada ---------------------------------------------------
def _montar(
    secao: str, base: perfil.DocumentoPerfil, form: FormData, erros: dict[str, str]
) -> tuple[dict[str, Any], dict[str, list[str]]]:
    """Documento completo (vigente + seção enviada) e, por seção, a chave do formulário de cada índice da
    lista montada (para levar os erros do serviço ao campo certo)."""
    doc = base.model_dump(mode="json")
    chaves: dict[str, list[str]] = {"temas": [], "exclusoes": []}
    if secao == "temas":
        temas = []
        for t in base.temas:
            p = f"tema-{t.codigo}"
            temas.append(
                t.model_dump(mode="json")
                | {
                    "ativo": f.marcado(form, f"{p}-ativo"),
                    "palavras_chave": f.linhas(f.texto(form, f"{p}-palavras_chave", erros)),
                }
            )
            chaves["temas"].append(p)
        doc["temas"] = temas
    elif secao == "exclusoes":
        exclusoes = []
        for i, x in enumerate(base.exclusoes):
            p = f"exclusoes-{i}"
            codigo_form = f.texto(form, f"{p}-codigo", erros, maximo=100)
            if codigo_form is not None and codigo_form != x.codigo:
                erros["geral"] = (
                    "A lista de exclusão mudou desde que a página foi aberta. Recarregue e refaça a edição."
                )
            if f.marcado(form, f"{p}-remover"):
                continue
            exclusoes.append(
                {
                    "codigo": x.codigo,
                    "nome": f.texto(form, f"{p}-nome", erros, maximo=200) or "",
                    "palavras_chave": f.linhas(f.texto(form, f"{p}-palavras_chave", erros)),
                }
            )
            chaves["exclusoes"].append(p)
        nova = {
            "codigo": f.texto(form, "exclusoes-nova-codigo", erros, maximo=60),
            "nome": f.texto(form, "exclusoes-nova-nome", erros, maximo=200),
            "palavras_chave": f.linhas(f.texto(form, "exclusoes-nova-palavras_chave", erros)),
        }
        if any(nova.values()):
            exclusoes.append(
                {"codigo": nova["codigo"] or "", "nome": nova["nome"] or "", "palavras_chave": nova["palavras_chave"]}
            )
            chaves["exclusoes"].append("exclusoes-nova")
        doc["exclusoes"] = exclusoes
    else:
        doc["trilha_zona_franca"] = {"termos": f.linhas(f.texto(form, "termos", erros))}
    return doc, chaves


def _erros_do_perfil(mensagens: list[str], chaves: dict[str, list[str]]) -> dict[str, str]:
    """`temas[3].palavras_chave: ...` → `tema-<codigo>-palavras_chave`; sem campo correspondente → `geral`."""
    erros: dict[str, str] = {}
    for mensagem in mensagens:
        caminho, sep, texto = mensagem.partition(": ")
        m = _CAMINHO.match(caminho) if sep else None
        chave = "geral"
        if m:
            secao, i, campo = m["secao"], m["i"], m["campo"]
            if secao == "justificativa":
                chave = "justificativa"
            elif secao == "trilha_zona_franca":
                chave = "termos"
            elif secao in chaves and i is not None and int(i) < len(chaves[secao]):
                validos = ("ativo", "palavras_chave") if secao == "temas" else ("codigo", "nome", "palavras_chave")
                if campo in validos:
                    chave = f"{chaves[secao][int(i)]}-{campo}"
        f.adicionar_erro(erros, chave, mensagem if chave == "geral" else texto)
    return erros


@roteador.post("/perfil/editar/{secao}", response_class=HTMLResponse, include_in_schema=False)
def editar(
    request: Request,
    secao: str,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.EDITAR_PERFIL))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
    form: Annotated[FormData, Depends(f.formulario)],
) -> Response:
    secao = _secao(secao)
    base = _documento(con)
    erros: dict[str, str] = {}
    valores = f.valores_form(form)
    bruto_base = f.texto(form, "numero_base", erros, maximo=12) or ""
    numero_base = int(bruto_base) if bruto_base.isdigit() else None
    if numero_base is None:
        erros["geral"] = "A página não informou a versão de partida. Recarregue e refaça a edição."
    justificativa = f.justificativa(form, erros)
    documento, chaves = _montar(secao, base, form, erros)

    def falha(erros_: dict[str, str], status: int) -> Response:
        return _tela_editar(request, secao, base, numero_base, erros=erros_, valores=valores, status=status)

    if erros:
        return falha(erros, 422)
    # Fora de `con.transaction()`: o serviço confere o acesso com a conexão parada e abre a própria transação.
    try:
        perfil.nova_versao(
            con,
            documento,
            numero_base=numero_base,
            ator=ctx.ator,
            justificativa=justificativa,
            administradoras=administradoras_da_sessao(ctx, Permissao.EDITAR_PERFIL),
            origem="web",
        )
    except TextoLivreRecusado as erro:
        return falha({"justificativa": str(erro)}, 422)
    except perfil.PerfilInvalido as erro:
        return falha(_erros_do_perfil(erro.erros, chaves), 422)
    except perfil.ConflitoDeVersao as erro:
        return falha({"geral": str(erro)}, 409)
    except perfil.PerfilAusente as erro:
        raise HTTPException(404, str(erro)) from None
    except AcessoNegado:
        raise HTTPException(403, "O seu perfil não tem permissão para esta ação.") from None
    return f.redirecionar("/perfil", "nova_versao")
