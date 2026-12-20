"""Página do item e original arquivado (spec 008 CA008-08, ADR-92; T07) sobre a semente 004 → 005 → 008.

Todo item leva a `/itens/{id}`; a página mostra a URL da fonte, o hash e a data de captura de cada versão e o
diagnóstico. `GET /itens/{id}/versoes/{versao_id}/original` só serve versão do próprio item, com `nosniff`; HTML vai
como anexo e com CSP `sandbox`; PDF abre na aba. A semente arquiva o original fictício (texto puro) dos itens oficiais
(fis-d008-visualizador-texto); o teste arquiva mais um documento com duas versões, mais recentes que ele.
"""

from __future__ import annotations

import pytest

from painel import demo
from painel.coleta import catalogo
from painel.dashboard import origem
from painel.demo import etapa_008, id_demo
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
MANCHETE = str(id_demo("004", "03-noticia-credito-presumido-zfm"))  # complementar: sem documento
URL_T07 = f"https://demo.invalid/t07/{ALTA}"
HTML = b"<html><body><script>alert('portal')</script>Resolu\xc3\xa7\xc3\xa3o CGIBS</body></html>"
PDF = b"%PDF-1.4\n% documento fict\xc3\xadcio da T07\n%%EOF\n"


@pytest.fixture
def arquivado(banco, tmp_path, monkeypatch):
    """Semente 008 + duas versões arquivadas do item `alta` (1: PDF, 2: HTML). Devolve (banco, {numero: versao_id})."""
    monkeypatch.chdir(RAIZ)
    monkeypatch.setenv("PAINEL_AMBIENTE", "demo")
    monkeypatch.setenv("PAINEL_ARQUIVOS_DIR", str(tmp_path / "arquivos"))
    arm = Armazenamento(tmp_path / "arquivos")
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        with con.transaction():
            catalogo.sincronizar(con, RAIZ / "config" / "fontes.yaml", ator="teste", justificativa="carga de teste")
        demo.semear(con, ["008"], HOJE, armazenamento=arm)
    with nbanco.conectar(banco.url_admin, autocommit=True) as con, con.transaction():
        cap = con.execute("SELECT captura_id FROM coleta.item WHERE id = %s", (ALTA,)).fetchone()["captura_id"]
        doc = con.execute(
            "INSERT INTO coleta.documento (url, item_id) VALUES (%s, %s) RETURNING id",
            (URL_T07, ALTA),
        ).fetchone()["id"]
        versoes = {}
        for numero, conteudo, tipo in ((1, PDF, "application/pdf"), (2, HTML, "text/html; charset=utf-8")):
            sha = arm.salvar(con, conteudo, tipo_mime=tipo, nome_original=f"resolucao-47-v{numero}")
            versoes[numero] = con.execute(
                """INSERT INTO coleta.documento_versao (documento_id, numero, sha256, captura_id, capturado_em)
                   VALUES (%s, %s, %s, %s, now() + make_interval(days => %s)) RETURNING id""",
                (doc, numero, sha, cap, numero),
            ).fetchone()["id"]
    return banco, versoes


def _cliente(banco, usuario: str = "leo") -> ClienteWeb:
    c = ClienteWeb(app_de_teste(banco.url_app))
    assert c.entrar(usuario).status_code == 200
    return c


def test_ca008_08_pagina_do_item_mostra_versoes_hash_captura_e_diagnostico(arquivado):
    banco, versoes = arquivado
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        o = origem.origem(con, ALTA)
    assert [(v.url, v.numero) for v in o.versoes][:2] == [(URL_T07, 2), (URL_T07, 1)]  # a mais recente primeiro
    assert o.versoes[2].url.startswith("https://demo.invalid/cgibs-resolucoes/")  # o original fictício da semente
    assert o.versoes[0].href_original == f"/itens/{ALTA}/versoes/{versoes[2]}/original"
    assert not o.versoes[0].exibivel and o.versoes[1].exibivel

    c = _cliente(banco)  # a página do item é a do React (a Jinja2 saiu em 20/12/2026, ADR-100): confere a API
    assert c.get(f"/itens/{ALTA}").headers["location"] == f"/app/itens/{ALTA}"
    api = c.get(f"/api/itens/{ALTA}").json()["origem"]
    assert [(v["sha256"], v["href_original"], v["exibivel"]) for v in api["versoes"]] == [
        (v.sha256, v.href_original, v.exibivel) for v in o.versoes
    ]
    assert (api["diagnostico"] or {}).get("href") == (o.diagnostico.href if o.diagnostico else None)
    assert [v["numero"] for v in api["versoes"]] == [2, 1, 1]
    assert api["versoes"][0]["sha256"] == o.versoes[0].sha256 and api["versoes"][0]["capturado_em"]


def test_item_sem_documento_explica(arquivado):
    banco, _ = arquivado
    d = _cliente(banco).get(f"/api/itens/{MANCHETE}").json()
    assert d["origem"]["versoes"] == [] and d["url_documento"] is None  # o React mostra "Sem documento arquivado"


def test_original_html_vai_como_anexo_com_sandbox_e_nosniff(arquivado):
    banco, versoes = arquivado
    r = _cliente(banco).get(f"/itens/{ALTA}/versoes/{versoes[2]}/original")
    assert r.status_code == 200 and r.content == HTML
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["content-disposition"].startswith("attachment;")
    politicas = r.headers.get_list("content-security-policy")
    assert any(p.startswith("sandbox") for p in politicas)  # a da rota…
    assert any("frame-ancestors 'none'" in p for p in politicas)  # …e a padrão, as duas valem
    assert r.headers["cache-control"] == "no-store"


def test_original_pdf_abre_na_aba(arquivado):
    banco, versoes = arquivado
    r = _cliente(banco).get(f"/itens/{ALTA}/versoes/{versoes[1]}/original")
    assert r.status_code == 200 and r.content == PDF
    assert r.headers["content-type"] == "application/pdf"
    assert r.headers["content-disposition"].startswith("inline;")
    assert r.headers["x-content-type-options"] == "nosniff"


def test_versao_de_outro_item_ou_inexistente_da_404(arquivado):
    banco, versoes = arquivado
    c = _cliente(banco)
    assert c.get(f"/itens/{SEM_VIGENCIA}/versoes/{versoes[2]}/original").status_code == 404  # não é deste item
    assert c.get(f"/itens/{ALTA}/versoes/999999999/original").status_code == 404
    assert c.get(f"/itens/{ALTA}/versoes/{2**63}/original").status_code == 404  # fora do bigint
    assert c.get(f"/itens/nao-e-uuid/versoes/{versoes[2]}/original").status_code == 404


def test_arquivo_ausente_no_armazenamento_da_404_e_loga(arquivado, tmp_path, caplog):
    banco, versoes = arquivado
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        sha = origem.versao_do_item(con, ALTA, versoes[1])["sha256"]
    Armazenamento(tmp_path / "arquivos").caminho(sha).unlink()
    assert _cliente(banco).get(f"/itens/{ALTA}/versoes/{versoes[1]}/original").status_code == 404
    assert any("original arquivado ausente" in r.getMessage() for r in caplog.records)


def test_sem_sessao_nao_serve_o_original(arquivado):
    banco, versoes = arquivado
    r = ClienteWeb(app_de_teste(banco.url_app)).get(f"/itens/{ALTA}/versoes/{versoes[2]}/original")
    assert r.status_code in (303, 401) and HTML not in r.content
