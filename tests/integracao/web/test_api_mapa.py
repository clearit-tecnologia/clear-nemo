"""API do Mapa de Benefícios (003; CA003-06, CA003-07): Mapa, benefício, status e sugestões da IA em JSON, com as
mesmas regras da tela (`test_mapa.py`): permissão (leitura × administradora), CSRF no cabeçalho, 409 na sugestão já
decidida e 422 com `campos`."""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest

from painel.nucleo.arquivos import Armazenamento
from painel.referencia import mapa
from painel.web.api import esquemas
from tests.apoio.web import URL_BASE, ClienteWeb, app_de_teste
from tests.integracao.perfil_aux import conectar, consulta, criar_item, semear
from tests.integracao.web.apoio_003 import negados

# PRESUMIDO(fis-d003-justificativa-10): o mínimo de 10 caracteres da 004/006 vale também para a 003
MSG_MINIMO = "A justificativa precisa de pelo menos 10 caracteres."

IPI = "zfm_compra_revenda_ao_ipi"
TRECHO = "Fica extinto o benefício de IPI na compra de equipamentos para revenda na Amazônia Ocidental"


def _cliente(banco, tmp_path: Path, usuario: str = "ana") -> ClienteWeb:
    app = app_de_teste(banco.url_app)
    app.state.armazenamento = Armazenamento(tmp_path / "arquivos")
    c = ClienteWeb(app)
    assert c.entrar(usuario).status_code in (200, 303)
    return c


def _post(c: ClienteWeb, url: str, corpo: dict, *, csrf: bool = True):
    cabecalhos = {"Origin": URL_BASE}
    if csrf:
        cabecalhos["X-CSRF-Token"] = c.csrf_token
    return c.post(url, json=corpo, headers=cabecalhos)


@pytest.fixture
def amb(banco, tmp_path):
    semear(banco)
    ana = _cliente(banco, tmp_path)
    with conectar(banco) as con:
        item = criar_item(con, ana.app.state.armazenamento)
    return ana, item


def _status(banco, codigo=IPI) -> str:
    return consulta(banco, "SELECT status FROM referencia.beneficio_vigente WHERE codigo = %s", codigo)[0]["status"]


def _sugerir(banco, item, status="extinto") -> uuid.UUID:
    with conectar(banco) as con:
        return mapa.registrar_sugestao(
            con, beneficio_codigo=IPI, status_sugerido=status, trecho=TRECHO, diagnostico_id=None, item_id=item
        )


def test_ver_mapa_e_beneficio(banco, amb):
    ana, item = amb
    r = ana.get("/api/mapa")
    assert r.status_code == 200, r.text
    m = esquemas.PaginaMapa.model_validate(r.json())
    ipi = next(b for b in m.beneficios if b.codigo == IPI)
    assert ipi.status == "em_duvida" and ipi.status_rotulo == "Em dúvida" and ipi.href == f"/mapa/beneficios/{IPI}"
    assert ipi.sem_extracao is False and m.revisao >= 0 and len(m.sha256) == 64 and m.pode_alterar
    assert [(o.valor, o.rotulo, o.tom) for o in m.status_opcoes] == [
        ("mantido", "Mantido", "ok"),
        ("alterado", "Alterado", "aviso"),
        ("extinto", "Extinto", "erro"),
        ("substituido", "Substituído", "info"),
        ("em_duvida", "Em dúvida", "neutro"),
    ]
    assert {p.id for p in m.presumidos} == {"003-d006-beneficios", "003-d011-trecho"} and m.sugestoes == []
    r = ana.get(f"/api/mapa/beneficios/{IPI}")
    assert r.status_code == 200, r.text
    d = esquemas.DetalheBeneficio.model_validate(r.json())
    assert d.beneficio.codigo == IPI and d.pode_alterar and item in {i.id for i in d.itens_oficiais}
    assert IPI not in {s.codigo for s in d.substitutos} and d.substitutos
    assert d.limites.evidencia_trecho == 2000 and d.limites.base_legal == 500 and d.historico[0].vigente
    assert ana.get("/api/mapa/beneficios/nao_existe").json()["erro"] == "nao_encontrado"


