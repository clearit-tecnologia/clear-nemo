"""Perfil Fiscal (003) na API: versão vigente, histórico, versão antiga e edição por seção.

Mesmas regras das telas Jinja (`painel.web.rotas.perfil`): ler exige `VER`; editar, `EDITAR_PERFIL` com CSRF no
cabeçalho. A edição é por seção (`temas`, `exclusoes`, `trilha_zona_franca`), nunca o documento inteiro: a rota monta o
documento completo a partir da versão vigente mais a seção enviada e grava a versão N+1 pelo serviço da 003
(`perfil.nova_versao`, concorrência otimista por `numero_base`). Empresa e operações são só leitura.

Erros do serviço (`PerfilInvalido`, com caminho `temas[3].palavras_chave: ...`) voltam em `campos` com o caminho do
corpo enviado (`temas.<i>.palavras_chave`, `exclusoes.<i>.nome`, `termos`, `justificativa`; o resto em `geral`).
"""

from __future__ import annotations

import re
from typing import Annotated, Any

import psycopg
from fastapi import APIRouter, Body, Depends, HTTPException

from painel.acesso.autorizacao import MENSAGEM_PERFIL, administradoras_da_sessao, exige
from painel.acesso.contexto import ContextoAcesso
from painel.acesso.perfis import Permissao
from painel.referencia import consultas_web, perfil
from painel.referencia.acesso import LIMITE_JUSTIFICATIVA, AcessoNegado, TextoLivreRecusado
from painel.web import presumidos
from painel.web.api import esquemas, mensagens_003
from painel.web.api.erros import ErroValidacao
from painel.web.banco import conexao
from painel.web.rotas import _formulario as f

roteador = APIRouter(tags=["perfil fiscal"])

SECOES_EDITAVEIS = ("temas", "exclusoes", "trilha_zona_franca")
LIMITE_LISTA = f.LIMITE_CAMPO  # o textarea da tela: até 10000 caracteres por lista
LIMITE_CODIGO_NOVO = 60
_CAMINHO = re.compile(r"^(?P<secao>[a-z_]+)(?:\[(?P<i>\d+)\])?(?:\.(?P<campo>[a-z_]+))?")

# Rótulos das macros de `componentes/referencia.html` e `componentes/historico.html`.
ROTULOS_SECAO = {
    "empresa": "Empresa",
    "operacoes": "Operações",
    "temas": "Temas",
    "exclusoes": "Lista de exclusão",
    "trilha_zona_franca": "Trilha Zona Franca",
}
ROTULOS_REGIME = {
    "lucro_real": "Lucro Real",
    "lucro_presumido": "Lucro Presumido",
    "simples_nacional": "Simples Nacional",
}
ROTULOS_DOCUMENTO = {"nfe": "NF-e", "nfse": "NFS-e", "fatura": "Fatura de locação", "nota_de_debito": "Nota de débito"}
ROTULOS_ORIGEM = {
    "ia": "Sugestão da IA",
    "humano": "Decisão de pessoa",
    "regra": "Regra automática",
    "sistema": "Sistema",
}

# PRESUMIDO(003-d010-perfil), PRESUMIDO(003-d004-exclusoes): conteúdo redigido pela equipe (D003-10). Mesmo texto da
# tela (o registro é idempotente).
PRESUMIDO_PERFIL = "003-d010-perfil"
PRESUMIDO_EXCLUSOES = "003-d004-exclusoes"
presumidos.registrar(
    PRESUMIDO_PERFIL,
    "Temas, palavras-chave e termos da trilha Zona Franca redigidos pela equipe; aguardam aprovação do fiscal.",
)
presumidos.registrar(
    PRESUMIDO_EXCLUSOES, "Lista de exclusão (temas que não se aplicam à ClearIT) aguarda validação do fiscal."
)

_RESPOSTAS_EDICAO = {
    404: {"model": esquemas.Erro, "description": "Seção inexistente ou não editável; perfil ainda não gravado"},
    409: {"model": esquemas.Erro, "description": "Outra versão foi salva depois de `numero_base`"},
}


def _rotulos() -> esquemas.RotulosPerfil:
    return esquemas.RotulosPerfil(
        secoes=ROTULOS_SECAO, regimes=ROTULOS_REGIME, documentos=ROTULOS_DOCUMENTO, origens=ROTULOS_ORIGEM
    )


def _presumidos() -> list[esquemas.Presumido]:
    return [
        esquemas.Presumido.model_validate(presumidos.PRESUMIDOS[p]) for p in (PRESUMIDO_PERFIL, PRESUMIDO_EXCLUSOES)
    ]


