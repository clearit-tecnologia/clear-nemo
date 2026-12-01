"""Telas das tabelas de referência (003-T13; CA003-08 a 12; D003-14, D003-15) e privacidade de `leitura`."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from painel.referencia import cnpj, csv_contrato
from tests.apoio.web import URL_BASE
from tests.integracao.perfil_aux import consulta, semear
from tests.integracao.web.apoio_003 import cliente_003

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "referencia"


def _fixture(nome: str) -> bytes:
    return (FIXTURES / nome).read_bytes()


@pytest.fixture
def ana(banco, tmp_path):
    return cliente_003(banco, tmp_path)


def _upload(c, tabela: str, conteudo: bytes, nome: str = "carga.csv", **extra):
    return c.post(
        "/referencias/cargas",
        data={"tabela": tabela, "csrf_token": c.csrf_token, **extra},
        files={"arquivo": (nome, conteudo, "text/csv")},
        headers={"Origin": URL_BASE},
    )


def _carga_id(resposta) -> int:
    m = re.fullmatch(r"/referencias/cargas/(\d+)\?msg=(\w+)", resposta.headers["location"])
    assert m, resposta.headers["location"]
    return int(m[1])


def _aprovar(c, carga_id: int, **extra):
    return c.enviar(
        f"/referencias/cargas/{carga_id}/decisao",
        {"decisao": "aprovada", "justificativa": "Conferido com a planilha do fiscal", **extra},
    )


def _vigentes(banco, visao="cliente_publico_vigente") -> int:
    return consulta(banco, f"SELECT count(*) AS n FROM referencia.{visao}")[0]["n"]


def test_upload_proposta_e_aprovacao(banco, ana):  # CA003-08
    assert ana.get("/referencias/cargas").status_code == 200
    resposta = _upload(ana, "clientes_publicos", _fixture("clientes_publicos.validos.csv"), "clientes.csv")
    assert resposta.status_code == 303, resposta.text
    assert resposta.headers["location"].endswith("?msg=carga_recebida")
    carga_id = _carga_id(resposta)
    assert _vigentes(banco) == 0  # nada vale no upload
    pagina = ana.get(f"/referencias/cargas/{carga_id}")
    assert pagina.status_code == 200 and "Aprovar carga" in pagina.text and "limite 50%" in pagina.text
    assert ana.enviar(f"/referencias/cargas/{carga_id}/decisao", {"decisao": "aprovada"}).status_code == 422
    aprovada = _aprovar(ana, carga_id)
    assert aprovada.status_code == 303 and aprovada.headers["location"].endswith("?msg=carga_aprovada")
    assert _vigentes(banco) == 20
    auds = consulta(
        banco, "SELECT operacao, ator, origem FROM nucleo.auditoria WHERE entidade = 'referencia.carga' ORDER BY id"
    )
    assert auds == [
        {"operacao": "upload", "ator": "ana", "origem": "web"},
        {"operacao": "aprovacao", "ator": "ana", "origem": "web"},
    ]
    de_novo = _aprovar(ana, carga_id)
    assert de_novo.status_code == 422 and "já foi decidida" not in de_novo.text  # o formulário some depois da decisão
    indice = ana.get("/referencias")
    assert indice.status_code == 200 and "Resumo agregado" in indice.text and "nº 1" in indice.text


def test_upload_rejeitado_e_erros(banco, ana):  # CA003-09
    rejeitada = _upload(ana, "clientes_publicos", _fixture("clientes_publicos.cabecalho_errado.csv"))
    assert rejeitada.status_code == 303 and rejeitada.headers["location"].endswith("?msg=carga_rejeitada")
    assert "Carga rejeitada na validação" in ana.get(rejeitada.headers["location"]).text
    assert _upload(ana, "tabela_x", b"a,b\n1,2\n").status_code == 422
    assert _upload(ana, "fornecedores", b"").status_code == 422
    assert ana.get("/referencias/cargas/999").status_code == 404
    assert ana.get("/referencias/cargas/abc").status_code == 404
    assert _aprovar(ana, 999).status_code == 404


def test_erros_por_linha_so_para_administradora(banco, ana, tmp_path):
    resposta = _upload(ana, "clientes_publicos", _fixture("clientes_publicos.dv_errado.csv"))
    carga_id = _carga_id(resposta)
    assert "Nenhuma linha rejeitada" not in ana.get(f"/referencias/cargas/{carga_id}").text
    leo = cliente_003(banco, tmp_path, "leo")
    pagina = leo.get(f"/referencias/cargas/{carga_id}")
    assert pagina.status_code == 200 and "restritos às administradoras" in pagina.text
    assert "Aprovar carga" not in pagina.text


def test_queda_exige_confirmacao(banco, ana):  # D003-15
    carga_id = _carga_id(_upload(ana, "clientes_publicos", _fixture("clientes_publicos.validos.csv")))
    assert _aprovar(ana, carga_id).status_code == 303
    poucas = b"\n".join(_fixture("clientes_publicos.validos.csv").splitlines()[:4]) + b"\n"
    nova = _carga_id(_upload(ana, "clientes_publicos", poucas))
    recusada = _aprovar(ana, nova, remover_ausentes="true")
    assert recusada.status_code == 422 and "Queda acima do limite" in recusada.text
    assert _vigentes(banco) == 20
    assert _aprovar(ana, nova, remover_ausentes="true", confirmar_queda="true").status_code == 303
    assert _vigentes(banco) == 3


def test_upload_grande_recusado_com_413(banco, ana):
    grande = b"cnpj,razao_social,regime,percentual_compras\n" + b"x" * (6 * 1024 * 1024)
    resposta = _upload(ana, "fornecedores", grande)
    assert resposta.status_code == 413
    assert consulta(banco, "SELECT count(*) AS n FROM referencia.carga")[0]["n"] == 0


def test_leitura_nao_envia_carga(banco, tmp_path):
    leo = cliente_003(banco, tmp_path, "leo")
    assert leo.get("/referencias/cargas").status_code == 403
    assert _upload(leo, "fornecedores", _fixture("fornecedores.csv")).status_code == 403
    assert leo.get("/referencias/pendencias").status_code == 403
    assert leo.get("/referencias/tabelas/clientes_publicos").status_code == 403
    assert consulta(banco, "SELECT count(*) AS n FROM referencia.carga")[0]["n"] == 0


def test_pendencias_e_tabela_para_administradora(banco, ana):  # CA003-12
    for tabela, nome in (
        ("clientes_publicos", "clientes_publicos.pendencias.csv"),
        ("fornecedores", "fornecedores.csv"),
    ):
        assert _aprovar(ana, _carga_id(_upload(ana, tabela, _fixture(nome)))).status_code == 303
    pend = ana.get("/referencias/pendencias")
    assert pend.status_code == 200 and "Cliente público sem esfera" in pend.text
    assert re.search(r'tabela__cel--numero">2<', pend.text)  # 2 clientes sem esfera
    tabela = ana.get("/referencias/tabelas/clientes_publicos?so_pendentes=1")
    assert tabela.status_code == 200 and "Prefeitura Fictícia de Teste 03" in tabela.text
    assert "Órgão Federal Fictício de Teste 01" not in tabela.text
    assert ana.get("/referencias/tabelas/fornecedores").status_code == 200
    assert ana.get("/referencias/tabelas/outra").status_code == 404


def _identificadores(nomes: list[tuple[str, str]]) -> set[str]:
    saida: set[str] = set()
    for tabela, nome in nomes:
        for r in csv_contrato.ler(tabela, _fixture(nome)).registros:
            saida |= {r["cnpj"], cnpj.formatar(r["cnpj"]), r["razao_social"]}
    return saida


def test_leitura_nao_ve_cnpj_nem_razao_social(banco, ana, tmp_path):  # privacidade (Princípio 4; D003-14)
    semear(banco)
    arquivos = [("clientes_publicos", "clientes_publicos.pendencias.csv"), ("fornecedores", "fornecedores.csv")]
    ids = [_carga_id(_upload(ana, t, _fixture(n))) for t, n in arquivos]
    for carga_id in ids:
        assert _aprovar(ana, carga_id).status_code == 303
    rejeitada = _carga_id(_upload(ana, "clientes_publicos", _fixture("clientes_publicos.dv_errado.csv")))
    proibidos = _identificadores([*arquivos, ("clientes_publicos", "clientes_publicos.validos.csv")])
    leo = cliente_003(banco, tmp_path, "leo")
    paginas = ["/referencias", "/mapa", "/perfil", *(f"/referencias/cargas/{i}" for i in [*ids, rejeitada])]
    for caminho in paginas:
        resposta = leo.get(caminho)
        assert resposta.status_code == 200, caminho
        vazou = sorted(p for p in proibidos if p in resposta.text)
        assert not vazou, f"{caminho} mostra dado individual: {vazou[:3]}"
