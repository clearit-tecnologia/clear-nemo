"""Pré-diagnóstico (spec 005) sobre a semente da demo: o detalhe pela API que o React usa (`GET /api/revisao/{id}`),
404 e acesso exigido; o endereço antigo `GET /revisao/diagnosticos/{id}` só redireciona para `/app/revisao/{id}`
(a tela Jinja2 saiu em 20/12/2026, ADR-100)."""

from __future__ import annotations

import json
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
    assert c.entrar(usuario).status_code == 200
    return c


@pytest.mark.parametrize("usuario", ["ana", "leo"])
def test_detalhe_da_nt_com_rn19_e_briefing(semeado, usuario):
    banco, ids = semeado
    nt = next(v for k, v in ids.items() if k.startswith("NT 2025.002"))
    r = _cliente(banco, usuario).get(f"/api/revisao/{nt}")
    assert r.status_code == 200, r.text[:500]
    texto = json.dumps(r.json()["diag"], ensure_ascii=False)
    assert r.json()["diag"]["item_titulo"].startswith("NT 2025.002")
    assert "Confirmar com o fornecedor do sistema fiscal" in texto  # ação da RN19
    assert "O campo cClassTrib passa a ser obrigatório em todos os itens da nota." in texto  # fundamento


def test_todos_os_diagnosticos_da_demo_no_detalhe(semeado):
    banco, ids = semeado
    c = _cliente(banco)
    assert len(ids) == 5
    for titulo, did in ids.items():
        r = c.get(f"/api/revisao/{did}")
        assert r.status_code == 200, (titulo, r.text[:300])
        assert "R$" not in json.dumps(r.json()["diag"], ensure_ascii=False), titulo  # a resposta descartada (caso d)


@pytest.mark.parametrize("ident", [str(uuid.uuid4()), "nao-e-uuid"])
def test_inexistente_404(semeado, ident):
    banco, _ = semeado
    assert _cliente(banco).get(f"/api/revisao/{ident}").status_code == 404


def test_endereco_antigo_redireciona_ao_react(semeado):
    banco, ids = semeado
    did = next(iter(ids.values()))
    c = _cliente(banco, "leo")
    r = c.get(f"/revisao/diagnosticos/{did}", params={"msg": "x"})
    assert (r.status_code, r.headers["location"]) == (303, f"/app/revisao/{did}?msg=x")
    assert c.get("/revisao/diagnosticos/nao-e-uuid").status_code == 404


def test_sem_sessao_nao_mostra(semeado):
    banco, ids = semeado
    anonima = ClienteWeb(app_de_teste(banco.url_app))
    did = next(iter(ids.values()))
    r = anonima.get(f"/revisao/diagnosticos/{did}")
    assert r.status_code == 303 and r.headers["location"].startswith("/app/entrar?destino=")
    assert anonima.get(f"/api/revisao/{did}").status_code == 401
