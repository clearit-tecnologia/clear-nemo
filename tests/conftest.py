"""Configuração comum dos testes.

Integração: PostgreSQL 16 + pgvector real. Cada teste usa um banco clonado de um template já
migrado (`CREATE DATABASE … TEMPLATE`), porque os gatilhos de imutabilidade impedem limpar com DELETE.
Banco: `PAINEL_TESTE_BANCO_URL` (administrador). Padrão: `scripts/pg-local.sh iniciar`.
"""

from __future__ import annotations

import os
import uuid
from dataclasses import dataclass
from pathlib import Path

import psycopg
import pytest
from psycopg.conninfo import conninfo_to_dict, make_conninfo

RAIZ = Path(__file__).resolve().parent.parent
MIGRACOES = RAIZ / "migracoes"
# Padrão: PostgreSQL de scripts/pg-local.sh, só por socket Unix no diretório de dados (0700).
_SOCKET = os.path.expanduser(os.environ.get("PAINEL_PG_DADOS", "~/.cache/painel-tributario/pg"))
URL_ADMIN = os.environ.get(
    "PAINEL_TESTE_BANCO_URL",
    f"postgresql://postgres@/postgres?host={_SOCKET}&port={os.environ.get('PAINEL_PG_PORTA', '54329')}",
)


def url_para(banco: str, usuario: str | None = None) -> str:
    partes = conninfo_to_dict(URL_ADMIN)
    partes["dbname"] = banco
    if usuario:
        partes["user"] = usuario
        partes.pop("password", None)
    return make_conninfo(**partes)


def _admin() -> psycopg.Connection:
    try:
        return psycopg.connect(URL_ADMIN, autocommit=True)
    except psycopg.OperationalError as erro:
        pytest.fail(
            "PostgreSQL de teste indisponível. Rode `scripts/pg-local.sh iniciar` ou "
            f"`docker compose -f compose.teste.yaml up -d` e defina PAINEL_TESTE_BANCO_URL. Erro: {erro}",
            pytrace=False,
        )


@dataclass(frozen=True)
class BancoTeste:
    nome: str
    url_admin: str
    url_app: str


@pytest.fixture(scope="session")
def banco_template() -> str:
    from painel.nucleo import migracoes

    nome = f"painel_tpl_{os.getpid()}"
    with _admin() as con:
        con.execute(f'DROP DATABASE IF EXISTS "{nome}" WITH (FORCE)')
        con.execute(f'CREATE DATABASE "{nome}"')
    migracoes.aplicar(url_para(nome), MIGRACOES)
    yield nome
    with _admin() as con:
        con.execute(f'DROP DATABASE IF EXISTS "{nome}" WITH (FORCE)')


@pytest.fixture
def banco(banco_template) -> BancoTeste:
    nome = f"painel_t_{uuid.uuid4().hex[:12]}"
    with _admin() as con:
        con.execute(f'CREATE DATABASE "{nome}" TEMPLATE "{banco_template}"')
    yield BancoTeste(nome, url_para(nome), url_para(nome, "painel_app"))
    with _admin() as con:
        con.execute(f'DROP DATABASE IF EXISTS "{nome}" WITH (FORCE)')


@pytest.fixture
def servidor():
    from painel.coleta.http import CACHE_ROBOTS
    from tests.servidor_falso import ServidorFalso

    CACHE_ROBOTS.limpar()
    criados: list[ServidorFalso] = []

    def fabrica(host: str = "127.0.0.1") -> ServidorFalso:
        s = ServidorFalso(host)
        criados.append(s)
        return s

    yield fabrica
    for s in criados:
        s.parar()
    CACHE_ROBOTS.limpar()


@pytest.fixture(autouse=True)
def _encerrar_chatbot():
    """Sem threads órfãs entre testes: encerra a fila do chatbot (007) de todo app criado no teste."""
    yield
    from painel.chatbot import atendimento

    for servico in list(atendimento.SERVICOS):
        servico.encerrar(5)


PREFIXOS_IA = ("PAINEL_LLM_", "PAINEL_CHAT_LLM_", "PAINEL_EMBED_")


@pytest.fixture(autouse=True)
def _ambiente_ia_limpo(request, monkeypatch):
    """Nenhuma configuração de IA do shell (chaves, URLs do gateway) vaza para os testes: limpa `PAINEL_LLM_*`,
    `PAINEL_CHAT_LLM_*`, `PAINEL_EMBED_*` e `OPENAI_API_KEY`. Os testes `llm_real` usam o ambiente de propósito."""
    if request.node.get_closest_marker("llm_real") is not None:
        return
    for nome in list(os.environ):
        if nome.startswith(PREFIXOS_IA) or nome == "OPENAI_API_KEY":
            monkeypatch.delenv(nome)
