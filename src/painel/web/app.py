"""Fábrica da aplicação web (FastAPI). Um processo uvicorn, 1 worker; rotas `def` no pool de threads.

Chatbot (007): `app.state.chat` (`ServicoChat`: fila em memória, threads de geração, adaptador de IA) é criado aqui,
sem contatar o servidor de IA; o `lifespan` inicia as threads e, no encerramento, cancela o que estiver na fila ou em
geração (com registro) e espera as threads terminarem. Sem `lifespan` (testes), as threads sobem sob demanda.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path

import anyio
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from painel.acesso.limite import LimiteRecusasCsrf, LimiteTentativas
from painel.acesso.provedores import ProvedorLogin, criar_provedor
from painel.nucleo.arquivos import Armazenamento
from painel.nucleo.tempo import Relogio, RelogioSistema
from painel.referencia.fontes import FonteReferencia, criar_fonte
from painel.web import api, erros
from painel.web.api import chat as api_chat
from painel.web.cabecalhos import CabecalhosSeguranca
from painel.web.config import ConfigWeb
from painel.web.limite_corpo import LimiteCorpo
from painel.web.render import DIR_TEMPLATES, PREFIXO_ESTATICO, criar_templates
from painel.web.rotas import acesso, areas, diagnostico, feed, mapa, perfil, referencias, saude
from painel.web.rotas import acoes as rotas_acoes
from painel.web.rotas import alertas as rotas_alertas
from painel.web.rotas import app_react as rotas_app_react
from painel.web.rotas import chat as rotas_chat
from painel.web.rotas import dashboard as rotas_dashboard
from painel.web.rotas import original as rotas_original
from painel.web.rotas import revisao as rotas_revisao

DIR_ESTATICO = Path(__file__).parent / "estatico"
DIR_APP_REACT = DIR_ESTATICO / "app"  # build do Vite (`web/`): `index.html` + `assets/` com hash


def criar_app(
    cfg: ConfigWeb,
    relogio: Relogio | None = None,
    *,
    provedor: ProvedorLogin | None = None,
    dir_templates: Path = DIR_TEMPLATES,
    armazenamento: Armazenamento | None = None,
    fonte: FonteReferencia | None = None,
    dir_app_react: Path = DIR_APP_REACT,
) -> FastAPI:
    """Configuração inválida (provedor, contas de teste, fonte de referência) levanta `ConfiguracaoInvalida`
    aqui: não sobe. Sem `PAINEL_ARQUIVOS_DIR`, as telas que gravam arquivo (carga, evidência) respondem 503."""
    app = FastAPI(title="Nemo", docs_url=None, redoc_url=None, openapi_url=None, lifespan=_ciclo_de_vida)
    app.state.cfg = cfg
    app.state.relogio = relogio or RelogioSistema()
    app.state.provedor = provedor or criar_provedor(cfg)
    app.state.limite = LimiteTentativas(app.state.relogio)
    app.state.recusas_csrf = LimiteRecusasCsrf(app.state.relogio)
    app.state.inatividade = timedelta(minutes=cfg.sessao_inatividade_min)
    app.state.maxima = timedelta(hours=cfg.sessao_maxima_h)
    app.state.templates = criar_templates(dir_templates)
    app.state.armazenamento = armazenamento or _armazenamento_do_ambiente()
    app.state.fonte = fonte or criar_fonte(ambiente=cfg.ambiente)
    app.state.dir_app_react = dir_app_react
    app.state.chat = api_chat.criar_servico(
        cfg.ambiente, cfg.banco_url.get_secret_value(), app.state.relogio, app.state.armazenamento
    )

    app.add_middleware(LimiteCorpo)  # 64 KB; cargas e evidências têm limite próprio na rota
    app.add_middleware(CabecalhosSeguranca, https=cfg.https, prefixo_estatico=PREFIXO_ESTATICO + "/")  # externo
    erros.instalar(app)

    app.mount(PREFIXO_ESTATICO, StaticFiles(directory=DIR_ESTATICO, check_dir=False), name="estatico")
    app.include_router(saude.roteador)
    app.include_router(api.criar_roteador())  # `/api/*` (JSON para a SPA em `/app`)
    app.include_router(acesso.roteador)
    app.include_router(perfil.roteador)
    app.include_router(mapa.roteador)
    app.include_router(referencias.roteador)
    app.include_router(rotas_original.roteador)  # 008: original arquivado do item (antes de `feed`)
    app.include_router(feed.roteador)
    app.include_router(diagnostico.roteador)
    app.include_router(rotas_dashboard.roteador)  # 008: antes do roteador de áreas
    app.include_router(rotas_revisao.roteador)  # 006: depois de `diagnostico` (`/revisao/diagnosticos/{id}`)
    app.include_router(rotas_acoes.roteador)  # 006
    app.include_router(rotas_chat.roteador)  # 007: `/chat` só redireciona para o React (ADR-100)
    app.include_router(rotas_alertas.roteador)  # 009: antes do roteador de áreas
    app.include_router(rotas_app_react.roteador)  # SPA em `/app`: antes do roteador de áreas
    app.include_router(areas.criar_roteador())
    return app


@asynccontextmanager
async def _ciclo_de_vida(app: FastAPI) -> AsyncIterator[None]:
    app.state.chat.iniciar()
    try:
        yield
    finally:
        with anyio.CancelScope(shield=True):
            await anyio.to_thread.run_sync(app.state.chat.encerrar)


def _armazenamento_do_ambiente() -> Armazenamento | None:
    raiz = os.environ.get("PAINEL_ARQUIVOS_DIR", "").strip()
    return Armazenamento(Path(raiz)) if raiz else None
