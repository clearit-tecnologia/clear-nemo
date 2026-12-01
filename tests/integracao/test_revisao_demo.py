"""Semente da demo 003 → 006: decisões, plano de ação, evidência, sugestão divergente; idempotente."""

from __future__ import annotations

from datetime import date

import pytest

from painel import demo
from painel.coleta import catalogo
from painel.nucleo import banco as nbanco
from painel.nucleo import tempo
from painel.nucleo.arquivos import Armazenamento
from painel.nucleo.tempo import RelogioSistema
from painel.revisao import consultas
from tests.integracao.perfil_aux import RAIZ

pytestmark = pytest.mark.integracao


def semear_006(banco, tmp_path, monkeypatch, hoje: date):
    monkeypatch.chdir(RAIZ)
    monkeypatch.setenv("PAINEL_AMBIENTE", "demo")
    arm = Armazenamento(tmp_path / "arquivos")
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        with con.transaction():
            catalogo.sincronizar(con, RAIZ / "config" / "fontes.yaml", ator="teste", justificativa="carga de teste")
        r = demo.semear(con, ["006"], hoje, armazenamento=arm)
        r2 = demo.semear(con, ["006"], hoje, armazenamento=arm)
    return arm, r, r2


@pytest.mark.parametrize("hoje", [date(2026, 12, 1), None], ids=["dia_da_demo", "hoje"])
def test_semente_006(banco, tmp_path, monkeypatch, hoje):
    hoje = hoje or tempo.hoje_local(RelogioSistema())
    arm, r, r2 = semear_006(banco, tmp_path, monkeypatch, hoje)
    assert r["006"]["casos"] == ["f_contrato_licitacao"] and r["006"]["acoes"] == 7
    assert r2["006"].get("ja_existente") and r2["006"]["casos"] == []
    with nbanco.conectar(banco.url_app) as con:
        estados = sorted(x["estado"] for x in consultas.fila(con))
        assert estados == ["aguardando_revisao", "aguardando_revisao", "ajustado", "aprovado", "aprovado", "descartado"]
        aguardando = [x for x in consultas.fila(con) if x["estado"] == "aguardando_revisao"]
        codigos = {d["codigo"] for x in aguardando for d in x["destaques"]}
        assert {"baixa_confianca", "contrato_licitacao"} <= codigos

        lista = consultas.acoes(con, hoje)
        por_status = {}
        for a in lista:
            por_status.setdefault(a["status"], []).append(a)
        assert len(por_status["concluida"]) == 1 and len(por_status["cancelada"]) == 1
        # o lembrete da 009 acha o destinatário pelo login de teste (`teste:admin.demo`)
        assert {a["acompanhante"] for a in lista} == {"admin.demo"}
        rn16 = next(a for a in lista if a["origem"] == "regra_rn16")
        assert rn16["status"] == "a_fazer" and rn16["descricao"].startswith("Submeter ao jurídico")
        primeira = lista[0]
        assert primeira["comece_por_aqui"] and primeira["origem"] == "regra_rn19"
        assert primeira["situacao_prazo"] == "escalar" and primeira["status"] == "em_andamento"

        s = consultas.sugestao_tela(con, lista)
        assert s and s["diverge"] and s["demo"]
        assert s["por_prazo"]["esforco"] == "baixo" and s["por_esforco"]["esforco"] == "alto"
        for lado in (s["por_prazo"], s["por_esforco"]):  # esconde "Começar por esta" de quem já começou
            assert lado["em_andamento"] is (lado["status"] == "em_andamento")
        assert "em_andamento" not in lista[0]  # não altera as linhas da lista

        concluida = por_status["concluida"][0]
        ev = consultas.evidencias(con, concluida["id"])
        assert ev[0]["tipo"] == "arquivo" and ev[0]["sem_antivirus"]
        sha = con.execute("SELECT arquivo_sha256 FROM revisao.evidencia").fetchone()["arquivo_sha256"]
        assert arm.abrir(sha).startswith(b"%PDF-")

        alertas = consultas.acoes_para_alertas(con, hoje)
        assert any(a["situacao"] == "escalar" for a in alertas)
        assert all(a["status"] in ("a_fazer", "em_andamento") for a in alertas)
        # a versão ajustada é humana e a da IA continua intacta
        v = con.execute("SELECT origem, numero FROM diagnostico.diagnostico_versao WHERE origem = 'humano'").fetchall()
        assert len(v) == 1 and v[0]["numero"] == 2
