"""Rota `GET /revisao/diagnosticos/{id}` (spec 005): detalhe da semente da demo, 404 e acesso exigido."""

from __future__ import annotations

import uuid
from datetime import date

import pytest

from painel import demo
from painel.coleta import catalogo
from painel.nucleo import banco as nbanco
from painel.nucleo.arquivos import Armazenamento
from tests.apoio.web import ClienteWeb, app_de_teste
from tests.integracao.perfil_aux import RAIZ

pytestmark = pytest.mark.integracao


@pytest.fixture
def semeado(banco, tmp_path, monkeypatch):
    monkeypatch.chdir(RAIZ)
    monkeypatch.setenv("PAINEL_AMBIENTE", "demo")
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        with con.transaction():
            catalogo.sincronizar(con, RAIZ / "config" / "fontes.yaml", ator="teste", justificativa="carga de teste")
        demo.semear(con, ["005"], date(2026, 12, 1), armazenamento=Armazenamento(tmp_path / "arquivos"))
        ids = {
            r["titulo"]: str(r["id"])
            for r in con.execute(
                "SELECT d.id, i.titulo FROM diagnostico.diagnostico d JOIN coleta.item i ON i.id = d.item_id"
            ).fetchall()
        }
    return banco, ids


def _cliente(banco, usuario="ana") -> ClienteWeb:
    c = ClienteWeb(app_de_teste(banco.url_app))
    assert c.entrar(usuario).status_code == 303
    return c


@pytest.mark.parametrize("usuario", ["ana", "leo"])
def test_detalhe_da_nt_com_rn19_e_briefing(semeado, usuario):
    banco, ids = semeado
    nt = next(v for k, v in ids.items() if k.startswith("NT 2025.002"))
    r = _cliente(banco, usuario).get(f"/revisao/diagnosticos/{nt}")
    assert r.status_code == 200, r.text[:500]
    html = r.text
    assert "Pré-diagnóstico" in html and "NT 2025.002" in html
    assert "Confirmar com o fornecedor do sistema fiscal" in html  # ação da RN19
    assert "O campo cClassTrib passa a ser obrigatório em todos os itens da nota." in html  # fundamento


def test_todos_os_diagnosticos_da_demo_renderizam(semeado):
    banco, ids = semeado
    c = _cliente(banco)
    assert len(ids) == 5
    for titulo, did in ids.items():
        r = c.get(f"/revisao/diagnosticos/{did}")
        assert r.status_code == 200, (titulo, r.text[:300])
        assert "{'" not in r.text and ">None<" not in r.text and "Undefined" not in r.text, titulo
        assert "R$" not in r.text  # a resposta descartada (caso d) nunca aparece


@pytest.mark.parametrize("ident", [str(uuid.uuid4()), "nao-e-uuid"])
def test_inexistente_404(semeado, ident):
    banco, _ = semeado
    assert _cliente(banco).get(f"/revisao/diagnosticos/{ident}").status_code == 404


def test_sem_sessao_nao_mostra(semeado):
    banco, ids = semeado
    r = ClienteWeb(app_de_teste(banco.url_app)).get(f"/revisao/diagnosticos/{next(iter(ids.values()))}")
    assert r.status_code in (303, 401) and "Pré-diagnóstico ·" not in r.text
