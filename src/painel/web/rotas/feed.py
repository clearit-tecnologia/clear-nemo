"""Telas do filtro de relevância (spec 004 §5.4; CA004-09, 10, 16, 18, 19 e 21): feed, Descartados e detalhe do
item, com reclassificação e confirmação de descarte.

A ordem do feed é a das regras (`relevancia.consultas`); a Sugestão da IA é só recomendação (D004-13). Decidir
exige `RECLASSIFICAR` no servidor (`exige`), além de esconder os botões no template. A decisão é gravada pelo
serviço da 004, com auditoria na mesma transação.
"""

from __future__ import annotations

from typing import Annotated, Any
from urllib.parse import urlencode
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from starlette.datastructures import FormData

from painel.acesso.autorizacao import exige
from painel.acesso.contexto import ContextoAcesso
from painel.acesso.perfis import Permissao
from painel.dashboard import origem
from painel.nucleo import tempo
from painel.relevancia import config as rconfig
from painel.relevancia import consultas, persistencia, servico
from painel.relevancia.config import PRESUMIDO_365
from painel.relevancia.tipos import NIVEIS
from painel.web import presumidos
from painel.web.banco import conexao
from painel.web.componentes import CampoFiltro, Pagina
from painel.web.render import renderizar
from painel.web.rotas import _formulario as f

roteador = APIRouter()

ABAS_TELA = ("governo", "mercado")
ROTULOS_RELEVANCIA = (("alta", "Alta"), ("media", "Média"), ("baixa", "Baixa"))
ROTULOS_EFEITO = (
    ("positivo", "Positivo"),
    ("negativo", "Negativo"),
    ("misto", "Misto"),
    ("neutro", "Neutro"),
    ("a_avaliar", "A avaliar"),
)
JUSTIFICATIVA_MIN, JUSTIFICATIVA_MAX = 10, 1000
LIMITE_VOLTAR = 300

_CFG = rconfig.carregar()  # falha alta na subida se o arquivo estiver inválido (Princípio 5)
# PRESUMIDO(fis-d004-12): faixa de 31 a 365 dias só sobe para média com alteração estrutural
presumidos.registrar(PRESUMIDO_365, _CFG.presumidos[PRESUMIDO_365])


def _cfg() -> rconfig.ConfigRelevancia:
    return _CFG


def caminho_seguro(valor: str | None, padrao: str) -> str:
    """`voltar_para` só como caminho relativo do próprio painel (sem esquema, host nem `//`): evita redireção
    aberta."""
    if not valor or len(valor) > LIMITE_VOLTAR or not valor.startswith("/") or valor.startswith("//"):
        return padrao
    if "\\" in valor or any(ord(c) < 32 for c in valor) or ":" in valor.split("?", 1)[0]:
        return padrao
    return valor


def _item_id(item_id: str) -> str:
    try:
        return str(UUID(item_id))
    except ValueError:
        raise HTTPException(404, "Item inexistente.") from None


def _pagina(valor: str | None) -> int:
    return int(valor) if valor and valor.isdigit() and 0 < len(valor) <= 6 and int(valor) >= 1 else 1


def _temas(con: psycopg.Connection) -> tuple[tuple[str, str], ...]:
    from painel.referencia.perfil import LeitorPerfil, PerfilAusente

    try:
        p = LeitorPerfil().vigente(con)
    except PerfilAusente:
        return ()
    return tuple((c, t.nome) for c, t in p.temas.items())


def _url(base: str, **params: Any) -> str:
    validos = {k: v for k, v in params.items() if v not in (None, "")}
    return base + (f"?{urlencode(validos)}" if validos else "")


def _paginacao(base: str, p: consultas.Paginacao, **params: Any) -> Pagina | None:
    proxima = _url(base, **params, pagina=p.pagina + 1) if p.tem_proxima else None
    primeira = _url(base, **params) if p.pagina > 1 else None
    return Pagina(proxima, primeira) if (proxima or primeira) else None


# ---- leitura -----------------------------------------------------------------------------------------


