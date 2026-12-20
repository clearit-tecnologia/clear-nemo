"""Endereços antigos das tabelas de referência (003-T13) depois da saída das telas Jinja2 (20/12/2026, ADR-100).

`GET` vira 303 para a tela React equivalente (`/app/referencias...`; o envio, `/referencias/cargas`, vira
`/app/referencias/enviar`), com a mesma permissão de antes e a mesma consulta; os formulários de envio e de decisão da
carga saíram. As regras (CA003-08 a 12, D003-14, D003-15, 413 e privacidade de `leitura`) são cobertas pela API em
`test_api_referencias`.
"""

from __future__ import annotations

import pytest

from tests.apoio.web import URL_BASE
from tests.integracao.perfil_aux import consulta
from tests.integracao.web.apoio_003 import cliente_003, negados


@pytest.fixture
def ana(banco, tmp_path):
    return cliente_003(banco, tmp_path)


@pytest.mark.parametrize(
    ("antigo", "novo"),
    [
        ("/referencias", "/app/referencias"),
        ("/referencias/cargas", "/app/referencias/enviar"),
        ("/referencias/cargas/7?msg=carga_recebida", "/app/referencias/cargas/7?msg=carga_recebida"),
        ("/referencias/pendencias", "/app/referencias/pendencias"),
        (
            "/referencias/tabelas/clientes_publicos?so_pendentes=1",
            "/app/referencias/tabelas/clientes_publicos?so_pendentes=1",
        ),
        ("/referencias/tabelas/fornecedores", "/app/referencias/tabelas/fornecedores"),
    ],
)
def test_enderecos_antigos_levam_ao_react(ana, antigo, novo):
    r = ana.get(antigo)
    assert (r.status_code, r.headers["location"]) == (303, novo)


def test_enderecos_invalidos_dao_404(ana):
    assert ana.get("/referencias/cargas/abc").status_code == 404
    assert ana.get("/referencias/cargas/" + "1" * 19).status_code == 404
    assert ana.get("/referencias/tabelas/outra").status_code == 404


def test_leitura_mantem_as_permissoes(banco, tmp_path):  # privacidade (Princípio 4; D003-14)
    leo = cliente_003(banco, tmp_path, "leo")
    assert leo.get("/referencias").headers["location"] == "/app/referencias"
    assert leo.get("/referencias/cargas/1").headers["location"] == "/app/referencias/cargas/1"
    for caminho in ("/referencias/cargas", "/referencias/pendencias", "/referencias/tabelas/clientes_publicos"):
        assert leo.get(caminho).status_code == 403, caminho
    assert len(negados(banco, "leo")) == 3


def test_formularios_jinja_sairam(banco, ana):
    envio = ana.post(
        "/referencias/cargas",
        data={"tabela": "fornecedores", "csrf_token": ana.csrf_token},
        files={"arquivo": ("carga.csv", b"cnpj,razao_social,regime,percentual_compras\n", "text/csv")},
        headers={"Origin": URL_BASE},
    )
    assert envio.status_code == 405
    decisao = ana.enviar("/referencias/cargas/1/decisao", {"decisao": "aprovada", "justificativa": "Conferido ok"})
    assert decisao.status_code == 404
    assert consulta(banco, "SELECT count(*) AS n FROM referencia.carga")[0]["n"] == 0
