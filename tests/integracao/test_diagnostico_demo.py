"""Semente da demo 003 → 004 → 005 no banco: diagnósticos pela `gerar()` real com o adaptador `fixo`."""

from __future__ import annotations

from datetime import date

import pytest

from painel import demo
from painel.coleta import catalogo
from painel.diagnostico import consulta
from painel.nucleo import banco as nbanco
from painel.nucleo import tempo
from painel.nucleo.arquivos import Armazenamento
from painel.nucleo.tempo import RelogioSistema
from tests.integracao.perfil_aux import RAIZ

pytestmark = pytest.mark.integracao


def _semear(banco, tmp_path, monkeypatch, hoje: date):
    monkeypatch.chdir(RAIZ)
    monkeypatch.setenv("PAINEL_AMBIENTE", "demo")
    arm = Armazenamento(tmp_path / "arquivos")
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        with con.transaction():
            catalogo.sincronizar(con, RAIZ / "config" / "fontes.yaml", ator="teste", justificativa="carga de teste")
        r = demo.semear(con, ["005"], hoje, armazenamento=arm)
        r2 = demo.semear(con, ["005"], hoje, armazenamento=arm)
    return r, r2


@pytest.mark.parametrize("hoje", [date(2026, 12, 1), None], ids=["dia_da_demo", "hoje"])
def test_semente_005_gera_os_casos_e_e_idempotente(banco, tmp_path, monkeypatch, hoje):
    hoje = hoje or tempo.hoje_local(RelogioSistema())
    r, r2 = _semear(banco, tmp_path, monkeypatch, hoje)
    assert sorted(r["005"]["gerados"]) == [
        "a_nt_rn19_briefing",
        "b_media_vigencia_matriz",
        "c_juridico_por_termo",
        "d_descarte_e_nova_tentativa",
        "e_a_avaliar_sem_data",
    ]
    assert r2["005"]["gerados"] == [] and len(r2["005"]["ja_existentes"]) == 5
    with nbanco.conectar(banco.url_app) as con:
        assert con.execute("SELECT count(*) AS n FROM diagnostico.diagnostico").fetchone()["n"] == 5
        # nenhum complementar (a manchete 03 é alta na 004) gera pedido (DIA-01)
        assert (
            con.execute(
                """SELECT count(*) AS n FROM diagnostico.pedido p JOIN coleta.item i ON i.id = p.item_id
                   WHERE i.papel = 'complementar'"""
            ).fetchone()["n"]
            == 0
        )
        lista = consulta.listar(con, {"demo": True})
        assert len(lista) == 5 and all(x["estado_revisao"] == "aguardando_revisao" for x in lista)
        nt = next(x for x in lista if x["item_titulo"].startswith("NT 2025.002"))
        d = consulta.detalhe(con, nt["id"])
    assert d is not None and d["versao"]["demo"]
    assert d["acoes"][0]["origem"] == "regra_rn19" and d["acoes"][0]["area_sugerida"] == "fornecedor_sistema"
    assert d["briefing"] and d["briefing"]["homologacao"] and d["briefing"]["producao"]
    assert "Prazos:" in d["briefing"]["texto_pronto"]
    assert d["fundamentos"] and d["fundamentos"][0]["fonte_nome"]