def test_status_sem_evidencia_e_recusado(banco, amb):  # CA003-06
    ana, _ = amb
    r = _post(ana, f"/api/mapa/beneficios/{IPI}/status", {"status": "extinto", "justificativa": "Norma nova"})
    assert r.status_code == 422
    assert any("exige evidência de fonte oficial" in v for v in r.json()["campos"].values())
    assert _status(banco) == "em_duvida"


def test_status_com_evidencia_oficial(banco, amb):
    ana, item = amb
    corpo = {
        "status": "extinto",
        "justificativa": "Art. 2º da norma",
        "evidencia_item_id": str(item),
        "evidencia_trecho": TRECHO,
    }
    assert _post(ana, f"/api/mapa/beneficios/{IPI}/status", corpo, csrf=False).json()["erro"] == "csrf"
    r = _post(ana, f"/api/mapa/beneficios/{IPI}/status", corpo)
    assert r.status_code == 200, r.text
    res = esquemas.ResultadoBeneficio.model_validate(r.json())
    assert res.mensagem == "Status do benefício alterado; a revisão do Mapa foi atualizada."
    assert res.beneficio.beneficio.status == "extinto" and "Art. 2º da norma" in (
        res.beneficio.historico[0].justificativa or ""
    )
    assert _status(banco) == "extinto"
    [aud] = consulta(banco, "SELECT ator, origem FROM nucleo.auditoria WHERE operacao = 'mudar_status'")
    assert aud == {"ator": "ana", "origem": "web"}


def test_erros_do_corpo_do_status(banco, amb):
    ana, item = amb
    url = f"/api/mapa/beneficios/{IPI}/status"
    base = {
        "justificativa": "Teste de validação",
        "evidencia_item_id": str(item),
        "evidencia_trecho": "trecho que não existe no texto",
    }
    r = _post(ana, url, base | {"status": "revogado"})
    assert r.status_code == 422 and r.json()["campos"] == {"status": "Escolha um status da lista."}
    r = _post(ana, url, base | {"status": "extinto", "evidencia_item_id": "xyz"})
    assert r.status_code == 422 and set(r.json()["campos"]) == {"evidencia_item_id"}
    r = _post(ana, url, base | {"status": "extinto"})
    assert r.status_code == 422 and "não foi encontrado" in r.json()["campos"]["evidencia_trecho"]
    r = _post(ana, url, base | {"status": "substituido", "substituido_por": "nao_existe"})
    assert r.status_code == 422 and r.json()["campos"] == {
        "substituido_por": "Benefício substituto inexistente no Mapa."
    }
    r = _post(ana, url, base | {"status": "extinto", "evidencia_trecho": "x" * 2001, "base_legal": "y" * 501})
    assert r.status_code == 422 and set(r.json()["campos"]) == {"evidencia_trecho", "base_legal"}
    r = _post(ana, url, base | {"status": "extinto", "outro": 1})
    assert r.status_code == 422 and set(r.json()["campos"]) == {"outro"}
    r = _post(ana, url, base | {"status": "extinto", "justificativa": " "})
    assert r.json()["campos"] == {"justificativa": "Informe a justificativa (obrigatória)."}
    r = _post(ana, url, base | {"status": "extinto", "justificativa": "Norma 123"})  # fis-d003-justificativa-10
    assert r.json()["campos"]["justificativa"] == MSG_MINIMO
    assert _post(ana, "/api/mapa/beneficios/nao_existe/status", base | {"status": "extinto"}).status_code == 404
    assert _status(banco) == "em_duvida"