@roteador.get("/feed", response_class=HTMLResponse, include_in_schema=False)
def feed(
    request: Request,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> Response:
    q = request.query_params
    aba = q.get("aba") if q.get("aba") in ABAS_TELA else "governo"
    temas = _temas(con)
    tema = q.get("tema") if q.get("tema") in {c for c, _ in temas} else None
    # Filtros da spec 008 (D008-13, CA008-14, CA008-22): valor fora das opções é ignorado, como o tema.
    fontes = tuple(consultas.fontes_do_feed(con, aba))
    fonte = q.get("fonte") if q.get("fonte") in {c for c, _ in fontes} else None
    relevancia = q.get("relevancia") if q.get("relevancia") in consultas.NIVEIS_FILTRO else None
    efeito = q.get("efeito") if aba == "governo" and q.get("efeito") in consultas.EFEITOS else None
    r = consultas.feed(
        con, aba, tema, _pagina(q.get("pagina")), cfg=_cfg(), fonte=fonte, relevancia=relevancia, efeito=efeito
    )
    filtros = [
        CampoFiltro("tema", "Tema do Perfil Fiscal", "selecao", temas),
        CampoFiltro("fonte", "Fonte", "selecao", fontes),
        CampoFiltro("relevancia", "Relevância", "selecao", ROTULOS_RELEVANCIA),
    ]
    if aba == "governo":  # efeito só no Feed Governo (Princípio 1)
        filtros.append(CampoFiltro("efeito", "Efeito (diagnóstico aprovado)", "selecao", ROTULOS_EFEITO))
    valores = {"tema": tema or "", "fonte": fonte or "", "relevancia": relevancia or "", "efeito": efeito or ""}
    return renderizar(
        request,
        "feed/index.html",
        {
            "aba": aba,
            "principais": r.principais,
            "baixa": r.baixa,
            "contagens": r.contagens,
            "filtros": filtros,
            "valores": valores,
            "paginacao": _paginacao(
                "/feed", r.paginacao, aba=aba, tema=tema, fonte=fonte, relevancia=relevancia, efeito=efeito
            ),
            "pode_reclassificar": ctx.pode(Permissao.RECLASSIFICAR),
        },
    )


def _tela_descartados(
    request: Request, ctx: ContextoAcesso, con: psycopg.Connection, pagina: int, **extra: Any
) -> Response:
    r = consultas.descartados(con, pagina, cfg=_cfg())
    status = extra.pop("status", 200)
    return renderizar(
        request,
        "relevancia/descartados.html",
        {
            "sinalizados": r.sinalizados,
            "descartados": r.descartados,
            "paginacao": _paginacao("/relevancia/descartados", r.paginacao),
            "pode_reclassificar": ctx.pode(Permissao.RECLASSIFICAR),
        }
        | extra,
        status=status,
    )


@roteador.get("/relevancia/descartados", response_class=HTMLResponse, include_in_schema=False)
def descartados(
    request: Request,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> Response:
    return _tela_descartados(request, ctx, con, _pagina(request.query_params.get("pagina")))


def _tela_item(request: Request, ctx: ContextoAcesso, con: psycopg.Connection, item_id: str, **extra: Any) -> Response:
    d = consultas.detalhe_item(con, item_id, cfg=_cfg())
    if d is None:
        raise HTTPException(404, "Item inexistente ou ainda sem avaliação de relevância.")
    status = extra.pop("status", 200)
    return renderizar(
        request,
        "feed/item.html",
        {
            "titulo": d.item.titulo,
            "item": d.item,
            "avaliacao": d.avaliacao,
            "motivos": d.motivos,
            "trechos_ia": d.trechos_ia,
            "classificacao": d.classificacao,
            "historico": d.historico,
            "sinalizacao": d.sinalizacao,
            "sugestao_ia": d.sugestao_ia,
            "pode_reclassificar": ctx.pode(Permissao.RECLASSIFICAR),
            "origem_item": origem.origem(con, item_id),  # 008-T07: versões, hash, captura e diagnóstico (CA008-08)
        }
        | extra,
        status=status,
    )


@roteador.get("/itens/{item_id}", response_class=HTMLResponse, include_in_schema=False)
def item(
    request: Request,
    item_id: str,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.VER))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
) -> Response:
    return _tela_item(request, ctx, con, _item_id(item_id))


# ---- decisões ----------------------------------------------------------------------------------------


