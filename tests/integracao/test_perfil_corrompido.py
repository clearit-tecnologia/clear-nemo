"""Perfil Fiscal gravado inválido (validação ou SHA-256) falha alto e não adia o trabalho para sempre."""

from __future__ import annotations

import logging
from datetime import UTC, datetime

import psycopg
import pytest
from psycopg.types.json import Jsonb

from painel import cli
from painel.nucleo import banco as nbanco
from painel.nucleo import fila
from painel.nucleo.tempo import RelogioFalso
from painel.referencia import perfil
from tests.integracao.perfil_aux import conectar, consulta, documento_v0, semear

T0 = datetime(2026, 11, 26, 12, tzinfo=UTC)


def _gravar_versao_1(banco, conteudo: dict, sha256: str) -> None:
    """Simula a corrupção: grava direto no banco, sem passar por `perfil.nova_versao`."""
    with psycopg.connect(banco.url_admin) as con:
        con.execute(
            """INSERT INTO referencia.perfil_versao (numero, versao_anterior_id, formato_versao, conteudo,
                 conteudo_sha256, origem, autor, justificativa)
               SELECT 1, id, 1, %s, %s, 'humano', 'teste', 'corrompido de propósito'
               FROM referencia.perfil_versao WHERE numero = 0""",
            (Jsonb(conteudo), sha256),
        )


@pytest.fixture
def sha_errado(banco):
    semear(banco)
    _gravar_versao_1(banco, documento_v0(), "0" * 64)


@pytest.fixture
def formato_invalido(banco):
    semear(banco)
    doc = documento_v0()
    del doc["empresa"]
    _gravar_versao_1(banco, doc, "0" * 64)


def test_sha256_que_nao_confere_e_perfil_corrompido(banco, sha_errado):
    with conectar(banco) as con, pytest.raises(perfil.PerfilCorrompido, match=r"versão 1 .* SHA-256") as erro:
        perfil.LeitorPerfil().vigente(con)
    assert not isinstance(erro.value, perfil.PerfilAusente)


def test_formato_invalido_e_perfil_corrompido(banco, formato_invalido):
    with conectar(banco) as con, pytest.raises(perfil.PerfilCorrompido, match="empresa: campo obrigatório ausente"):
        perfil.LeitorPerfil().vigente(con)
    with conectar(banco) as con, pytest.raises(perfil.PerfilCorrompido):
        perfil.LeitorPerfil().versao(con, 1)
    with conectar(banco) as con:
        assert perfil.LeitorPerfil().versao(con, 0).numero == 0  # a versão íntegra continua legível


def test_trabalhador_com_perfil_corrompido_falha_de_vez_com_log_error(banco, sha_errado, caplog):
    caplog.set_level(logging.WARNING)
    with pytest.raises(fila.FalhaDefinitiva) as erro:
        cli._leitor_perfil(banco.url_app)()
    assert erro.value.causa == "perfil_corrompido"
    assert [r.levelno for r in caplog.records if "corrompido" in r.getMessage()] == [logging.ERROR]


def test_trabalho_com_perfil_corrompido_vai_para_falhou_sem_nova_tentativa(banco, sha_errado):
    registro = {"teste.perfil": fila.Tarefa("teste.perfil", "geral", lambda ctx, t: ctx.servicos["perfil"]())}
    with nbanco.transacao(banco.url_app) as con:
        fila.enfileirar(con, fila="geral", tipo="teste.perfil", chave="p1", payload={}, prioridade=50, agora=T0)
    ctx = fila.ContextoTrabalho(
        url_banco=banco.url_app, relogio=RelogioFalso(T0), servicos={"perfil": cli._leitor_perfil(banco.url_app)}
    )
    fila.executar_um(ctx, "geral", registro=registro)
    [t] = consulta(banco, "SELECT estado, tentativas, ultima_causa FROM nucleo.trabalho WHERE chave = 'p1'")
    assert (t["estado"], t["tentativas"], t["ultima_causa"]) == ("falhou", 1, "perfil_corrompido")


def test_perfil_ausente_continua_adiando(banco):
    with pytest.raises(fila.Adiar) as erro:
        cli._leitor_perfil(banco.url_app)()
    assert erro.value.causa == "perfil_ausente"