def _documento(con: psycopg.Connection, numero: int | None = None) -> perfil.DocumentoPerfil:
    try:
        return perfil.documento(con, numero)
    except perfil.PerfilAusente:
        if numero is None:
            raise HTTPException(404, "O Perfil Fiscal ainda não foi gravado (rode a semente da 003).") from None
        raise HTTPException(404, f"A versão {numero} do Perfil Fiscal não existe.") from None


def _doc_api(doc: perfil.DocumentoPerfil) -> esquemas.DocumentoPerfil:
    return esquemas.DocumentoPerfil.model_validate(doc.model_dump(mode="json"))


def montar_pagina(ctx: ContextoAcesso, con: psycopg.Connection) -> esquemas.PaginaPerfil:
    """O contexto de `rotas.perfil.ver`, em JSON."""
    documento = _documento(con)
    vigente = consultas_web.vigente_perfil(con)
    return esquemas.PaginaPerfil(
        documento=_doc_api(documento),
        vigente=esquemas.VigentePerfil.model_validate(vigente) if vigente else None,
        versoes=[
            esquemas.VersaoPerfil.model_validate({**vars(v), "href": f"/perfil/versoes/{v.numero}"})
            for v in consultas_web.versoes_perfil(con)
        ],
        pode_editar=ctx.pode(Permissao.EDITAR_PERFIL),
        secoes_editaveis=list(SECOES_EDITAVEIS),
        presumidos=_presumidos(),
        rotulos=_rotulos(),
    )


