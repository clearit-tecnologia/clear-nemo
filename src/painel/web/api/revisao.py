"""Revisão do pré-diagnóstico (006) na API: fila, detalhe, aprovar/descartar, ajustar e geração do plano de ação.

As telas Jinja2 saíram em 20/12/2026 (ADR-100); os presumidos da 005 e da 006, os estados, os esforços e os
acompanhantes ficam aqui. Decisão, ajuste e geração conferem a administradora fora de transação e gravam auditoria +
evento na mesma transação. Ler exige `VER`; decidir, `REVISAR_DIAGNOSTICO`; gerar o plano, `GERIR_ACOES` (com CSRF no
cabeçalho). Os `href` apontam para as telas atuais. Mudou desde que abriu (`numero_base`) ou já decidido → 409;
validação → 422 com `campos`.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal
from uuid import UUID

import psycopg
from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request

from painel.acesso.autorizacao import MENSAGEM_PERFIL, administradoras_da_sessao, exige
from painel.acesso.contexto import ContextoAcesso
from painel.acesso.perfis import Permissao
from painel.diagnostico import consulta as dconsulta
from painel.diagnostico.regras import juridico, prioridade
from painel.nucleo import tempo
from painel.referencia.acesso import AcessoNegado, administradoras
from painel.revisao import (
    AREAS,
    PRESUMIDO_ACOMPANHANTE,
    PRESUMIDO_APROVACAO,
    Conflito,
    ErroValidacao,
    NaoEncontrado,
    consultas,
    decisao,
    geracao,
)
from painel.web import presumidos
from painel.web.api import apoio as f
from painel.web.api import esquemas
from painel.web.api.apoio import autor_da_sessao
from painel.web.api.erros import ErroValidacao as ErroValidacaoApi
from painel.web.api.mensagens import MENSAGENS
from painel.web.banco import conexao

roteador = APIRouter(tags=["revisão"])

# PRESUMIDO(fis-d005-03), PRESUMIDO(fis-d005-15), PRESUMIDO(dir-d005-06): pré-diagnóstico (005), mostrado na revisão
presumidos.registrar(
    prioridade.PRESUMIDO_ID, "Cortes de urgência e matriz urgência × esforço aguardam validação do fiscal."
)
presumidos.registrar(juridico.PRESUMIDO_ID, "Lista de termos que levam ao jurídico aguarda validação do fiscal.")
presumidos.registrar(juridico.DESTINO_PRESUMIDO_ID, "Quem é o jurídico (interno ou escritório) cabe à ClearIT.")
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

MSG_NAO_ENCONTRADO = "Pré-diagnóstico não encontrado."
MSG_PLANO_GERADO = "O plano de ação deste diagnóstico já foi gerado; acompanhe-o em Ações."
_RESPOSTAS_DECISAO = {
    404: {"model": esquemas.Erro, "description": "Pré-diagnóstico inexistente"},
    409: {"model": esquemas.Erro, "description": "Já decidido, ou o diagnóstico mudou desde que foi aberto"},
}

# Mensagens dos serviços da 006 → campo do formulário (o resto vai para `geral`). As mensagens continuam nos serviços.
_PREFIXOS_CAMPO: tuple[tuple[str, str], ...] = (
    ("A justificativa", "justificativa"),
    ("Informe como a mudança afeta", "como_afeta"),
    ("Como afeta:", "como_afeta"),
    ("Contorno ", "como_contornar"),
    ("Cada alternativa de contorno", "como_contornar"),
    ("Escolha o tipo de evidência", "tipo"),
    ("Escolha o arquivo", "arquivo"),
    ("Tipo de arquivo não aceito", "arquivo"),
    ("O arquivo ", "arquivo"),
    ("O conteúdo do arquivo", "arquivo"),
    ("Informe um link", "url"),
    ("O link ", "url"),
    ("Descreva o que a evidência", "descricao"),
    ("A descrição da evidência", "descricao"),
)


def campos_do_servico(erro: ErroValidacao) -> dict[str, str]:
    """`ErroValidacao` (lista de mensagens) → `campos` da API. "Ação N: ..." da geração vira `linhas.<N-1>`."""
    campos: dict[str, str] = {}
    for msg in erro.mensagens:
        chave = next((c for p, c in _PREFIXOS_CAMPO if msg.startswith(p)), "geral")
        if msg.startswith("Ação ") and ":" in msg:
            n = msg[5 : msg.index(":")]
            if n.isdigit():
                chave = f"linhas.{int(n) - 1}"
        f.adicionar_erro(campos, chave, msg)
    return campos


def id_ou_404(valor: str, mensagem: str = MSG_NAO_ENCONTRADO) -> str:
    """Id do caminho como UUID canônico; o que não é UUID é 404 (como nas telas)."""
    try:
        return str(UUID(valor))
    except ValueError:
        raise HTTPException(404, mensagem) from None


def _hoje(request: Request):
    return tempo.hoje_local(request.app.state.relogio)


def acompanhantes(ctx: ContextoAcesso) -> frozenset[str]:
    """PRESUMIDO(fis-d006-01): administradoras da lista `PAINEL_ADMINISTRADORAS` + a própria sessão, se ela é
    administradora pelo perfil (o login de teste e o SSO não dependem da lista)."""
    lista = set(administradoras())
    if ctx.pode(Permissao.REVISAR_DIAGNOSTICO):
        lista.add(ctx.ator.strip().casefold())
    return frozenset(lista)


def href_revisao(diagnostico_id: str) -> str:
    return f"/revisao/{diagnostico_id}"


def _diag(con: psycopg.Connection, diagnostico_id: str) -> dict[str, Any]:
    d = dconsulta.detalhe(con, diagnostico_id)
    if d is None:
        raise HTTPException(404, MSG_NAO_ENCONTRADO)
    return d


def montar_detalhe(request: Request, ctx: ContextoAcesso, con: psycopg.Connection, did: str) -> esquemas.DetalheRevisao:
    """O contexto de `rotas.revisao.tela_detalhe`, em JSON, + as razões de "por que revisar" da fila."""
    d = _diag(con, did)
    dec = consultas.decisao(con, did)
    return esquemas.DetalheRevisao(
        diag=esquemas.Diagnostico.model_validate(d),
        decisao=esquemas.DecisaoRevisao.model_validate(dec) if dec else None,
        versoes=[esquemas.VersaoHistorico.model_validate(v) for v in consultas.versoes_diagnostico(d)],
        aguardando_juridico=consultas.juridico_pendente(con, did, d)["requer"],
        pode_decidir=dec is None and ctx.pode(Permissao.REVISAR_DIAGNOSTICO),
        pode_gerar=ctx.pode(Permissao.GERIR_ACOES) and not consultas.tem_acoes(con, did),
        numero_base=d["versao"]["numero"],
        **consultas.por_que_revisar(con, did, _hoje(request)),
        href=href_revisao(did),
    )


# ---- leitura -----------------------------------------------------------------------------------------


@roteador.get("/revisao", response_model=esquemas.ListaRevisao)
def fila(
    request: Request,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
    estado: Annotated[esquemas.EstadoRevisao | None, Query()] = None,
    relevancia: Annotated[Literal["alta", "media"] | None, Query()] = None,
) -> esquemas.ListaRevisao:
    linhas = consultas.fila(con, estado=estado, relevancia=relevancia, hoje=_hoje(request))
    return esquemas.ListaRevisao(
        diagnosticos=[esquemas.LinhaRevisao.model_validate({**x, "href": href_revisao(x["id"])}) for x in linhas],
        estados=[esquemas.Opcao(valor=v, rotulo=r) for v, r in ESTADOS],
    )


@roteador.get(
    "/revisao/{diagnostico_id}", response_model=esquemas.DetalheRevisao, responses={404: {"model": esquemas.Erro}}
)
def detalhe(
    request: Request,
    diagnostico_id: str,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> esquemas.DetalheRevisao:
    return montar_detalhe(request, ctx, con, id_ou_404(diagnostico_id))


# ---- decisão -----------------------------------------------------------------------------------------


def _decidir(request: Request, ctx: ContextoAcesso, con: psycopg.Connection, diagnostico_id: str,
             corpo: esquemas.DecidirRevisao, qual: str) -> esquemas.ResultadoRevisao:  # fmt: skip
    did = id_ou_404(diagnostico_id)
    _diag(con, did)  # 404 antes de qualquer validação
    try:
        decisao.decidir(
            con,
            diagnostico_id=did,
            decisao=qual,
            justificativa=corpo.justificativa,
            autor=autor_da_sessao(ctx),
            agora=request.app.state.relogio.agora(),
            administradoras=administradoras_da_sessao(ctx, Permissao.REVISAR_DIAGNOSTICO),
            numero_base=corpo.numero_base,
        )
    except ErroValidacao as erro:
        raise ErroValidacaoApi(campos_do_servico(erro)) from None
    except Conflito as erro:
        raise HTTPException(409, str(erro)) from None
    except AcessoNegado:
        raise HTTPException(403, MENSAGEM_PERFIL) from None
    msg = "diagnostico_aprovado" if qual == "aprovado" else "diagnostico_descartado"
    return esquemas.ResultadoRevisao(mensagem=MENSAGENS[msg], revisao=montar_detalhe(request, ctx, con, did))


@roteador.post(
    "/revisao/{diagnostico_id}/aprovar", response_model=esquemas.ResultadoRevisao, responses=_RESPOSTAS_DECISAO
)
def aprovar(
    request: Request,
    diagnostico_id: str,
    corpo: Annotated[esquemas.DecidirRevisao, Body()],
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.REVISAR_DIAGNOSTICO))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> esquemas.ResultadoRevisao:
    return _decidir(request, ctx, con, diagnostico_id, corpo, "aprovado")


@roteador.post(
    "/revisao/{diagnostico_id}/descartar", response_model=esquemas.ResultadoRevisao, responses=_RESPOSTAS_DECISAO
)
def descartar(
    request: Request,
    diagnostico_id: str,
    corpo: Annotated[esquemas.DecidirRevisao, Body()],
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.REVISAR_DIAGNOSTICO))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> esquemas.ResultadoRevisao:
    return _decidir(request, ctx, con, diagnostico_id, corpo, "descartado")


@roteador.post(
    "/revisao/{diagnostico_id}/ajustar", response_model=esquemas.ResultadoRevisao, responses=_RESPOSTAS_DECISAO
)
def ajustar(
    request: Request,
    diagnostico_id: str,
    corpo: Annotated[esquemas.AjustarRevisao, Body()],
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.REVISAR_DIAGNOSTICO))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> esquemas.ResultadoRevisao:
    did = id_ou_404(diagnostico_id)
    _diag(con, did)
    erros: dict[str, str] = {}
    textos = {"como_afeta": corpo.como_afeta.strip(), "como_contornar": corpo.como_contornar.strip()}
    for campo, valor in textos.items():  # mesmo limite do formulário (`f.texto(..., maximo=LIMITE_TEXTO)`)
        if len(valor) > decisao.LIMITE_TEXTO:
            erros[campo] = f"O campo tem {len(valor)} caracteres; o limite é {decisao.LIMITE_TEXTO}."
    if erros:
        raise ErroValidacaoApi(erros)
    try:
        decisao.ajustar(
            con,
            diagnostico_id=did,
            numero_base=corpo.numero_base,
            como_afeta=textos["como_afeta"] or None,
            como_contornar=textos["como_contornar"] or None,
            justificativa=corpo.justificativa,
            autor=autor_da_sessao(ctx),
            agora=request.app.state.relogio.agora(),
            administradoras=administradoras_da_sessao(ctx, Permissao.REVISAR_DIAGNOSTICO),
        )
    except ErroValidacao as erro:
        raise ErroValidacaoApi(campos_do_servico(erro)) from None
    except Conflito as erro:
        raise HTTPException(409, str(erro)) from None
    except AcessoNegado:
        raise HTTPException(403, MENSAGEM_PERFIL) from None
    return esquemas.ResultadoRevisao(
        mensagem=MENSAGENS["diagnostico_ajustado"], revisao=montar_detalhe(request, ctx, con, did)
    )


# ---- geração do plano de ação ------------------------------------------------------------------------


@roteador.get(
    "/revisao/{diagnostico_id}/gerar-acoes",
    response_model=esquemas.PropostaAcoes,
    responses={
        404: {"model": esquemas.Erro},
        409: {"model": esquemas.Erro, "description": "Sem aprovação, ou o plano já foi gerado"},
    },
)
def proposta(
    request: Request,
    diagnostico_id: str,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.GERIR_ACOES))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> esquemas.PropostaAcoes:
    did = id_ou_404(diagnostico_id)
    d = _diag(con, did)
    if consultas.tem_acoes(con, did):
        raise HTTPException(409, MSG_PLANO_GERADO)
    try:
        linhas = geracao.linhas_sugeridas(con, did, _hoje(request))
    except Conflito as erro:
        raise HTTPException(409, str(erro)) from None
    return esquemas.PropostaAcoes(
        diagnostico_id=did,
        item_titulo=d["item_titulo"],
        linhas=[esquemas.LinhaProposta.model_validate(x) for x in linhas],
        acompanhantes=[esquemas.Opcao(valor=a, rotulo=a) for a in sorted(acompanhantes(ctx))],
        areas=[esquemas.Opcao(valor=a, rotulo=consultas.ROTULO_AREA.get(a, a)) for a in AREAS],
        esforcos=[esquemas.Opcao.model_validate(e) for e in ESFORCOS],
        presumidos=[esquemas.Presumido.model_validate(presumidos.PRESUMIDOS[PRESUMIDO_ACOMPANHANTE])],
    )


@roteador.post(
    "/revisao/{diagnostico_id}/acoes",
    response_model=esquemas.ResultadoGeracao,
    responses={
        404: {"model": esquemas.Erro},
        409: {"model": esquemas.Erro, "description": "Sem aprovação, ou o plano já foi gerado (inclusive em corrida)"},
    },
)
def gerar(
    request: Request,
    diagnostico_id: str,
    corpo: Annotated[esquemas.GerarAcoes, Body()],
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.GERIR_ACOES))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> esquemas.ResultadoGeracao:
    did = id_ou_404(diagnostico_id)
    _diag(con, did)
    relogio = request.app.state.relogio
    enviadas = [
        geracao.LinhaEnviada(
            origem=x.origem,
            indice=x.indice,
            incluir=x.incluir,
            descricao=x.descricao,
            executor_area=x.executor_area,
            executor_nome=x.executor_nome,
            acompanhante=x.acompanhante,
            prazo=x.prazo.isoformat() if x.prazo else None,
            esforco=x.esforco,
        )
        for x in corpo.linhas
    ]
    try:
        ids = geracao.criar_acoes(
            con,
            diagnostico_id=did,
            enviadas=enviadas,
            justificativa=corpo.justificativa,
            autor=autor_da_sessao(ctx),
            agora=relogio.agora(),
            hoje=tempo.hoje_local(relogio),
            acompanhantes=acompanhantes(ctx),
            administradoras=administradoras_da_sessao(ctx, Permissao.GERIR_ACOES),
        )
    except ErroValidacao as erro:
        raise ErroValidacaoApi(campos_do_servico(erro)) from None
    except Conflito as erro:
        raise HTTPException(409, str(erro)) from None
    except NaoEncontrado:
        raise HTTPException(404, MSG_NAO_ENCONTRADO) from None
    except AcessoNegado:
        raise HTTPException(403, MENSAGEM_PERFIL) from None
    return esquemas.ResultadoGeracao(mensagem=MENSAGENS["acoes_criadas"], acao_ids=[str(i) for i in ids], href="/acoes")
