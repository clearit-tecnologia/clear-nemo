"""Renderização dos templates com o contexto comum a todas as telas.

Variáveis entregues sempre: `request`, `ctx`, `csrf_token`, `nav`, `area_ativa`, `titulo`, `atualizacao`,
`mensagens`, `tema`, `ambiente`, `rotulo_ambiente` e `presumidos`. O `contexto` da rota pode sobrescrevê-las.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import jinja2
from fastapi import Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from painel.acesso.perfis import Permissao
from painel.nucleo import tempo
from painel.web.componentes import Mensagem
from painel.web.navegacao import AREAS_POR_CODIGO, area_do_caminho, itens_para
from painel.web.presumidos import PRESUMIDOS

DIR_TEMPLATES = Path(__file__).parent / "templates"
PREFIXO_ESTATICO = "/estatico"
COOKIE_TEMA = "painel_tema"
TITULO_PADRAO = "Painel Tributário"

# `?msg=<codigo>` só escolhe uma destas; texto livre da URL nunca vai para a tela.
MENSAGENS: dict[str, Mensagem] = {
    "saiu": Mensagem("info", "Você saiu do painel."),
    "sessao_expirada": Mensagem("aviso", "Sua sessão expirou. Entre novamente para continuar."),
    "salvo": Mensagem("sucesso", "Alterações salvas."),
    "nova_versao": Mensagem("sucesso", "Nova versão registrada; a anterior continua no histórico."),
    "status_alterado": Mensagem("sucesso", "Status do benefício alterado; a revisão do Mapa foi atualizada."),
    "sugestao_aceita": Mensagem("sucesso", "Sugestão aceita; o status do benefício foi alterado."),
    "sugestao_recusada": Mensagem("info", "Sugestão recusada; o status do benefício não mudou."),
    "carga_recebida": Mensagem("sucesso", "Carga recebida como proposta; ela só passa a valer depois de aprovada."),
    "carga_rejeitada": Mensagem("erro", "Carga rejeitada na validação; corrija o arquivo e envie de novo."),
    "carga_aprovada": Mensagem("sucesso", "Carga aprovada; a tabela vigente foi atualizada."),
    "carga_recusada": Mensagem("info", "Carga recusada; a tabela vigente não mudou."),
    "reclassificado": Mensagem("sucesso", "Relevância reclassificada; a avaliação anterior continua no histórico."),
    "descarte_confirmado": Mensagem("sucesso", "Descarte confirmado; não volta a ser sinalizado para esta data."),
    # 006: revisão e plano de ação
    "diagnostico_aprovado": Mensagem("sucesso", "Diagnóstico aprovado. Agora gere o plano de ação."),
    "diagnostico_ajustado": Mensagem("sucesso", "Ajuste salvo como nova versão; a versão da IA continua no histórico."),
    "diagnostico_descartado": Mensagem("info", "Diagnóstico descartado; ele continua no histórico do item."),
    "acoes_criadas": Mensagem("sucesso", "Plano de ação criado."),
    "acao_iniciada": Mensagem("sucesso", "Ação em andamento."),
    "acao_concluida": Mensagem("sucesso", "Ação concluída."),
    "acao_cancelada": Mensagem("info", "Ação cancelada; o motivo fica no histórico."),
    "evidencia_anexada": Mensagem("sucesso", "Evidência anexada."),
    # 009: alertas
    "alerta_nao_lido": Mensagem("info", "Alerta marcado como não lido."),
    "alertas_lidos": Mensagem("sucesso", "Alertas marcados como lidos."),
}

ROTULOS_AMBIENTE: dict[str, str | None] = {
    "dev": "Ambiente de desenvolvimento · dados fictícios",
    "demo": "Ambiente de demonstração · dados fictícios",
    "homologacao": "Ambiente de homologação",
    "producao": None,
}


# ---- filtros e globais Jinja ---------------------------------------------------------------------------
def _data_hora(valor: datetime | None) -> str:
    return tempo.formatar(valor)


def _data(valor: date | datetime | None) -> str:
    if isinstance(valor, datetime):
        return tempo.formatar_data(tempo.hoje_local_de(valor))
    return tempo.formatar_data(valor)


def _numero_br(valor: int | float | Decimal | None, casas: int | None = None) -> str:
    """`1234567.5` → `1.234.567,5`; com `casas`, arredonda. None → travessão."""
    if valor is None:
        return "—"
    try:
        numero = Decimal(str(valor))
    except InvalidOperation:
        return str(valor)
    if casas is not None:
        texto = f"{numero:,.{casas}f}"
    elif numero == numero.to_integral_value():
        texto = f"{numero:,.0f}"
    else:
        texto = f"{numero.normalize():,f}"
    return texto.replace(",", "_").replace(".", ",").replace("_", ".")


def _cnpj(valor: str | None) -> str:
    """14 caracteres (numérico ou alfanumérico) → `00.000.000/0000-00`; outro formato volta como veio."""
    if not valor:
        return "—"
    limpo = "".join(c for c in str(valor) if c.isalnum()).upper()
    if len(limpo) != 14:
        return str(valor)
    return f"{limpo[:2]}.{limpo[2:5]}.{limpo[5:8]}/{limpo[8:12]}-{limpo[12:]}"


@jinja2.pass_context
def _pode(contexto: jinja2.runtime.Context, permissao: Permissao) -> bool:
    """Só para esconder botões; a checagem que vale é a do servidor (`exige`)."""
    ctx = contexto.get("ctx")
    return ctx is not None and ctx.pode(permissao)


def _url_estatico(caminho: str) -> str:
    return f"{PREFIXO_ESTATICO}/{caminho.lstrip('/')}"


def criar_templates(diretorio: Path = DIR_TEMPLATES) -> Jinja2Templates:
    ambiente = jinja2.Environment(
        loader=jinja2.FileSystemLoader(str(diretorio)),
        autoescape=True,
        trim_blocks=False,
        auto_reload=False,
    )
    ambiente.filters.update(data_hora=_data_hora, data=_data, numero_br=_numero_br, cnpj=_cnpj)
    ambiente.globals.update(pode=_pode, Permissao=Permissao, url_estatico=_url_estatico)
    return Jinja2Templates(env=ambiente)


# ---- contexto comum -----------------------------------------------------------------------------------
def _atualizacao(con) -> dict[str, Any]:
    linha = con.execute(
        "SELECT atualizado_em, ha_fonte_com_falha, fontes_com_falha FROM coleta.ultima_atualizacao"
    ).fetchone()
    return dict(linha) if linha else {"atualizado_em": None, "ha_fonte_com_falha": False, "fontes_com_falha": 0}


def _mensagens(request: Request) -> list[Mensagem]:
    codigos = dict.fromkeys(request.query_params.getlist("msg"))  # sem repetição, na ordem
    return [MENSAGENS[c] for c in codigos if c in MENSAGENS]


def contexto_comum(request: Request, *, consultar_banco: bool = True) -> dict[str, Any]:
    cfg = request.app.state.cfg
    ctx = getattr(request.state, "ctx", None)
    con = getattr(request.state, "con", None)
    area = area_do_caminho(request.url.path)
    tema = request.cookies.get(COOKIE_TEMA)
    return {
        "ctx": ctx,
        "csrf_token": ctx.csrf_token if ctx is not None else None,
        "nav": itens_para(ctx),
        "area_ativa": area,
        "titulo": AREAS_POR_CODIGO[area].item.rotulo if area else TITULO_PADRAO,
        # Só com sessão: tela anônima (entrada, erro sem sessão) não mostra dado do painel.
        "atualizacao": _atualizacao(con) if (consultar_banco and ctx is not None and con is not None) else None,
        "mensagens": _mensagens(request),
        "tema": tema if tema in ("claro", "escuro") else None,
        "ambiente": cfg.ambiente,
        "rotulo_ambiente": ROTULOS_AMBIENTE.get(cfg.ambiente),
        "presumidos": PRESUMIDOS,
    }


def renderizar(
    request: Request, template: str, contexto: dict[str, Any] | None = None, *, status: int = 200
) -> HTMLResponse:
    return _renderizar(request, template, contexto, status=status)


def _renderizar(
    request: Request,
    template: str,
    contexto: dict[str, Any] | None,
    *,
    status: int,
    consultar_banco: bool = True,
) -> HTMLResponse:
    dados = contexto_comum(request, consultar_banco=consultar_banco)
    dados.update(contexto or {})
    return request.app.state.templates.TemplateResponse(request, template, dados, status_code=status)
