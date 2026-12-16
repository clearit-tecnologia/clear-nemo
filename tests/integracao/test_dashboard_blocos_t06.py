"""Blocos Zona Franca, Plano de ação e Descartados (spec 008 CA008-03, CA008-06, §5.1 item 7; T06) sobre a
semente 003 → 004 → 005 → 006 → 008: Mapa versão 0, o item da Suframa da 004, as ações da 006 em quatro status
(uma atrasada) e os descartados da 004 (um com sinalização de prazo)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from painel import demo
from painel.coleta import catalogo
from painel.dashboard import servico
from painel.demo import etapa_004
from painel.nucleo import banco as nbanco
from painel.nucleo import tempo
from painel.nucleo.arquivos import Armazenamento
from painel.nucleo.tempo import RelogioFalso
from painel.revisao import ordem as ordem_006
from tests.apoio.web import INICIO, ClienteWeb, app_de_teste
from tests.integracao.perfil_aux import RAIZ

pytestmark = pytest.mark.integracao

HOJE = tempo.hoje_local(RelogioFalso(INICIO))
SUFRAMA = "Resolução CAS/Suframa nº 912/2026"
ACOMPANHANTE_DEMO = "admin.demo"  # dados/006.yaml


@pytest.fixture
def semeado(banco, tmp_path, monkeypatch):
    monkeypatch.chdir(RAIZ)
    monkeypatch.setenv("PAINEL_AMBIENTE", "demo")
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        with con.transaction():
            catalogo.sincronizar(con, RAIZ / "config" / "fontes.yaml", ator="teste", justificativa="carga de teste")
        demo.semear(con, ["006", "008"], HOJE, armazenamento=Armazenamento(tmp_path / "arquivos"))
    return banco


def _cliente(banco, usuario: str = "ana") -> ClienteWeb:
    c = ClienteWeb(app_de_teste(banco.url_app))
    assert c.entrar(usuario).status_code == 303
    return c


# ---- Zona Franca --------------------------------------------------------------------------------------------


def test_ca008_03_mapa_v0_em_duvida_e_item_da_suframa(semeado):
    with nbanco.conectar(semeado.url_app, autocommit=True) as con:
        zf = servico.zona_franca(con)
        pagina = servico.montar_zona_franca(con, hoje=HOJE)
    assert sorted(b.tributo for b in zf.beneficios) == ["Cofins", "ICMS", "IPI", "PIS"]
    assert {b.status_rotulo for b in zf.beneficios} == {"Em dúvida"}
    assert all(b.href.startswith("/mapa/beneficios/") for b in zf.beneficios)
    suframa = next(i for i in zf.itens if i.titulo.startswith(SUFRAMA))
    assert suframa.href == f"/itens/{suframa.item_id}"
    assert zf.total_sugestoes >= 1 and zf.sugestoes[0].beneficio_nome.startswith("IPI")
    # toda contagem leva à lista dos mesmos itens (§5.2)
    assert len(pagina.itens) == zf.total_itens and len(pagina.alteracoes) == zf.total_alteracoes
    assert all(i.relevancia != "nao_se_aplica" for i in pagina.itens)

    c = _cliente(semeado, "leo")
    bloco = c.get("/api/dashboard").json()["zona_franca"]
    assert bloco["total_itens"] == zf.total_itens and bloco["href_itens"] == "/zona-franca"
    assert bloco["href_mapa"] == "/mapa" and {b["status_rotulo"] for b in bloco["beneficios"]} == {"Em dúvida"}
    assert any(i["titulo"].startswith(SUFRAMA) for i in bloco["itens"])
    r = c.get("/api/zona-franca")
    assert r.status_code == 200, r.text
    assert any(i["titulo"].startswith(SUFRAMA) for i in r.json()["itens"])


# ---- Plano de ação --------------------------------------------------------------------------------------------


def test_ca008_06_status_prazo_atrasada_e_ordem_da_006(semeado, monkeypatch):
    chamadas = []
    original = ordem_006.ordenar

    def espia(*args, **kwargs):
        saida = original(*args, **kwargs)
        chamadas.append([p.acao_id for p in saida])
        return saida

    monkeypatch.setattr(ordem_006, "ordenar", espia)
    with nbanco.conectar(semeado.url_app, autocommit=True) as con:
        pl = servico.plano_acao(con, SimpleNamespace(ator="ana"), HOJE)
    assert chamadas, "a 008 tem de usar a ordem sugerida da 006"
    assert [a.acao_id for a in pl.acoes] == chamadas[-1][: pl.limite]
    assert pl.acoes[0].comece_por_aqui and sum(a.comece_por_aqui for a in pl.acoes) == 1
    assert pl.por_status["concluida"] >= 1 and pl.por_status["cancelada"] >= 1
    assert {a.status for a in pl.acoes} == {"a_fazer", "em_andamento"}
    atrasada = next(a for a in pl.acoes if a.atrasada)
    assert atrasada.status == "em_andamento" and pl.atrasadas >= 1
    assert all(a.executor for a in pl.acoes)

    api = _cliente(semeado).get("/api/dashboard").json()["plano_acao"]
    assert [a["acao_id"] for a in api["acoes"]] == [a.acao_id for a in pl.acoes]
    assert api["acoes"][0]["comece_por_aqui"] and api["atrasadas"] == pl.atrasadas
    linha = next(a for a in api["acoes"] if a["acao_id"] == atrasada.acao_id)
    assert linha["atrasada"] and linha["prazo"] == atrasada.prazo.isoformat()


def test_minhas_acoes(semeado):
    with nbanco.conectar(semeado.url_app, autocommit=True) as con:
        minhas = servico.plano_acao(con, SimpleNamespace(ator=ACOMPANHANTE_DEMO), HOJE)
        outra = servico.plano_acao(con, SimpleNamespace(ator="ana"), HOJE)
    assert minhas.total_minhas == minhas.total_abertas > 0
    assert minhas.href_minhas == f"/acoes?acompanhante={ACOMPANHANTE_DEMO}"
    assert outra.minhas == [] and outra.href_minhas is None
    api = _cliente(semeado).get("/api/dashboard").json()["plano_acao"]  # ana não acompanha nenhuma ação
    assert api["minhas"] == [] and api["total_minhas"] == 0 and api["href_minhas"] is None


def test_sem_visao_de_acoes_o_bloco_avisa(semeado, monkeypatch):
    monkeypatch.setattr(servico.consultas, "existe_acoes", lambda con: False)
    with nbanco.conectar(semeado.url_app, autocommit=True) as con:
        pl = servico.plano_acao(con, SimpleNamespace(ator="ana"), HOJE)
    assert pl.acoes == [] and pl.aviso == servico.AVISO_SEM_ACOES


# ---- Descartados -----------------------------------------------------------------------------------------------


def test_descartados_contagem_e_sinalizacao_sem_botoes(semeado):
    with nbanco.conectar(semeado.url_app, autocommit=True) as con:
        ds = servico.descartados(con, HOJE)
        total = con.execute("SELECT count(*) AS n FROM relevancia.descartados").fetchone()["n"]
    assert ds.total == total > 0
    assert ds.total_sinalizados >= 1 and ds.sinalizados[0].data is not None
    assert ds.sinalizados[0].href.startswith("/itens/")
    for usuario in ("ana", "leo"):
        bloco = _cliente(semeado, usuario).get("/api/dashboard").json()["descartados"]
        assert bloco["total"] == total and bloco["total_sinalizados"] == ds.total_sinalizados
        assert bloco["href"] == "/relevancia/descartados"  # decidir é na aba da 004
        assert all(s["href"].startswith("/itens/") for s in bloco["sinalizados"])


def test_sem_sessao(semeado):
    c = ClienteWeb(app_de_teste(semeado.url_app))
    assert c.get("/api/zona-franca").status_code == 401


def test_semente_004_tem_item_da_suframa():
    """Guarda do cenário: o CA008-03 depende do item da Suframa na semente da 004."""
    dados = etapa_004.carregar_dados(etapa_004.DADOS)
    assert any(i.fonte == "suframa-resolucoes-cas" and i.titulo.startswith(SUFRAMA) for i in dados.itens)
