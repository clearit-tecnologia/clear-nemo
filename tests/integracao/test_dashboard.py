"""Dashboard `GET /` (spec 008) sobre a semente da demo 003 → 004 → 005 → 008.

Prioridades (D008-02/05), cartões por tema (D008-04), feeds Governo × Mercado, pendências só para administradoras
(D008-07) e saúde da coleta; sem "R$" fora dos trechos da fonte (DSH-10).
"""

from __future__ import annotations

import re

import pytest

from painel import demo
from painel.coleta import catalogo
from painel.dashboard import consultas
from painel.demo import etapa_008
from painel.nucleo import banco as nbanco
from painel.nucleo import tempo
from painel.nucleo.arquivos import Armazenamento
from painel.nucleo.tempo import RelogioFalso
from tests.apoio.web import INICIO, ClienteWeb, app_de_teste
from tests.integracao.perfil_aux import RAIZ

pytestmark = pytest.mark.integracao

_TRECHO_FONTE = re.compile(r'<span class="trecho-fonte[^"]*">.*?</span>', re.S)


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


def _get(banco, usuario: str) -> str:
    c = ClienteWeb(app_de_teste(banco.url_app))
    assert c.entrar(usuario).status_code == 303
    r = c.get("/")
    assert r.status_code == 200, r.text
    return r.text


def _sem_rs_fora_da_fonte(html: str) -> None:
    assert "R$" not in _TRECHO_FONTE.sub("", html)


def test_dashboard_administradora(semeado):
    html = _get(semeado, "ana")
    assert "Em construção" not in html and "Prioridades da semana" in html
    assert 'data-presumido="fis-d008"' in html
    # item alta com vigência em 3 dias, na tabela de prioridades, com link para o item
    alta = etapa_008.item_id(etapa_008.ID_ALTA)
    prioridades = html[html.index('id="bloco-prioridades"') : html.index('id="bloco-feed-governo"')]
    assert f'href="/itens/{alta}"' in prioridades and "Resolução CGIBS nº 47/2026" in prioridades
    # os pré-diagnósticos da 005 aguardam revisão: o link vai para a tela com decisão (006), não a só leitura
    assert re.search(r'href="/revisao/[0-9a-f-]{36}"', prioridades) and "/revisao/diagnosticos/" not in prioridades
    # feeds, temas e saúde
    assert 'id="bloco-feed-governo"' in html and 'id="bloco-feed-mercado"' in html
    assert 'href="/feed?aba=mercado"' in html and "Fonte complementar:" in html
    assert 'href="/feed?aba=governo&amp;tema=locacao"' in html
    temas = html[html.index('id="bloco-temas"') :]
    assert temas.index("tema-locacao-titulo") < temas.index("tema-split_payment-titulo")  # padrão, na ordem
    assert 'id="bloco-saude"' in html
    # pendências: a vigência não identificada da semente 008 conta
    assert 'id="bloco-pendencias"' in html and "Vigência não identificada" in html
    _sem_rs_fora_da_fonte(html)


def test_dashboard_leitura_sem_pendencias(semeado):
    html = _get(semeado, "leo")
    assert "Prioridades da semana" in html and 'id="bloco-saude"' in html
    assert 'id="bloco-pendencias"' not in html and "#bloco-pendencias" not in html
    _sem_rs_fora_da_fonte(html)


def test_sem_visao_de_acoes_avisa(semeado, monkeypatch, caplog):
    monkeypatch.setattr(consultas, "existe_acoes", lambda con: False)
    html = _get(semeado, "ana")
    assert "Ações entram com a 006" in html
    assert any("acao_vigente" in r.getMessage() and r.levelname == "WARNING" for r in caplog.records)
