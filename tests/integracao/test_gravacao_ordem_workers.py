"""Fila `ia` com vários workers (`PAINEL_LLM_WORKERS`): resultado atrasado não grava por cima de um mais novo.

Classificação de uma extração mais antiga e avaliação de uma classificação mais antiga são descartadas na gravação
(com log), dentro da trava por item. Na ordem normal (um worker), nada muda: a gravação segue como antes.
"""

import logging
from pathlib import Path

import pytest

from painel import demo
from painel.classificacao import persistencia as cpersistencia
from painel.classificacao.regras import Atributo
from painel.coleta import catalogo
from painel.nucleo import banco as nbanco
from painel.nucleo import tempo
from painel.nucleo.arquivos import Armazenamento
from painel.nucleo.tempo import RelogioSistema
from painel.relevancia import persistencia as rpersistencia
from painel.relevancia.tipos import Motivo

RAIZ = Path(__file__).resolve().parents[2]


@pytest.fixture
def semeado(banco, tmp_path, monkeypatch):
    monkeypatch.chdir(RAIZ)
    monkeypatch.setenv("PAINEL_AMBIENTE", "demo")
    hoje = tempo.hoje_local(RelogioSistema())
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        with con.transaction():
            catalogo.sincronizar(con, RAIZ / "config" / "fontes.yaml", ator="teste", justificativa="carga de teste")
        demo.semear(con, ["004"], hoje, armazenamento=Armazenamento(tmp_path / "arquivos"))
    return banco, hoje


def _classificacao(item_id: str, extracao_id: int) -> cpersistencia.NovaClassificacao:
    return cpersistencia.NovaClassificacao(
        item_id=item_id, tipo=Atributo("tipo", "lei", "titulo_lei"), tipo_detalhe=None, tributos=[], temas=[],
        datas=[], vigencia_estado="nao_identificada", regras_versao="r", extracao_id=extracao_id,
    )  # fmt: skip


def _avaliacao(av: dict, classificacao_id: str, hoje) -> rpersistencia.NovaAvaliacao:
    return rpersistencia.NovaAvaliacao(
        item_id=str(av["item_id"]), titulo="item de teste", papel=av["papel"], natureza="norma",
        linha_de_base=False, origem="regra", gatilho="reavaliacao_diaria", camada="1",
        relevancia_camada=av["relevancia_final"], relevancia_final=av["relevancia_final"],
        motivos=[Motivo("vigencia_365d", "teste_ordem")], classificacao_id=classificacao_id, regras_versao="r",
        data_avaliacao=hoje,
    )  # fmt: skip


def test_resultado_atrasado_nao_grava_por_cima(semeado, caplog):
    banco, hoje = semeado
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        av = con.execute(
            """SELECT a.*, c.extracao_id AS c_extracao, c.numero AS c_numero, c.id::text AS c_id
                 FROM relevancia.vigente a JOIN classificacao.classificacao c ON c.id = a.classificacao_id
                WHERE a.camada <> 'humano' AND c.origem = 'automatica' AND c.extracao_id > 1
                  AND c.numero = (SELECT max(numero) FROM classificacao.classificacao WHERE item_id = a.item_id)
                LIMIT 1"""
        ).fetchone()
        assert av is not None
        item = str(av["item_id"])

        def total(tabela: str) -> int:
            return con.execute(f"SELECT count(*) AS n FROM {tabela} WHERE item_id = %s", (item,)).fetchone()["n"]

        n_class, n_aval = total("classificacao.classificacao"), total("relevancia.avaliacao")
        # 1) classificação de uma extração mais antiga: descartada, devolve a vigente
        with caplog.at_level(logging.WARNING), con.transaction():
            devolvida = cpersistencia.gravar(con, _classificacao(item, av["c_extracao"] - 1))
        assert devolvida == (av["c_id"], av["c_numero"]) and total("classificacao.classificacao") == n_class
        assert "extração antiga descartada" in caplog.text
        # 2) mesma extração (ordem normal): grava a versão seguinte, como antes
        with con.transaction():
            nova_id, numero = cpersistencia.gravar(con, _classificacao(item, av["c_extracao"]))
        assert numero == av["c_numero"] + 1 and total("classificacao.classificacao") == n_class + 1
        # 3) avaliação da classificação nova: grava; depois, a da antiga chega atrasada e é descartada
        with con.transaction():
            g = rpersistencia.gravar(con, _avaliacao(av, nova_id, hoje))
        assert g.gravou and total("relevancia.avaliacao") == n_aval + 1
        with caplog.at_level(logging.WARNING), con.transaction():
            atrasada = rpersistencia.gravar(con, _avaliacao(av, av["c_id"], hoje))
        assert not atrasada.gravou and not atrasada.publicou and atrasada.numero == g.numero
        assert total("relevancia.avaliacao") == n_aval + 1
        assert "classificação antiga descartada" in caplog.text