def test_leitura_nao_altera_o_mapa(banco, amb, tmp_path):
    _, item = amb
    sid = _sugerir(banco, item)
    leo = _cliente(banco, tmp_path, "leo")
    r = leo.get("/api/mapa")
    assert r.status_code == 200 and r.json()["pode_alterar"] is False and len(r.json()["sugestoes"]) == 1
    assert leo.get(f"/api/mapa/beneficios/{IPI}").json()["pode_alterar"] is False
    dados = {
        "status": "extinto",
        "justificativa": "Motivo teste",
        "evidencia_item_id": str(item),
        "evidencia_trecho": TRECHO,
    }
    r = _post(leo, f"/api/mapa/beneficios/{IPI}/status", dados)
    assert r.status_code == 403 and r.json()["erro"] == "perfil"
    r = _post(leo, f"/api/mapa/sugestoes/{sid}/decisao", {"decisao": "aceitar", "justificativa": "Motivo teste"})
    assert r.status_code == 403 and r.json()["erro"] == "perfil"
    assert _status(banco) == "em_duvida"
    assert {a["entidade_id"] for a in negados(banco, "leo")} == {
        "POST /mapa/beneficios/{codigo}/status",
        "POST /mapa/sugestoes/{sugestao_id}/decisao",
    }


def test_aceitar_sugestao(banco, amb):  # CA003-07
    ana, item = amb
    sid = _sugerir(banco, item)
    [s] = ana.get("/api/mapa").json()["sugestoes"]
    assert s["id"] == str(sid) and s["item_id"] == str(item) and s["trecho"] == TRECHO
    assert s["status_rotulo"] == "Extinto" and s["beneficio_href"] == f"/mapa/beneficios/{IPI}"
    assert s["item_titulo"] == "Ato de teste" or "Ato de teste" in (s["item_titulo"] or "")
    dados = {
        "decisao": "aceitar",
        "justificativa": "Conferido pelo fiscal",
        "evidencia_item_id": s["item_id"],
        "evidencia_trecho": s["trecho"],
    }
    assert _post(ana, f"/api/mapa/sugestoes/{sid}/decisao", dados, csrf=False).json()["erro"] == "csrf"
    r = _post(ana, f"/api/mapa/sugestoes/{sid}/decisao", dados)
    assert r.status_code == 200, r.text
    res = esquemas.ResultadoMapa.model_validate(r.json())
    assert res.mensagem == "Sugestão aceita; o status do benefício foi alterado." and res.mapa.sugestoes == []
    assert _status(banco) == "extinto"
    de_novo = _post(ana, f"/api/mapa/sugestoes/{sid}/decisao", dados)
    assert de_novo.status_code == 409 and "já foi decidida" in de_novo.json()["mensagem"]


def test_recusar_sugestao_e_erros(banco, amb):
    ana, item = amb
    sid = _sugerir(banco, item)
    url = f"/api/mapa/sugestoes/{sid}/decisao"
    r = _post(ana, url, {"decisao": "recusar", "justificativa": ""})
    assert r.status_code == 422 and r.json()["campos"] == {"justificativa": "Informe a justificativa (obrigatória)."}
    r = _post(ana, url, {"decisao": "recusar", "justificativa": "Não serve"})  # PRESUMIDO(fis-d003-justificativa-10)
    assert r.status_code == 422 and r.json()["campos"] == {"justificativa": MSG_MINIMO}
    r = _post(ana, url, {"decisao": "talvez", "justificativa": "Motivo teste"})
    assert r.status_code == 422 and r.json()["campos"] == {"decisao": "Escolha aceitar ou recusar a sugestão."}
    corpo = {"decisao": "recusar", "justificativa": "Motivo teste"}
    assert _post(ana, f"/api/mapa/sugestoes/{uuid.uuid4()}/decisao", corpo).status_code == 404
    assert _post(ana, "/api/mapa/sugestoes/nao-e-uuid/decisao", corpo).status_code == 404
    r = _post(ana, url, {"decisao": "recusar", "justificativa": "Trata de outro regime"})
    assert r.status_code == 200, r.text
    assert r.json()["mensagem"] == "Sugestão recusada; o status do benefício não mudou."
    assert _status(banco) == "em_duvida"
    assert consulta(banco, "SELECT count(*) AS n FROM referencia.sugestao_pendente")[0]["n"] == 0
