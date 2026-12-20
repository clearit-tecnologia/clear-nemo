"""Endereços antigos do Mapa de Benefícios (003-T12) depois da saída das telas Jinja2 (20/12/2026, ADR-100).

`GET` vira 303 para a tela React equivalente (`/app/mapa...`), com `VER` como antes e a mesma consulta; os formulários
de status e de decisão das sugestões saíram. As regras (CA003-06, CA003-07, erros por campo, leitura sem alterar) são
cobertas pela API em `test_api_mapa`.
"""

from __future__ import annotations

import uuid

import pytest

from tests.integracao.web.apoio_003 import cliente_003

IPI = "zfm_compra_revenda_ao_ipi"


@pytest.fixture
def ana(banco, tmp_path):
    return cliente_003(banco, tmp_path)


@pytest.mark.parametrize(
    ("antigo", "novo"),
    [
        ("/mapa", "/app/mapa"),
        ("/mapa?msg=sugestao_aceita", "/app/mapa?msg=sugestao_aceita"),
        (f"/mapa/beneficios/{IPI}", f"/app/mapa/beneficios/{IPI}"),
        ("/mapa/beneficios/c%C3%B3digo%20x", "/app/mapa/beneficios/c%C3%B3digo%20x"),  # código vai escapado
    ],
)
def test_enderecos_antigos_levam_ao_react(ana, antigo, novo):
    r = ana.get(antigo)
    assert (r.status_code, r.headers["location"]) == (303, novo)


def test_leitura_tambem_e_redirecionada(banco, tmp_path):
    leo = cliente_003(banco, tmp_path, "leo")
    assert leo.get(f"/mapa/beneficios/{IPI}").headers["location"] == f"/app/mapa/beneficios/{IPI}"


def test_formularios_jinja_sairam(ana):
    dados = {"status": "extinto", "justificativa": "Tentativa pelo formulário"}
    assert ana.enviar(f"/mapa/beneficios/{IPI}/status", dados).status_code == 404
    assert ana.enviar(f"/mapa/sugestoes/{uuid.uuid4()}/decisao", {"decisao": "recusar"}).status_code == 404


def test_sem_sessao_vai_para_a_entrada(banco, tmp_path):
    anonimo = cliente_003(banco, tmp_path, None)
    assert anonimo.get("/mapa").headers["location"] == "/app/entrar?destino=%2Fmapa"
