"""Telas do Mapa de Benefícios (003-T12; CA003-06, CA003-07): Mapa, benefício, status e sugestões da IA."""

from __future__ import annotations

import uuid

import pytest

from painel.referencia import mapa
from tests.integracao.perfil_aux import conectar, consulta, criar_item, semear
from tests.integracao.web.apoio_003 import cliente_003, negados

IPI = "zfm_compra_revenda_ao_ipi"
TRECHO = "Fica extinto o benefício de IPI na compra de equipamentos para revenda na Amazônia Ocidental"


@pytest.fixture
def amb(banco, tmp_path):
    semear(banco)
    ana = cliente_003(banco, tmp_path)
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
    pagina = ana.get("/mapa")
    assert pagina.status_code == 200 and IPI in pagina.text and "Revisão" in pagina.text
    detalhe = ana.get(f"/mapa/beneficios/{IPI}")
    assert detalhe.status_code == 200 and "Mudar status" in detalhe.text and str(item) in detalhe.text
    assert ana.get("/mapa/beneficios/nao_existe").status_code == 404


def test_status_sem_evidencia_e_recusado(banco, amb):  # CA003-06
    ana, _ = amb
    resposta = ana.enviar(f"/mapa/beneficios/{IPI}/status", {"status": "extinto", "justificativa": "Norma nova"})
    assert resposta.status_code == 422
    assert "exige evidência de fonte oficial" in resposta.text
    assert _status(banco) == "em_duvida"


def test_status_com_evidencia_oficial(banco, amb):
    ana, item = amb
    resposta = ana.enviar(
        f"/mapa/beneficios/{IPI}/status",
        {
            "status": "extinto",
            "justificativa": "Art. 2º da norma",
            "evidencia_item_id": str(item),
            "evidencia_trecho": TRECHO,
        },
    )
    assert resposta.status_code == 303, resposta.text
    assert resposta.headers["location"] == f"/mapa/beneficios/{IPI}?msg=status_alterado"
    assert _status(banco) == "extinto"
    [aud] = consulta(banco, "SELECT ator, origem FROM nucleo.auditoria WHERE operacao = 'mudar_status'")
    assert aud == {"ator": "ana", "origem": "web"}
    historico = ana.get(f"/mapa/beneficios/{IPI}?msg=status_alterado")
    assert "Status do benefício alterado" in historico.text and "Art. 2º da norma" in historico.text


def test_erros_de_formulario_do_status(banco, amb):
    ana, item = amb
    url = f"/mapa/beneficios/{IPI}/status"
    base = {
        "justificativa": "teste",
        "evidencia_item_id": str(item),
        "evidencia_trecho": "trecho que não existe no texto",
    }
    assert ana.enviar(url, base | {"status": "revogado"}).status_code == 422
    assert ana.enviar(url, base | {"status": "extinto", "evidencia_item_id": "xyz"}).status_code == 422
    nao_achou = ana.enviar(url, base | {"status": "extinto"})
    assert nao_achou.status_code == 422 and "não foi encontrado" in nao_achou.text
    subst = ana.enviar(url, base | {"status": "substituido", "substituido_por": "nao_existe"})
    assert subst.status_code == 422 and "substituto inexistente" in subst.text
    assert ana.enviar("/mapa/beneficios/nao_existe/status", base | {"status": "extinto"}).status_code == 404
    assert _status(banco) == "em_duvida"


def test_leitura_nao_altera_o_mapa(banco, amb, tmp_path):
    _, item = amb
    sid = _sugerir(banco, item)
    leo = cliente_003(banco, tmp_path, "leo")
    pagina = leo.get("/mapa")
    assert pagina.status_code == 200 and "/decisao" not in pagina.text
    dados = {"status": "extinto", "justificativa": "x", "evidencia_item_id": str(item), "evidencia_trecho": TRECHO}
    assert leo.enviar(f"/mapa/beneficios/{IPI}/status", dados).status_code == 403
    assert leo.enviar(f"/mapa/sugestoes/{sid}/decisao", {"decisao": "aceitar", "justificativa": "x"}).status_code == 403
    assert _status(banco) == "em_duvida"
    assert len(negados(banco, "leo")) == 2


def test_aceitar_sugestao(banco, amb):  # CA003-07
    ana, item = amb
    sid = _sugerir(banco, item)
    pagina = ana.get("/mapa")
    assert f"/mapa/sugestoes/{sid}/decisao" in pagina.text and "Ato de teste" in pagina.text
    dados = {
        "decisao": "aceitar",
        "justificativa": "Conferido pelo fiscal",
        "evidencia_item_id": str(item),
        "evidencia_trecho": TRECHO,
    }
    resposta = ana.enviar(f"/mapa/sugestoes/{sid}/decisao", dados)
    assert resposta.status_code == 303, resposta.text
    assert resposta.headers["location"] == "/mapa?msg=sugestao_aceita"
    assert _status(banco) == "extinto"
    de_novo = ana.enviar(f"/mapa/sugestoes/{sid}/decisao", dados)
    assert de_novo.status_code == 409 and "já foi decidida" in de_novo.text


def test_recusar_sugestao_e_erros(banco, amb):
    ana, item = amb
    sid = _sugerir(banco, item)
    sem_justificativa = ana.enviar(f"/mapa/sugestoes/{sid}/decisao", {"decisao": "recusar"})
    assert sem_justificativa.status_code == 422 and "Informe a justificativa" in sem_justificativa.text
    assert (
        ana.enviar(f"/mapa/sugestoes/{uuid.uuid4()}/decisao", {"decisao": "recusar", "justificativa": "x"}).status_code
        == 404
    )
    assert (
        ana.enviar("/mapa/sugestoes/nao-e-uuid/decisao", {"decisao": "recusar", "justificativa": "x"}).status_code
        == 404
    )
    resposta = ana.enviar(
        f"/mapa/sugestoes/{sid}/decisao", {"decisao": "recusar", "justificativa": "Trata de outro regime"}
    )
    assert resposta.status_code == 303 and resposta.headers["location"] == "/mapa?msg=sugestao_recusada"
    assert _status(banco) == "em_duvida"
    assert consulta(banco, "SELECT count(*) AS n FROM referencia.sugestao_pendente")[0]["n"] == 0
