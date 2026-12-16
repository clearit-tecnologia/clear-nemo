"""Dashboard (spec 008): `GET /api/dashboard` sobre a semente da demo 003 → 004 → 005 → 008; `GET /` e os
endereços antigos só redirecionam ao React (T12).

Prioridades (D008-02/05), cartões por tema (D008-04), feeds Governo × Mercado, pendências só para administradoras
(D008-07) e saúde da coleta; sem "R$" fora dos trechos da fonte (DSH-10).
"""

from __future__ import annotations

import pytest

from painel import demo
from painel.coleta import catalogo
from painel.dashboard import consultas
from painel.demo import etapa_008
from painel.nucleo import banco as nbanco
from painel.nucleo import tempo
from painel.nucleo.arquivos import Armazenamento
from painel.nucleo.tempo import RelogioFalso
from tests.apoio.texto_sistema import texto_do_sistema
from tests.apoio.web import INICIO, ClienteWeb, app_de_teste
from tests.integracao.perfil_aux import RAIZ

pytestmark = pytest.mark.integracao


@pytest.fixture
def semeado(banco, tmp_path, monkeypatch):
    monkeypatch.chdir(RAIZ)
    monkeypatch.setenv("PAINEL_AMBIENTE", "demo")
    arm = Armazenamento(tmp_path / "arquivos")
    hoje = tempo.hoje_local(RelogioFalso(INICIO))  # o mesmo dia do app de teste: a janela não depende do relógio
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        with con.transaction():
            catalogo.sincronizar(con, RAIZ / "config" / "fontes.yaml", ator="teste", justificativa="carga de teste")
        r = demo.semear(con, ["008"], hoje, armazenamento=arm)
        r2 = demo.semear(con, ["008"], hoje, armazenamento=arm)
    assert r["008"]["itens_criados"] == 2 and r2["008"] == {"itens_criados": 0, "itens_existentes": 2}
    return banco


def _cliente(banco, usuario: str) -> ClienteWeb:
    c = ClienteWeb(app_de_teste(banco.url_app))
    assert c.entrar(usuario).status_code == 303
    return c


def _get(banco, usuario: str) -> dict:
    r = _cliente(banco, usuario).get("/api/dashboard")
    assert r.status_code == 200, r.text
    return r.json()


def _sem_rs_fora_da_fonte(html: str) -> None:
    """CA008-11 (ADR-95): remove todo elemento `.trecho-fonte` (span, q, blockquote, figure...)."""
    assert "R$" not in texto_do_sistema(html)


def test_raiz_e_enderecos_antigos_levam_ao_react(semeado):  # ADR-100, T12
    c = _cliente(semeado, "ana")
    for antigo, novo in (
        ("/", "/app/painel"),
        ("/?acoes=minhas", "/app/painel?acoes=minhas"),
        ("/prioridades", "/app/prioridades"),
        ("/vigencias", "/app/vigencias"),
        ("/zona-franca", "/app/zona-franca"),
        ("/temas/locacao", "/app/temas/locacao"),
        ("/pendencias/extracao_falhou", "/app/pendencias/extracao_falhou"),
    ):
        r = c.get(antigo)
        assert (r.status_code, r.headers["location"]) == (303, novo), antigo
    assert _cliente(semeado, "leo").get("/pendencias/extracao_falhou").status_code == 403
    anonimo = ClienteWeb(app_de_teste(semeado.url_app))
    assert anonimo.get("/prioridades").status_code == 303
    assert "entrar?destino=%2Fprioridades" in anonimo.get("/prioridades").headers["location"]


def test_dashboard_administradora(semeado):
    d = _get(semeado, "ana")
    # D008-02 e D008-05 validadas pelo fiscal em 15/12/2026: sem selo de presumido nas Prioridades
    assert d["presumidos"] == []
    # item alta com vigência em 3 dias, nas prioridades, com link para o item
    alta = str(etapa_008.item_id(etapa_008.ID_ALTA))
    linhas = d["prioridades"]["linhas"]
    assert any(
        f"/itens/{alta}" in (ln["href"], ln["item_href"]) and "Resolução CGIBS nº 47/2026" in ln["titulo"]
        for ln in linhas
    )
    # os pré-diagnósticos da 005 aguardam revisão: o link vai para a tela com decisão (006), não a só leitura
    diags = [ln for ln in linhas if ln["tipo"] == "diagnostico"]
    assert diags and all(ln["href"].startswith("/revisao/") and "/diagnosticos/" not in ln["href"] for ln in diags)
    # feeds, temas e saúde
    assert d["feed"]["governo"]["href"] == "/feed?aba=governo" and d["feed"]["mercado"]["href"] == "/feed?aba=mercado"
    cartoes = {c["codigo"]: c for c in d["temas"]["cartoes"] + d["temas"]["recolhidos"]}
    assert cartoes["locacao"]["href_lista"] == "/feed?aba=governo&tema=locacao"
    ordem = [c["codigo"] for c in d["temas"]["cartoes"] + d["temas"]["recolhidos"]]
    assert ordem.index("locacao") < ordem.index("split_payment")  # padrão, na ordem
    assert d["saude"]["fontes"]
    # pendências: a vigência não identificada da semente 008 conta
    assert d["pendencias"]["fila"]["vigencia_nao_identificada"] >= 1


def test_dashboard_leitura_sem_pendencias(semeado):
    d = _get(semeado, "leo")
    assert d["prioridades"]["linhas"] and d["saude"]["fontes"]
    assert d["pendencias"] is None


def test_sem_visao_de_acoes_avisa(semeado, monkeypatch, caplog):
    monkeypatch.setattr(consultas, "existe_acoes", lambda con: False)
    d = _get(semeado, "ana")
    assert "Ações entram com a 006" in (d["prioridades"]["aviso_acoes"] or "") + (d["plano_acao"]["aviso"] or "")
    assert any("acao_vigente" in r.getMessage() and r.levelname == "WARNING" for r in caplog.records)


def test_rs_no_titulo_da_fonte_so_no_trecho_literal(semeado):  # CA008-11, ADR-95 (telas Jinja2 que ficaram)
    alta = etapa_008.item_id(etapa_008.ID_ALTA)
    with nbanco.conectar(semeado.url_admin, autocommit=True) as con:
        con.execute("SET session_replication_role = replica")  # cenário: coleta.item é imutável
        con.execute(
            "UPDATE coleta.item SET titulo = titulo || ' — multa de R$ 500,00' WHERE id = %s::uuid", (str(alta),)
        )
    c = _cliente(semeado, "ana")
    for url in ("/feed?aba=governo", f"/itens/{alta}"):
        r = c.get(url)
        assert r.status_code == 200, (url, r.text)
        assert "multa de R$ 500,00" in r.text, url  # o literal aparece...
        _sem_rs_fora_da_fonte(r.text)  # ...mas só dentro de `.trecho-fonte`
