"""Auxiliares para testes de coletores contra o servidor falso."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from painel.coleta import executor
from painel.coleta.parametros import PARAMETROS_POR_TIPO
from painel.nucleo import banco as nbanco
from painel.nucleo.arquivos import Armazenamento
from painel.nucleo.tempo import RelogioFalso
from tests.integracao.auxiliares import criar_fonte

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"
CONTATO = "contato@exemplo.com.br"


def fixture(caminho: str) -> bytes:
    return (FIXTURES / caminho).read_bytes()


def fonte(
    banco, codigo: str, tipo: str, url: str, *, papel: str = "oficial", parametros: dict | None = None, **kw
) -> None:
    efetivos = PARAMETROS_POR_TIPO[tipo].model_validate(parametros or {}).model_dump(mode="json")
    with nbanco.transacao(banco.url_app) as con:
        criar_fonte(con, codigo, papel=papel, tipo=tipo, url=url, parametros=efetivos, **kw)


def ambiente(banco, tmp_path, *, relogio=None, segredos=None, intervalo_dominio_s: float = 0) -> executor.Ambiente:
    return executor.Ambiente(
        url_banco=banco.url_app,
        armazenamento=Armazenamento(tmp_path / "originais"),
        contato=CONTATO,
        relogio=relogio or RelogioFalso(datetime(2026, 11, 25, 12, tzinfo=UTC)),
        intervalo_dominio_s=intervalo_dominio_s,
        dormir=lambda s: None,
        esperas_s=(0, 0, 0),
        segredos=segredos,
        permitir_rede_local=True,
    )


def consulta(banco, sql: str, *params):
    with nbanco.conectar(banco.url_app) as con:
        return con.execute(sql, params or None).fetchall()