@roteador.get("/perfil", response_model=esquemas.PaginaPerfil, responses={404: {"model": esquemas.Erro}})
def ver(
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> esquemas.PaginaPerfil:
    return montar_pagina(ctx, con)


@roteador.get(
    "/perfil/versoes/{numero}", response_model=esquemas.VersaoPerfilDetalhe, responses={404: {"model": esquemas.Erro}}
)
def versao(
    numero: str,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> esquemas.VersaoPerfilDetalhe:
    if not numero.isdigit() or len(numero) > 9:
        raise HTTPException(404, "Versão do Perfil Fiscal inexistente.")
    n = int(numero)
    documento = _documento(con, n)
    anterior = _documento(con, n - 1) if n > 0 else None
    return esquemas.VersaoPerfilDetalhe(
        numero=n,
        documento=_doc_api(documento),
        secoes_alteradas=perfil.secoes_alteradas(anterior, documento),
        presumidos=_presumidos(),
        rotulos=_rotulos(),
    )


# ---- montagem do documento a partir da seção enviada ---------------------------------------------------


def _lista(valores: list[str], campo: str, campos: dict[str, str]) -> list[str]:
    """Um item por linha, sem vazios (como o textarea da tela), com o mesmo limite total de caracteres."""
    itens = [linha for v in valores for linha in f.linhas(v)]
    total = sum(len(x) for x in itens)
    if total > LIMITE_LISTA:
        campos[campo] = f"O campo tem {total} caracteres; o limite é {LIMITE_LISTA}."
    return itens


def _justificativa(valor: str, campos: dict[str, str]) -> str:
    """Mesma regra de `_formulario.justificativa`: obrigatória e até `LIMITE_JUSTIFICATIVA`."""
    valor = valor.strip()
    if not valor:
        campos["justificativa"] = "Informe a justificativa (obrigatória)."
    elif len(valor) > LIMITE_JUSTIFICATIVA:
        campos["justificativa"] = f"A justificativa tem {len(valor)} caracteres; o limite é {LIMITE_JUSTIFICATIVA}."
    return valor


def _montar(
    secao: str, base: perfil.DocumentoPerfil, corpo: esquemas.EditarSecaoPerfil, campos: dict[str, str]
) -> tuple[dict[str, Any], dict[str, list[str]]]:
    """Documento completo (vigente + seção enviada) e, por seção, o caminho no corpo de cada índice da lista montada
    (para levar os erros do serviço ao campo certo)."""
    doc = base.model_dump(mode="json")
    chaves: dict[str, list[str]] = {"temas": [], "exclusoes": []}
    nome_campo = {"temas": "temas", "exclusoes": "exclusoes", "trilha_zona_franca": "termos"}[secao]
    outros = {"temas", "exclusoes", "termos"} - {nome_campo}
    for outro in sorted(outros):
        if getattr(corpo, outro) is not None:
            campos[outro] = f"Esta seção só aceita `{nome_campo}`."
    if getattr(corpo, nome_campo) is None:
        campos[nome_campo] = "Campo obrigatório."
        return doc, chaves
    if secao == "temas":
        enviados: dict[str, int] = {}
        for i, t in enumerate(corpo.temas or []):
            if t.codigo in enviados:
                campos[f"temas.{i}.codigo"] = "Tema repetido."
            elif t.codigo not in {x.codigo for x in base.temas}:
                campos[f"temas.{i}.codigo"] = "Tema inexistente no Perfil Fiscal (tema não é criado por aqui)."
            enviados.setdefault(t.codigo, i)
        faltando = [x.codigo for x in base.temas if x.codigo not in enviados]
        if faltando:
            campos["temas"] = (
                "Envie todos os temas; tema não é removido, só desativado (ativo=false). Faltam: "
                + ", ".join(faltando)
                + "."
            )
            return doc, chaves
        temas = []
        for t in base.temas:
            i = enviados[t.codigo]
            enviado = (corpo.temas or [])[i]
            temas.append(
                t.model_dump(mode="json")
                | {
                    "ativo": enviado.ativo,
                    "palavras_chave": _lista(enviado.palavras_chave, f"temas.{i}.palavras_chave", campos),
                }
            )
            chaves["temas"].append(f"temas.{i}")
        doc["temas"] = temas
    elif secao == "exclusoes":
        existentes = {x.codigo for x in base.exclusoes}
        exclusoes = []
        for i, x in enumerate(corpo.exclusoes or []):
            codigo = x.codigo.strip()
            if codigo not in existentes and len(codigo) > LIMITE_CODIGO_NOVO:
                campos[f"exclusoes.{i}.codigo"] = (
                    f"O campo tem {len(codigo)} caracteres; o limite é {LIMITE_CODIGO_NOVO}."
                )
            exclusoes.append(
                {
                    "codigo": codigo,
                    "nome": x.nome.strip(),
                    "palavras_chave": _lista(x.palavras_chave, f"exclusoes.{i}.palavras_chave", campos),
                }
            )
            chaves["exclusoes"].append(f"exclusoes.{i}")
        doc["exclusoes"] = exclusoes
    else:
        doc["trilha_zona_franca"] = {"termos": _lista(corpo.termos or [], "termos", campos)}
    return doc, chaves


def _campos_do_perfil(mensagens: list[str], chaves: dict[str, list[str]]) -> dict[str, str]:
    """`temas[3].palavras_chave: ...` → `temas.<i do corpo>.palavras_chave`; sem campo correspondente → `geral`."""
    campos: dict[str, str] = {}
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
                    chave = f"{chaves[secao][int(i)]}.{campo}"
        f.adicionar_erro(campos, chave, mensagem if chave == "geral" else texto)
    return campos


@roteador.post("/perfil/secoes/{secao}", response_model=esquemas.ResultadoPerfil, responses=_RESPOSTAS_EDICAO)
def editar(
    secao: str,
    corpo: Annotated[esquemas.EditarSecaoPerfil, Body()],
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.EDITAR_PERFIL))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> esquemas.ResultadoPerfil:
    """Grava a versão N+1 com a seção do caminho (`temas` | `exclusoes` | `trilha_zona_franca`)."""
    if secao not in SECOES_EDITAVEIS:
        raise HTTPException(404, "Seção do Perfil Fiscal inexistente ou não editável.")
    base = _documento(con)
    campos: dict[str, str] = {}
    justificativa = _justificativa(corpo.justificativa, campos)
    documento, chaves = _montar(secao, base, corpo, campos)
    if campos:
        raise ErroValidacao(campos)
    # Fora de `con.transaction()`: o serviço confere o acesso com a conexão parada e abre a própria transação.
    try:
        perfil.nova_versao(
            con,
            documento,
            numero_base=corpo.numero_base,
            ator=ctx.ator,
            justificativa=justificativa,
            administradoras=administradoras_da_sessao(ctx, Permissao.EDITAR_PERFIL),
            origem="web",
        )
    except TextoLivreRecusado as erro:
        raise ErroValidacao({"justificativa": str(erro)}) from None
    except perfil.PerfilInvalido as erro:
        raise ErroValidacao(_campos_do_perfil(erro.erros, chaves)) from None
    except perfil.ConflitoDeVersao as erro:
        raise HTTPException(409, str(erro)) from None
    except perfil.PerfilAusente as erro:
        raise HTTPException(404, str(erro)) from None
    except AcessoNegado:
        raise HTTPException(403, MENSAGEM_PERFIL) from None
    return esquemas.ResultadoPerfil(mensagem=mensagens_003.NOVA_VERSAO, perfil=montar_pagina(ctx, con))
