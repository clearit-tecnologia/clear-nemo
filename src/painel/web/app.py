"""Fábrica da aplicação web (FastAPI). Um processo uvicorn, 1 worker; rotas `def` no pool de threads."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from painel.acesso.limite import LimiteTentativas
from painel.acesso.provedores import ProvedorLogin, criar_provedor
from painel.nucleo.tempo import Relogio, RelogioSistema
from painel.web import erros
from painel.web.cabecalhos import CabecalhosSeguranca
from painel.web.config import ConfigWeb
from painel.web.render import DIR_TEMPLATES, PREFIXO_ESTATICO, criar_templates
from painel.web.rotas import acesso, areas, saude

DIR_ESTATICO = Path(__file__).parent / "estatico"


def criar_app(
    cfg: ConfigWeb,
    relogio: Relogio | None = None,
    *,
    provedor: ProvedorLogin | None = None,
    dir_templates: Path = DIR_TEMPLATES,
) -> FastAPI:
    """Configuração inválida (provedor, contas de teste) levanta `ConfiguracaoInvalida` aqui: não sobe."""
    app = FastAPI(title="Painel Tributário", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.cfg = cfg
    app.state.relogio = relogio or RelogioSistema()
    app.state.provedor = provedor or criar_provedor(cfg)
    app.state.limite = LimiteTentativas(app.state.relogio)
    app.state.inatividade = timedelta(minutes=cfg.sessao_inatividade_min)
    app.state.maxima = timedelta(hours=cfg.sessao_maxima_h)
    app.state.templates = criar_templates(dir_templates)

    app.add_middleware(CabecalhosSeguranca, https=cfg.https, prefixo_estatico=PREFIXO_ESTATICO + "/")
    erros.instalar(app)

    app.mount(PREFIXO_ESTATICO, StaticFiles(directory=DIR_ESTATICO, check_dir=False), name="estatico")
    app.include_router(saude.roteador)
    app.include_router(acesso.roteador)
    app.include_router(areas.criar_roteador())
    return app
