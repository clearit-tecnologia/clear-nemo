"""Contrato OpenAPI da API (`web/contrato/openapi.json`), gerado sob demanda por `painel web exportar-contrato`.

O app da web sobe com `openapi_url=None` (sem `/docs` nem `/openapi.json`); aqui o OpenAPI é montado num app à parte,
só com o roteador da API, sem banco nem configuração.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI

from painel.web.api import criar_roteador

ARQUIVO_PADRAO = Path("web") / "contrato" / "openapi.json"
TITULO = "Nemo — API"
VERSAO = "1"


def gerar() -> dict[str, Any]:
    app = FastAPI(title=TITULO, version=VERSAO, docs_url=None, redoc_url=None)
    app.include_router(criar_roteador())
    return _fluxos_sse(app.openapi())


def _fluxos_sse(contrato: dict[str, Any]) -> dict[str, Any]:
    """Rotas de 200 em `text/event-stream` (chatbot, 007): o FastAPI põe o esquema do `model` em `application/json`;
    aqui ele passa para `text/event-stream`, o único tipo que a rota devolve com sucesso."""
    for operacoes in contrato.get("paths", {}).values():
        for op in operacoes.values():
            conteudo = op.get("responses", {}).get("200", {}).get("content", {})
            if "text/event-stream" in conteudo and "application/json" in conteudo:
                conteudo["text/event-stream"] = conteudo.pop("application/json")
    return contrato


def serializar(contrato: dict[str, Any]) -> str:
    """JSON estável (chaves ordenadas, indentado, UTF-8 legível) para o diff do arquivo versionado."""
    return json.dumps(contrato, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def exportar(destino: Path = ARQUIVO_PADRAO) -> Path:
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(serializar(gerar()), encoding="utf-8")
    return destino
