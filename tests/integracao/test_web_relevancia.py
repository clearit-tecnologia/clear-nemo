"""Rotas da 004 (feed, Descartados, detalhe, reclassificar e confirmar) sobre a semente da demo.

CA004-09, 10, 16, 18, 19 e 21; D004-13 (Sugestão da IA só recomendação).
"""

from __future__ import annotations

import pytest

from painel import demo
from painel.coleta import catalogo
from painel.nucleo import banco as nbanco
from painel.nucleo import tempo
from painel.nucleo.arquivos import Armazenamento
from painel.relevancia import persistencia
from painel.web.rotas.feed import caminho_seguro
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
        demo.semear(con, ["004"], tempo.hoje_local(tempo.RelogioSistema()),
                    armazenamento=Armazenamento(tmp_path / "arquivos"))  # fmt: skip
    return banco


def _cliente(banco, usuario="ana") -> ClienteWeb:
    c = ClienteWeb(app_de_teste(banco.url_app))
    assert c.entrar(usuario).status_code == 303
    return c


def _id(prefixo: str) -> str:
    from painel.demo import etapa_004

    y = next(y for y in etapa_004.carregar_dados().itens if y.id.startswith(prefixo))
    return str(demo.id_demo("004", y.id))


def _vigente(banco, item_id):
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        return persistencia.vigente(con, item_id)


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [
        ("/itens/x?msg=1", "/itens/x?msg=1"),
        ("https://mal.example/", "/p"),
        ("//mal.example/", "/p"),
        ("/\\mal", "/p"),
        ("javascript:alert(1)", "/p"),
        (None, "/p"),
        ("/a\nb", "/p"),
    ],
)
def test_voltar_para_so_caminho_relativo(valor, esperado):
    assert caminho_seguro(valor, "/p") == esperado


def test_feed_governo_mercado_e_baixa_recolhida(semeado):
    c = _cliente(semeado)
    r = c.get("/feed")
    assert r.status_code == 200
    assert "Resolução CAS/Suframa nº 912/2026" in r.text  # alta pela trilha (fonte)
    assert "Comunicado CGIBS nº 12/2026" in r.text  # baixa, recolhida
    assert "Governo estuda crédito presumido" not in r.text  # notícia só na aba mercado
    assert "Sugestão da IA" in r.text and "Presumido" in r.text
    assert r.text.index("Resolução CAS/Suframa") < r.text.index("Resolução CGIBS nº 41/2026")  # alta antes de média
    m = c.get("/feed?aba=mercado")
    assert m.status_code == 200 and "Governo estuda crédito presumido" in m.text
    assert "Sinal: buscar ato oficial" in m.text
    assert c.get("/feed?tema=inexistente&pagina=abc").status_code == 200


def test_descartados_e_detalhe(semeado):  # CA004-09, CA004-16
    c = _cliente(semeado)
    r = c.get("/relevancia/descartados")
    assert r.status_code == 200
    assert "Ato Conjunto RFB/CGIBS nº 12/2026" in r.text and "RN22" in r.text  # sinalização no topo
    assert r.text.index("nº 12/2026") < r.text.index("Portaria RFB nº 9/2026")
    assert "exclusao:combustiveis" in r.text and "Confirmar descarte" in r.text
    d = c.get(f"/itens/{_id('06')}")
    assert d.status_code == 200 and "alteracao_vigencia_90d" in d.text and "Abrir fonte original" in d.text
    assert c.get("/itens/nao-e-uuid").status_code == 404
    assert c.get("/itens/00000000-0000-0000-0000-000000000000").status_code == 404


def test_leitura_ve_sem_botoes_e_post_e_negado(semeado):  # CA004-21
    c = _cliente(semeado, "leo")
    r = c.get("/relevancia/descartados")
    assert r.status_code == 200 and "RN22" in r.text and "Confirmar descarte" not in r.text
    item = _id("12")
    v = _vigente(semeado, item)
    p = c.enviar(f"/relevancia/itens/{item}/confirmar-descarte",
                 {"avaliacao_id": str(v["id"]), "justificativa": "Tentativa sem permissão."})  # fmt: skip
    assert p.status_code == 403
    assert _vigente(semeado, item)["id"] == v["id"]


def test_confirmar_descarte_pela_tela(semeado):  # CA004-18
    c = _cliente(semeado)
    item = _id("12")
    v = _vigente(semeado, item)
    dados = {"avaliacao_id": str(v["id"]), "justificativa": "curta", "voltar_para": "/relevancia/descartados"}
    curta = c.enviar(f"/relevancia/itens/{item}/confirmar-descarte", dados)
    assert curta.status_code == 422 and "pelo menos 10" in curta.text
    ok = c.enviar(f"/relevancia/itens/{item}/confirmar-descarte",
                  {"avaliacao_id": str(v["id"]), "justificativa": "Emissão pelo Simples não interessa à ClearIT.",
                   "voltar_para": "https://mal.example/"})  # fmt: skip
    assert ok.status_code == 303 and ok.headers["location"] == "/relevancia/descartados?msg=descarte_confirmado"
    r = c.get(ok.headers["location"])
    assert "Descarte confirmado" in r.text and "Sinalização de prazo: aguardando decisão" not in r.text


def test_reclassificar_pela_tela(semeado):  # CA004-10, CA004-19
    c = _cliente(semeado)
    item = _id("11")
    v = _vigente(semeado, item)
    sem = c.enviar(f"/relevancia/itens/{item}/reclassificar",
                   {"numero_base": str(v["numero"]), "relevancia": "media", "justificativa": ""})  # fmt: skip
    assert sem.status_code == 422 and "justificativa" in sem.text.lower()
    antigo = c.enviar(f"/relevancia/itens/{item}/reclassificar",
                      {"numero_base": str(v["numero"] + 5), "relevancia": "media",
                       "justificativa": "Há contratos com distribuidora."})  # fmt: skip
    assert antigo.status_code == 409
    ok = c.enviar(f"/relevancia/itens/{item}/reclassificar",
                  {"numero_base": str(v["numero"]), "relevancia": "media",
                   "justificativa": "Há contratos com distribuidora.", "voltar_para": f"/itens/{item}"})  # fmt: skip
    assert ok.status_code == 303 and ok.headers["location"] == f"/itens/{item}?msg=reclassificado"
    nova = _vigente(semeado, item)
    assert (nova["origem"], nova["relevancia_final"], nova["ator"]) == ("humano", "media", "ana")
    with nbanco.conectar(semeado.url_app, autocommit=True) as con:
        aud = con.execute(
            """SELECT perfil, item_id::text, sessao_id FROM nucleo.auditoria
                WHERE entidade = 'relevancia.avaliacao' AND operacao = 'nova_versao'"""
        ).fetchone()
    assert (aud["perfil"], aud["item_id"]) == ("administradora", item) and aud["sessao_id"] is not None
