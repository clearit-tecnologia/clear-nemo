"""Garantias no banco da 006 (defesa em profundidade): aprovação, conclusão com evidência, terminal, imutabilidade,
cancelamento da RN16 com destaque (D006-14) e a situação do diagnóstico redefinida."""

from __future__ import annotations

from datetime import date, datetime, timedelta

import psycopg
import pytest

from painel.nucleo import banco as nbanco
from painel.revisao import Autor, Conflito, ErroValidacao, acoes, decisao
from tests.integracao.test_revisao_demo import semear_006

pytestmark = pytest.mark.integracao
HOJE = date(2026, 12, 1)
AUTOR = Autor(ator="teste", tipo="sistema", origem="teste")


@pytest.fixture
def semeado(banco, tmp_path, monkeypatch):
    semear_006(banco, tmp_path, monkeypatch, HOJE)
    return banco


def _agora() -> datetime:
    return datetime(2026, 12, 1, 15, 0).astimezone()


def test_acao_sem_aprovacao_e_recusada_pelo_gatilho(semeado):
    with nbanco.conectar(semeado.url_app) as con:
        d = con.execute(
            """SELECT d.id, d.item_id, v.id AS versao_id FROM diagnostico.diagnostico d
                 JOIN diagnostico.diagnostico_versao v ON v.diagnostico_id = d.id
                WHERE NOT EXISTS (SELECT 1 FROM revisao.decisao r WHERE r.diagnostico_id = d.id) LIMIT 1"""
        ).fetchone()
        with pytest.raises(psycopg.errors.NoDataFound, match="aprovado"):
            con.execute(
                """INSERT INTO revisao.acao (diagnostico_id, diagnostico_versao_id, item_id, origem,
                     indice_o_que_fazer, exige_anexo, criada_por) VALUES (%s, %s, %s, 'ia', 0, false, 'x')""",
                (d["id"], d["versao_id"], d["item_id"]),
            )


def test_concluir_sem_evidencia_e_depois_de_terminal(semeado):
    with nbanco.conectar(semeado.url_app) as con:
        a = con.execute(
            "SELECT * FROM revisao.acao_vigente WHERE status = 'a_fazer' AND qtd_evidencias = 0 LIMIT 1"
        ).fetchone()
        with pytest.raises(psycopg.errors.NoDataFound, match="evidência"):
            con.execute(
                """INSERT INTO revisao.acao_versao (acao_id, numero, versao_anterior_id, descricao, executor_area,
                     acompanhante, prazo, esforco, status, motivo, justificativa, autor)
                   VALUES (%s, %s, %s, 'x', 'fiscal', 'y', %s, 'baixo', 'concluida', 'status',
                           'justificativa ok', 'z')""",
                (a["id"], a["numero"] + 1, a["versao_id"], a["prazo"]),
            )
        con.rollback()
        with pytest.raises(ErroValidacao, match="evidência"):
            acoes.gravar_versao(
                con, acao_id=str(a["id"]), status="concluida", justificativa="Concluída sem nada.", autor=AUTOR,
                agora=_agora(),
            )  # fmt: skip
        con.rollback()
        t = con.execute("SELECT id FROM revisao.acao_vigente WHERE status = 'cancelada' LIMIT 1").fetchone()
        with pytest.raises(Conflito):
            acoes.gravar_versao(
                con, acao_id=str(t["id"]), status="em_andamento", justificativa=None, autor=AUTOR, agora=_agora()
            )


def test_tabelas_sao_imutaveis(semeado):
    with nbanco.conectar(semeado.url_app) as con:
        for tabela in ("decisao", "acao", "acao_versao", "evidencia", "sugestao_ordem"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                con.execute(f"DELETE FROM revisao.{tabela}")
            con.rollback()
    with nbanco.conectar(semeado.url_admin) as con:
        with pytest.raises(psycopg.errors.RaiseException):
            con.execute("UPDATE revisao.evidencia SET descricao = 'alterada'")


def test_rn16_cancelada_fica_em_destaque(semeado):
    with nbanco.conectar(semeado.url_app) as con:
        a = con.execute("SELECT * FROM revisao.acao_vigente WHERE origem = 'regra_rn16'").fetchone()
        acoes.gravar_versao(
            con, acao_id=str(a["id"]), status="cancelada", justificativa="O jurídico dispensou a análise.",
            autor=AUTOR, agora=_agora() + timedelta(hours=1),
        )  # fmt: skip
        v = con.execute("SELECT destaque FROM revisao.acao_vigente WHERE id = %s", (a["id"],)).fetchone()
        assert v["destaque"]
        assert con.execute("SELECT destaque FROM revisao.juridico_pendente WHERE acao_id = %s", (a["id"],)).fetchone()[
            "destaque"
        ]


def test_situacao_do_diagnostico_reflete_a_decisao_e_decisao_unica(semeado):
    with nbanco.conectar(semeado.url_app) as con:
        estados = {
            r["estado_revisao"] for r in con.execute("SELECT estado_revisao FROM diagnostico.situacao").fetchall()
        }
        assert estados == {"aguardando_revisao", "aprovado", "ajustado", "descartado"}
        r = con.execute("SELECT diagnostico_id FROM revisao.decisao LIMIT 1").fetchone()
        with pytest.raises(Conflito):
            decisao.gravar_decisao(
                con, diagnostico_id=str(r["diagnostico_id"]), decisao="descartado",
                justificativa="Segunda decisão recusada.", autor=AUTOR, agora=_agora(),
            )  # fmt: skip
