"""Filtro de relevância (004) sobre a semente da demo: feed, Descartados, detalhe, reclassificar e confirmar, pela
API que o React usa (as telas Jinja2 saíram em 20/12/2026, ADR-100), e os endereços antigos redirecionando ao React.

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
from tests.apoio.web import URL_BASE, ClienteWeb, app_de_teste
from tests.integracao.perfil_aux import RAIZ

pytestmark = pytest.mark.integracao


@pytest.fixture
def semeado(banco, tmp_path, monkeypatch):
    monkeypatch.chdir(RAIZ)
    monkeypatch.setenv("PAINEL_AMBIENTE", "demo")
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        with con.transaction():
            catalogo.sincronizar(con, RAIZ / "config" / "fontes.yaml", ator="teste", justificativa="carga de teste")
        demo.semear(
            con, ["004"], tempo.hoje_local(tempo.RelogioSistema()), armazenamento=Armazenamento(tmp_path / "arquivos")
        )
    return banco


def _cliente(banco, usuario="ana") -> ClienteWeb:
    c = ClienteWeb(app_de_teste(banco.url_app))
    assert c.entrar(usuario).status_code == 200
    return c


def _post(c: ClienteWeb, url: str, corpo: dict, *, csrf: bool = True):
    cabecalhos = {"Origin": URL_BASE, **({"X-CSRF-Token": c.csrf_token} if csrf else {})}
    return c.post(url, json=corpo, headers=cabecalhos)


def _titulos(itens: list[dict]) -> list[str]:
    return [i["titulo"] for i in itens]


def _id(prefixo: str) -> str:
    from painel.demo import etapa_004

    y = next(y for y in etapa_004.carregar_dados().itens if y.id.startswith(prefixo))
    return str(demo.id_demo("004", y.id))


def _vigente(banco, item_id):
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        return persistencia.vigente(con, item_id)


def test_enderecos_antigos_redirecionam_ao_react_com_a_consulta(semeado):
    """ADR-100 (20/12/2026): `/feed`, `/relevancia/descartados` e `/itens/{id}` só levam ao React, exigindo sessão."""
    c = _cliente(semeado, "leo")
    item = _id("06")
    casos = {
        "/feed": "/app/feed",
        "/feed?aba=mercado&tema=locacao&pagina=2": "/app/feed?aba=mercado&tema=locacao&pagina=2",
        "/relevancia/descartados": "/app/descartados",
        "/relevancia/descartados?pagina=2": "/app/descartados?pagina=2",
        f"/itens/{item}": f"/app/itens/{item}",
        f"/itens/{item.upper()}?msg=reclassificado": f"/app/itens/{item}?msg=reclassificado",
    }
    for origem, destino in casos.items():
        r = c.get(origem)
        assert (r.status_code, r.headers["location"]) == (303, destino), origem
    assert c.get("/itens/nao-e-uuid").status_code == 404
    anonima = ClienteWeb(c.app)
    for origem in ("/feed", "/relevancia/descartados", f"/itens/{item}"):
        r = anonima.get(origem)
        assert r.status_code == 303 and r.headers["location"].startswith("/app/entrar?destino="), origem
    # os formulários Jinja2 saíram: a decisão é só pela API
    v = _vigente(semeado, _id("12"))
    p = c.enviar(f"/relevancia/itens/{_id('12')}/confirmar-descarte", {"avaliacao_id": str(v["id"])})
    assert p.status_code in (404, 405)


def test_feed_governo_mercado_e_baixa_recolhida(semeado):
    c = _cliente(semeado)
    g = c.get("/api/feed")
    assert g.status_code == 200, g.text
    principais, baixa = _titulos(g.json()["principais"]), _titulos(g.json()["baixa"])
    texto = " | ".join(principais)
    assert "Resolução CAS/Suframa nº 912/2026" in texto  # alta pela trilha (fonte)
    assert any("Comunicado CGIBS nº 12/2026" in t for t in baixa)  # baixa, recolhida
    assert "Governo estuda crédito presumido" not in texto + " ".join(baixa)  # notícia só na aba mercado
    assert any(i["sugestao_ia"] for i in g.json()["principais"]) and any(
        i["presumidos"] for i in g.json()["principais"]
    )
    assert texto.index("Resolução CAS/Suframa") < texto.index("Resolução CGIBS nº 41/2026")  # alta antes de média
    m = c.get("/api/feed?aba=mercado")
    assert m.status_code == 200
    noticia = next(
        i for i in m.json()["principais"] + m.json()["baixa"] if "Governo estuda crédito presumido" in i["titulo"]
    )
    assert noticia["papel"] == "complementar" and noticia["ato_oficial"] == "buscando"  # sinal: buscar ato oficial
    assert c.get("/api/feed?tema=inexistente").status_code == 422
    assert c.get("/api/feed?pagina=abc").status_code == 422


def test_descartados_e_detalhe(semeado):  # CA004-09, CA004-16
    c = _cliente(semeado)
    r = c.get("/api/relevancia/descartados")
    assert r.status_code == 200
    sinalizados, descartados = r.json()["sinalizados"], r.json()["descartados"]
    s = next(x for x in sinalizados if "Ato Conjunto RFB/CGIBS nº 12/2026" in x["titulo"])  # sinalização no topo
    assert s["sinalizacao"]["regra"] == "RN22"
    assert any("Portaria RFB nº 9/2026" in x["titulo"] for x in descartados)
    assert any(x["motivo"] == "exclusao:combustiveis" for x in descartados)
    d = c.get(f"/api/itens/{_id('06')}")
    assert d.status_code == 200 and d.json()["item"]["motivo_codigo"] == "alteracao_vigencia_90d"
    assert c.get("/api/itens/nao-e-uuid").status_code == 404
    assert c.get("/api/itens/00000000-0000-0000-0000-000000000000").status_code == 404


def test_leitura_recebe_403_na_decisao(semeado):  # CA004-21
    c = _cliente(semeado, "leo")
    assert c.get("/api/relevancia/descartados").json()["sinalizados"]
    item = _id("12")
    v = _vigente(semeado, item)
    p = _post(
        c,
        f"/api/itens/{item}/confirmar-descarte",
        {"avaliacao_id": str(v["id"]), "justificativa": "Tentativa sem permissão."},
    )
    assert p.status_code == 403 and p.json()["erro"] == "perfil"
    p = _post(
        c,
        f"/api/itens/{item}/reclassificar",
        {"numero_base": v["numero"], "relevancia": "media", "justificativa": "Tentativa sem permissão."},
    )
    assert p.status_code == 403
    assert _vigente(semeado, item)["id"] == v["id"]


def test_confirmar_descarte(semeado):  # CA004-18
    c = _cliente(semeado)
    item = _id("12")
    v = _vigente(semeado, item)
    curta = _post(c, f"/api/itens/{item}/confirmar-descarte", {"avaliacao_id": str(v["id"]), "justificativa": "curta"})
    assert curta.status_code == 422 and "pelo menos 10" in curta.json()["campos"]["justificativa"]
    sem_csrf = _post(
        c,
        f"/api/itens/{item}/confirmar-descarte",
        {"avaliacao_id": str(v["id"]), "justificativa": "Emissão pelo Simples não interessa."},
        csrf=False,
    )
    assert sem_csrf.status_code == 403
    ok = _post(
        c,
        f"/api/itens/{item}/confirmar-descarte",
        {"avaliacao_id": str(v["id"]), "justificativa": "Emissão pelo Simples não interessa à ClearIT."},
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["mensagem"].startswith("Descarte confirmado")
    assert not any(x["item_id"] == item for x in c.get("/api/relevancia/descartados").json()["sinalizados"])
    de_novo = _post(
        c,
        f"/api/itens/{item}/confirmar-descarte",
        {"avaliacao_id": str(v["id"]), "justificativa": "Emissão pelo Simples não interessa à ClearIT."},
    )
    assert de_novo.status_code in (409, 422)


def test_reclassificar(semeado):  # CA004-10, CA004-19
    c = _cliente(semeado)
    item = _id("11")
    v = _vigente(semeado, item)
    url = f"/api/itens/{item}/reclassificar"
    sem = _post(c, url, {"numero_base": v["numero"], "relevancia": "media", "justificativa": ""})
    assert sem.status_code == 422 and "justificativa" in sem.json()["campos"]
    longa = _post(c, url, {"numero_base": v["numero"], "relevancia": "media", "justificativa": "x" * 1001})
    assert longa.status_code == 422 and "limite é 1000" in longa.json()["campos"]["justificativa"]
    antigo = _post(
        c,
        url,
        {"numero_base": v["numero"] + 5, "relevancia": "media", "justificativa": "Há contratos com distribuidora."},
    )
    assert antigo.status_code == 409
    ok = _post(
        c, url, {"numero_base": v["numero"], "relevancia": "media", "justificativa": "Há contratos com distribuidora."}
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["item"]["item"]["relevancia"] == "media"
    nova = _vigente(semeado, item)
    assert (nova["origem"], nova["relevancia_final"], nova["ator"]) == ("humano", "media", "ana")
    with nbanco.conectar(semeado.url_app, autocommit=True) as con:
        aud = con.execute(
            """SELECT perfil, item_id::text, sessao_id FROM nucleo.auditoria
                WHERE entidade = 'relevancia.avaliacao' AND operacao = 'nova_versao'"""
        ).fetchone()
    assert (aud["perfil"], aud["item_id"]) == ("administradora", item) and aud["sessao_id"] is not None
