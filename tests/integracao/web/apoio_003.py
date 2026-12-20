"""Apoio aos testes das telas da 003: app com armazenamento em diretório temporário e consultas."""

from __future__ import annotations

from pathlib import Path

from painel.nucleo.arquivos import Armazenamento
from tests.apoio.web import ClienteWeb, app_de_teste
from tests.integracao.perfil_aux import consulta


def cliente_003(banco, tmp_path: Path, usuario: str | None = "ana") -> ClienteWeb:
    app = app_de_teste(banco.url_app)
    app.state.armazenamento = Armazenamento(tmp_path / "arquivos")
    c = ClienteWeb(app)
    if usuario:
        resposta = c.entrar(usuario)
        assert resposta.status_code == 200, resposta.text
    return c


def negados(banco, ator: str) -> list[dict]:
    return consulta(
        banco,
        "SELECT ator, entidade_id, depois FROM nucleo.auditoria WHERE operacao = 'acesso_negado' AND ator = %s",
        ator,
    )
