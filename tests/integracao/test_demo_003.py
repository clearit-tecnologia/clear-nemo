"""Semente da demo, etapa 003: item oficial com texto, sugestão pendente e cargas fictícias aprovadas (idempotente)."""

from __future__ import annotations

from datetime import date

from painel.demo import ContextoSemente
from painel.demo.etapa_003 import BENEFICIO_SUGESTAO, FONTE_ITEM, TEXTO_ITEM, semear_003
from painel.nucleo.arquivos import Armazenamento
from painel.nucleo.texto import contem_trecho
from tests.integracao.auxiliares import criar_fonte
from tests.integracao.perfil_aux import conectar, consulta


def _rodar(banco, arm) -> dict:
    with conectar(banco) as con, con.transaction():  # como `painel.demo.semear`: transação única
        return semear_003(ContextoSemente(con=con, hoje=date(2026, 12, 1), ambiente="demo", armazenamento=arm))


def test_semente_003_idempotente(banco, tmp_path):
    arm = Armazenamento(tmp_path / "arquivos")
    with conectar(banco) as con:
        criar_fonte(con, FONTE_ITEM, trilha="zona_franca")
    primeira = _rodar(banco, arm)
    assert primeira["perfil"] == "criado" and primeira["item_oficial"] == "criado"
    assert primeira["sugestao"] == "criada"
    assert primeira["cargas"] == {"clientes_publicos": "criada", "fornecedores": "criada"}
    segunda = _rodar(banco, arm)
    assert segunda["item_oficial"] == "existente" and segunda["sugestao"] == "existente"
    assert segunda["cargas"] == {"clientes_publicos": "existente", "fornecedores": "existente"}

    [sug] = consulta(banco, "SELECT beneficio_codigo, status_sugerido, trecho FROM referencia.sugestao_pendente")
    assert sug["beneficio_codigo"] == BENEFICIO_SUGESTAO and contem_trecho(TEXTO_ITEM, sug["trecho"])
    assert consulta(banco, "SELECT count(*) AS n FROM referencia.cliente_publico_vigente")[0]["n"] == 20
    assert consulta(banco, "SELECT count(*) AS n FROM referencia.fornecedor_vigente")[0]["n"] == 12
    [item] = consulta(banco, "SELECT papel FROM coleta.item")
    assert item["papel"] == "oficial"