def _justificativa(form, erros: dict[str, str]) -> str:
    valor = f.justificativa(form, erros)
    if valor and len(valor) < JUSTIFICATIVA_MIN:
        erros["justificativa"] = f"A justificativa precisa de pelo menos {JUSTIFICATIVA_MIN} caracteres."
    elif len(valor) > JUSTIFICATIVA_MAX:
        erros["justificativa"] = f"A justificativa tem {len(valor)} caracteres; o limite é {JUSTIFICATIVA_MAX}."
    return valor


def _redirecionar(voltar: str, msg: str) -> RedirectResponse:
    """303 depois do POST; `msg` é um código de `render.MENSAGENS` (o `voltar_para` pode já ter query)."""
    return RedirectResponse(voltar + ("&" if "?" in voltar else "?") + urlencode({"msg": msg}), status_code=303)


def _reexibir(request, ctx, con, item_id: str, voltar: str, form, erros, formulario: str, status: int) -> Response:
    extra = {
        "erros": erros,
        "erros_item_id": item_id,
        "erros_form": formulario,
        "valores_form": f.valores_form(form),
        "voltar_para": voltar,
        "status": status,
    }
    if voltar.split("?", 1)[0] == "/relevancia/descartados":
        return _tela_descartados(request, ctx, con, 1, **extra)
    return _tela_item(request, ctx, con, item_id, **extra)


@roteador.post("/relevancia/itens/{item_id}/reclassificar", include_in_schema=False)
def reclassificar(
    request: Request,
    item_id: str,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.RECLASSIFICAR))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
    form: Annotated[FormData, Depends(f.formulario)],
) -> Response:
    item_id = _item_id(item_id)
    voltar = caminho_seguro(form.get("voltar_para") if isinstance(form.get("voltar_para"), str) else None,
                            f"/itens/{item_id}")  # fmt: skip
    erros: dict[str, str] = {}
    relevancia = f.texto(form, "relevancia", erros, maximo=20)
    if relevancia not in NIVEIS:
        erros["relevancia"] = "Escolha a nova relevância."
    numero = f.texto(form, "numero_base", erros, maximo=9)
    if not (numero and numero.isdigit()):
        erros["numero_base"] = "A versão da avaliação não veio no formulário; recarregue a página."
    justificativa = _justificativa(form, erros)
    if not erros:
        try:
            servico.reclassificar(con, ctx, item_id, int(numero), relevancia, justificativa,
                                  hoje=tempo.hoje_local(request.app.state.relogio), cfg=_cfg())  # fmt: skip
            return _redirecionar(voltar, "reclassificado")
        except persistencia.ConflitoDeVersao as erro:
            return _reexibir(request, ctx, con, item_id, voltar, form, {"numero_base": str(erro)}, "reclassificar", 409)
        except servico.DecisaoInvalida as erro:
            erros["geral"] = str(erro)
    return _reexibir(request, ctx, con, item_id, voltar, form, erros, "reclassificar", 422)


@roteador.post("/relevancia/itens/{item_id}/confirmar-descarte", include_in_schema=False)
def confirmar_descarte(
    request: Request,
    item_id: str,
    ctx: Annotated[ContextoAcesso, Depends(exige(Permissao.RECLASSIFICAR))],
    con: Annotated[psycopg.Connection, Depends(conexao)],
    form: Annotated[FormData, Depends(f.formulario)],
) -> Response:
    item_id = _item_id(item_id)
    voltar = caminho_seguro(form.get("voltar_para") if isinstance(form.get("voltar_para"), str) else None,
                            "/relevancia/descartados")  # fmt: skip
    erros: dict[str, str] = {}
    avaliacao_id = f.texto(form, "avaliacao_id", erros, maximo=40)
    try:
        avaliacao_id = str(UUID(avaliacao_id or ""))
    except ValueError:
        erros["avaliacao_id"] = "A avaliação não veio no formulário; recarregue a página."
    justificativa = _justificativa(form, erros)
    if not erros:
        try:
            servico.confirmar_descarte(con, ctx, item_id, avaliacao_id, justificativa)
            return _redirecionar(voltar, "descarte_confirmado")
        except persistencia.ConflitoDeVersao as erro:
            return _reexibir(request, ctx, con, item_id, voltar, form, {"avaliacao_id": str(erro)}, "confirmar", 409)
        except servico.DecisaoInvalida as erro:
            erros["geral"] = str(erro)
    return _reexibir(request, ctx, con, item_id, voltar, form, erros, "confirmar", 422)
