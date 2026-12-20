"""Endereços antigos do Perfil Fiscal (003-T11) depois da saída das telas Jinja2 (20/12/2026, ADR-100).

`GET` vira 303 para a tela React equivalente (`/app/perfil...`), com a mesma permissão de antes e a mesma consulta;
o formulário `POST /perfil/editar/{secao}` saiu. As regras (CA003-02, CA003-03, CA003-16, conflito de versão, erro
no campo) são cobertas pela API em `test_api_perfil`.
"""

from __future__ import annotations

import pytest

from tests.integracao.web.apoio_003 import cliente_003, negados


@pytest.fixture
def ana(banco, tmp_path):
    return cliente_003(banco, tmp_path)


@pytest.mark.parametrize(
    ("antigo", "novo"),
    [
        ("/perfil", "/app/perfil"),
        ("/perfil?msg=nova_versao", "/app/perfil?msg=nova_versao"),
        ("/perfil/versoes/0", "/app/perfil/versoes/0"),
        ("/perfil/versoes/12", "/app/perfil/versoes/12"),
        ("/perfil/editar/temas", "/app/perfil/editar/temas"),
        ("/perfil/editar/exclusoes", "/app/perfil/editar/exclusoes"),
        ("/perfil/editar/trilha_zona_franca", "/app/perfil/editar/trilha_zona_franca"),
    ],
)
def test_enderecos_antigos_levam_ao_react(ana, antigo, novo):
    r = ana.get(antigo)
    assert (r.status_code, r.headers["location"]) == (303, novo)


def test_enderecos_invalidos_dao_404(ana):
    assert ana.get("/perfil/versoes/abc").status_code == 404
    assert ana.get("/perfil/versoes/" + "9" * 10).status_code == 404
    assert ana.get("/perfil/editar/empresa").status_code == 404  # empresa e operações: só leitura


def test_leitura_nao_edita_e_fica_auditado(banco, tmp_path):  # CA003-02
    leo = cliente_003(banco, tmp_path, "leo")
    assert leo.get("/perfil").headers["location"] == "/app/perfil"
    assert leo.get("/perfil/editar/exclusoes").status_code == 403
    assert [a["entidade_id"] for a in negados(banco, "leo")] == ["GET /perfil/editar/{secao}"]


def test_formulario_jinja_saiu(ana):
    assert ana.enviar("/perfil/editar/exclusoes", {"justificativa": "Tentativa pelo formulário"}).status_code == 405


def test_sem_sessao_vai_para_a_entrada(banco, tmp_path):
    anonimo = cliente_003(banco, tmp_path, None)
    assert anonimo.get("/perfil").headers["location"] == "/app/entrar?destino=%2Fperfil"
