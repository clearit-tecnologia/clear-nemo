"""Mapa de Benefícios (003) na API: Mapa vigente, detalhe do benefício, mudança de status e decisão das sugestões.

Mesmas regras das telas Jinja (`painel.web.rotas.mapa`): ler exige `VER`; mudar, `ALTERAR_MAPA` com CSRF no
cabeçalho. As regras (evidência oficial, trecho literal, substituto, ciclo) ficam no serviço da 003
(`referencia.mapa`); a rota só confere o corpo e leva a mensagem do serviço ao campo (`campos`).
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Annotated
from uuid import UUID

import psycopg
from fastapi import APIRouter, Body, Depends, HTTPException, Request

from painel.acesso.autorizacao import MENSAGEM_PERFIL, administradoras_da_sessao, exige
from painel.acesso.contexto import ContextoAcesso
from painel.acesso.perfis import Permissao
from painel.referencia import consultas_web, mapa
from painel.referencia.acesso import LIMITE_JUSTIFICATIVA, AcessoNegado, TextoLivreRecusado
from painel.web import presumidos
from painel.web.api import esquemas, mensagens_003
from painel.web.api.erros import ErroValidacao
from painel.web.banco import conexao

roteador = APIRouter(tags=["mapa de benefícios"])

# Rótulo e tom do selo de cada status (macro `STATUS_BENEFICIO` de `componentes/referencia.html`).
STATUS_BENEFICIO: dict[str, tuple[str, str]] = {
    "mantido": ("Mantido", "ok"),
    "alterado": ("Alterado", "aviso"),
    "extinto": ("Extinto", "erro"),
    "substituido": ("Substituído", "info"),
    "em_duvida": ("Em dúvida", "neutro"),
}
LIMITE_TRECHO = 2_000
LIMITE_BASE_LEGAL = 500
MSG_BENEFICIO = "Benefício inexistente no Mapa."
MSG_SUGESTAO = "Sugestão inexistente."
MSG_ARMAZENAMENTO = "Armazenamento de arquivos não configurado (PAINEL_ARQUIVOS_DIR)."

# PRESUMIDO(003-d006-beneficios), PRESUMIDO(003-d011-trecho). Mesmo texto da tela (o registro é idempotente).
PRESUMIDO_BENEFICIOS = "003-d006-beneficios"
PRESUMIDO_TRECHO = "003-d011-trecho"
presumidos.registrar(
    PRESUMIDO_BENEFICIOS,
    "Benefícios da Zona Franca derivados do Perfil Fiscal; nascem 'em dúvida' até a validação do fiscal.",
)
presumidos.registrar(
    PRESUMIDO_TRECHO,
    "Trecho da evidência conferido no texto extraído do item; item sem extração é aceito com a marca 'sem extração'.",
)

_RESPOSTAS_STATUS = {
    404: {"model": esquemas.Erro, "description": "Benefício inexistente"},
    503: {"model": esquemas.Erro, "description": "Armazenamento de arquivos não configurado"},
}
_RESPOSTAS_DECISAO = {
    404: {"model": esquemas.Erro, "description": "Sugestão (ou benefício) inexistente"},
    409: {"model": esquemas.Erro, "description": "A sugestão já foi decidida"},
    503: {"model": esquemas.Erro, "description": "Armazenamento de arquivos não configurado"},
}


def _rotulo(status: str) -> str:
    return STATUS_BENEFICIO.get(status, (status, "neutro"))[0]


def _status_opcoes() -> list[esquemas.OpcaoStatusBeneficio]:
    return [
        esquemas.OpcaoStatusBeneficio(valor=s, rotulo=_rotulo(s), tom=STATUS_BENEFICIO.get(s, (s, "neutro"))[1])  # type: ignore[arg-type]
        for s in mapa.STATUS
    ]


def _presumidos() -> list[esquemas.Presumido]:
    return [
        esquemas.Presumido.model_validate(presumidos.PRESUMIDOS[p]) for p in (PRESUMIDO_BENEFICIOS, PRESUMIDO_TRECHO)
    ]


def _beneficios(vigente: mapa.MapaVigente) -> list[esquemas.BeneficioMapa]:
    return [
        esquemas.BeneficioMapa.model_validate(
            asdict(b)
            | {
                "status_rotulo": _rotulo(b.status),
                "sem_extracao": b.evidencia_verificada == "sem_extracao",
                "href": f"/mapa/beneficios/{b.codigo}",
            }
        )
        for b in vigente.beneficios
    ]


def montar_mapa(ctx: ContextoAcesso, con: psycopg.Connection) -> esquemas.PaginaMapa:
    """O contexto de `rotas.mapa._tela_mapa`, em JSON."""
    vigente = mapa.mapa_vigente(con)
    return esquemas.PaginaMapa(
        revisao=vigente.revisao,
        sha256=vigente.sha256,
        beneficios=_beneficios(vigente),
        sugestoes=[
            esquemas.SugestaoMapa.model_validate(
                {
                    **s,
                    "beneficio_href": f"/mapa/beneficios/{s['beneficio_codigo']}",
                    "status_rotulo": _rotulo(s["status_sugerido"]),
                }
            )
            for s in consultas_web.sugestoes_pendentes(con)
        ],
        pode_alterar=ctx.pode(Permissao.ALTERAR_MAPA),
        status_opcoes=_status_opcoes(),
        presumidos=_presumidos(),
    )


def montar_beneficio(ctx: ContextoAcesso, con: psycopg.Connection, codigo: str) -> esquemas.DetalheBeneficio:
    """O contexto de `rotas.mapa._tela_beneficio`, em JSON."""
    beneficios = _beneficios(mapa.mapa_vigente(con))
    beneficio = next((b for b in beneficios if b.codigo == codigo), None)
    if beneficio is None:
        raise HTTPException(404, MSG_BENEFICIO)
    return esquemas.DetalheBeneficio(
        beneficio=beneficio,
        historico=[esquemas.VersaoHistorico.model_validate(v) for v in consultas_web.historico_beneficio(con, codigo)],
        itens_oficiais=[esquemas.ItemOficial.model_validate(i) for i in consultas_web.itens_oficiais_recentes(con)],
        substitutos=[esquemas.OpcaoBeneficio(codigo=b.codigo, nome=b.nome) for b in beneficios if b.codigo != codigo],
        status_opcoes=_status_opcoes(),
        pode_alterar=ctx.pode(Permissao.ALTERAR_MAPA),
        limites=esquemas.LimitesBeneficio(
            evidencia_trecho=LIMITE_TRECHO, base_legal=LIMITE_BASE_LEGAL, justificativa=LIMITE_JUSTIFICATIVA
        ),
        presumidos=_presumidos(),
    )


@roteador.get("/mapa", response_model=esquemas.PaginaMapa)
def ver(
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> esquemas.PaginaMapa:
    return montar_mapa(ctx, con)


@roteador.get(
    "/mapa/beneficios/{codigo}", response_model=esquemas.DetalheBeneficio, responses={404: {"model": esquemas.Erro}}
)
def beneficio(
    codigo: str,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> esquemas.DetalheBeneficio:
    return montar_beneficio(ctx, con, codigo)


# ---- validação do corpo (as mesmas regras e mensagens do formulário da tela) ----------------------------


def campos_do_mapa(erro: mapa.MapaInvalido) -> dict[str, str]:
    """Leva a mensagem do serviço ao campo mais provável (sem campo → `geral`). Cópia de `rotas.mapa._erros_mapa`."""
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


def _texto(valor: str | None) -> str | None:
    """Sem espaços nas pontas; vazio vira None (como `_formulario.texto`)."""
    return (valor.strip() or None) if valor is not None else None


def _justificativa(valor: str, campos: dict[str, str]) -> str:
    valor = valor.strip()
    if not valor:
        campos["justificativa"] = "Informe a justificativa (obrigatória)."
    elif len(valor) > LIMITE_JUSTIFICATIVA:
        campos["justificativa"] = f"A justificativa tem {len(valor)} caracteres; o limite é {LIMITE_JUSTIFICATIVA}."
    return valor


def _evidencia(item: str | None, trecho: str | None, campos: dict[str, str]) -> tuple[UUID | None, str | None]:
    bruto = _texto(item)
    item_id = None
    if bruto:
        try:
            item_id = UUID(bruto)
        except ValueError:
            campos["evidencia_item_id"] = "Item da evidência inválido; escolha um item oficial da lista."
    return item_id, _texto(trecho)


def _substituto(valor: str | None, campos: dict[str, str], codigos: set[str]) -> str | None:
    valor = _texto(valor)
    if valor is not None and valor not in codigos:
        campos["substituido_por"] = "Benefício substituto inexistente no Mapa."
    return valor


def _armazenamento(request: Request):
    arm = request.app.state.armazenamento
    if arm is None:
        raise HTTPException(503, MSG_ARMAZENAMENTO)
    return arm


# ---- escrita -------------------------------------------------------------------------------------------


@roteador.post(
    "/mapa/beneficios/{codigo}/status", response_model=esquemas.ResultadoBeneficio, responses=_RESPOSTAS_STATUS
)
def mudar_status(
    request: Request,
    codigo: str,
    corpo: Annotated[esquemas.MudarStatusBeneficio, Body()],
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.ALTERAR_MAPA))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> esquemas.ResultadoBeneficio:
    codigos = set(mapa.mapa_vigente(con).codigos)
    if codigo not in codigos:
        raise HTTPException(404, MSG_BENEFICIO)
    campos: dict[str, str] = {}
    status = _texto(corpo.status)
    if status not in mapa.STATUS:
        campos["status"] = "Escolha um status da lista."
    item_id, trecho = _evidencia(corpo.evidencia_item_id, corpo.evidencia_trecho, campos)
    base_legal = _texto(corpo.base_legal)
    substituido_por = _substituto(corpo.substituido_por, campos, codigos)
    justificativa = _justificativa(corpo.justificativa, campos)
    if campos:
        raise ErroValidacao(campos)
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
        raise ErroValidacao({"justificativa": str(erro)}) from None
    except mapa.MapaInvalido as erro:
        raise ErroValidacao(campos_do_mapa(erro)) from None
    except mapa.BeneficioInexistente as erro:
        raise HTTPException(404, str(erro)) from None
    except AcessoNegado:
        raise HTTPException(403, MENSAGEM_PERFIL) from None
    return esquemas.ResultadoBeneficio(
        mensagem=mensagens_003.STATUS_ALTERADO, beneficio=montar_beneficio(ctx, con, codigo)
    )


@roteador.post(
    "/mapa/sugestoes/{sugestao_id}/decisao", response_model=esquemas.ResultadoMapa, responses=_RESPOSTAS_DECISAO
)
def decidir_sugestao(
    request: Request,
    sugestao_id: str,
    corpo: Annotated[esquemas.DecidirSugestao, Body()],
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.ALTERAR_MAPA))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> esquemas.ResultadoMapa:
    try:
        sid = UUID(sugestao_id)
    except ValueError:
        raise HTTPException(404, MSG_SUGESTAO) from None
    codigos = set(mapa.mapa_vigente(con).codigos)
    campos: dict[str, str] = {}
    decisao = _texto(corpo.decisao)
    if decisao not in ("aceitar", "recusar"):
        campos["decisao"] = "Escolha aceitar ou recusar a sugestão."
    item_id, trecho = _evidencia(corpo.evidencia_item_id, corpo.evidencia_trecho, campos)
    substituido_por = _substituto(corpo.substituido_por, campos, codigos)
    justificativa = _justificativa(corpo.justificativa, campos)
    if campos:
        raise ErroValidacao(campos)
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
        raise ErroValidacao({"justificativa": str(erro)}) from None
    except mapa.SugestaoJaDecidida as erro:
        raise HTTPException(409, str(erro)) from None
    except mapa.MapaInvalido as erro:
        raise ErroValidacao(campos_do_mapa(erro)) from None
    except (mapa.SugestaoInexistente, mapa.BeneficioInexistente) as erro:
        raise HTTPException(404, str(erro)) from None
    except AcessoNegado:
        raise HTTPException(403, MENSAGEM_PERFIL) from None
    mensagem = mensagens_003.SUGESTAO_ACEITA if decisao == "aceitar" else mensagens_003.SUGESTAO_RECUSADA
    return esquemas.ResultadoMapa(mensagem=mensagem, mapa=montar_mapa(ctx, con))
