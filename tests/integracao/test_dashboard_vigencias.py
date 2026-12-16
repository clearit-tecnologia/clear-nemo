"""Linha do tempo de vigências (spec 008 CA008-05; T05) sobre a semente 004 → 005 → 008.

A semente tem o item `alta` da 008 com vigência em 3 dias e um item com vigência não identificada. O bloco do
Dashboard mostra os próximos 30 dias; `/vigencias` e `/api/vigencias`, a linha completa. A ordem exata de datas
distantes (15/11 e 01/12 com hoje = 10/11) está no teste de unidade da montagem.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from painel import demo
from painel.coleta import catalogo
from painel.dashboard import servico
from painel.demo import etapa_008
from painel.nucleo import banco as nbanco
from painel.nucleo import tempo
from painel.nucleo.arquivos import Armazenamento
from painel.nucleo.tempo import RelogioFalso
from tests.apoio.web import INICIO, ClienteWeb, app_de_teste
from tests.integracao.perfil_aux import RAIZ

pytestmark = pytest.mark.integracao

HOJE = tempo.hoje_local(RelogioFalso(INICIO))
ALTA = etapa_008.item_id(etapa_008.ID_ALTA)
SEM_VIGENCIA = etapa_008.item_id(etapa_008.ID_SEM_VIGENCIA)


@pytest.fixture
def semeado(banco, tmp_path, monkeypatch):
    monkeypatch.chdir(RAIZ)
    monkeypatch.setenv("PAINEL_AMBIENTE", "demo")
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        with con.transaction():
            catalogo.sincronizar(con, RAIZ / "config" / "fontes.yaml", ator="teste", justificativa="carga de teste")
        demo.semear(con, ["008"], HOJE, armazenamento=Armazenamento(tmp_path / "arquivos"))
    return banco


def _cliente(banco) -> ClienteWeb:
    c = ClienteWeb(app_de_teste(banco.url_app))
    assert c.entrar("ana").status_code == 303
    return c


def test_ca008_05_bloco_do_dashboard(semeado):
    with nbanco.conectar(semeado.url_app, autocommit=True) as con:
        linha = servico.linha_do_tempo(con, HOJE)
    assert not linha.completo and linha.recentes == [] and linha.depois == []
    datas = [(d.data, d.tipo_data, d.titulo, d.item_id) for d in linha.proximos]
    assert datas == sorted(datas)  # ordem cronológica
    assert all(0 <= d.dias <= 30 for d in linha.proximos)
    alta = next(d for d in linha.proximos if d.item_id == ALTA)
    assert (alta.data, alta.dias, alta.tipo_data) == (HOJE + timedelta(days=3), 3, "vigencia")
    assert alta.trecho and alta.href == f"/itens/{ALTA}"
    assert SEM_VIGENCIA in {s.item_id for s in linha.nao_identificadas}
    assert SEM_VIGENCIA not in {d.item_id for d in linha.proximos}
    assert linha.total_nao_identificadas >= 1

    html = _cliente(semeado).get("/").text
    assert 'id="bloco-vigencias"' in html and 'href="#bloco-vigencias"' in html
    assert f'href="/itens/{SEM_VIGENCIA}"' in html and 'href="/vigencias"' in html


def test_pagina_e_api_completas(semeado):
    c = _cliente(semeado)
    r = c.get("/api/vigencias")
    assert r.status_code == 200, r.text
    corpo = r.json()
    assert corpo["atualizacao"] and corpo["linha_do_tempo"]["completo"] is True
    lt = corpo["linha_do_tempo"]
    assert ALTA in {d["item_id"] for d in lt["proximos"]}
    assert SEM_VIGENCIA in {s["item_id"] for s in lt["nao_identificadas"]}
    assert len(lt["nao_identificadas"]) == lt["total_nao_identificadas"]
    assert all(d["dias"] < 0 for d in lt["recentes"]) and all(d["dias"] > 30 for d in lt["depois"])

    html = c.get("/vigencias").text
    assert "faixa-atualizacao" in html and "Vigência não identificada" in html
    assert "Entraram em vigor nos últimos 30 dias" in html and "Depois" in html
    assert f'href="/itens/{ALTA}"' in html

    painel = c.get("/api/dashboard").json()
    assert painel["linha_do_tempo"]["completo"] is False
    assert ALTA in {d["item_id"] for d in painel["linha_do_tempo"]["proximos"]}


def test_item_da_linha_de_base_fica_fora(semeado):
    with nbanco.conectar(semeado.url_admin, autocommit=True) as con:
        con.execute("SET session_replication_role = replica")  # cenário: coleta.item é imutável
        con.execute("UPDATE coleta.item SET linha_de_base = true WHERE id = %s::uuid", (ALTA,))
    with nbanco.conectar(semeado.url_app, autocommit=True) as con:
        linha = servico.linha_do_tempo(con, HOJE, completo=True)
    assert ALTA not in {d.item_id for d in linha.recentes + linha.proximos + linha.depois}


def test_sem_sessao_401_e_redireciona(semeado):
    c = ClienteWeb(app_de_teste(semeado.url_app))
    assert c.get("/api/vigencias").status_code == 401
    assert c.get("/vigencias").status_code in (303, 401)
