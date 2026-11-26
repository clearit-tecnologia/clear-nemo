"""Sugestões da IA para o Mapa ficam pendentes até decisão de administradora (CA003-07, Princípio 3)."""

from __future__ import annotations

import uuid

import pytest

from painel.nucleo.arquivos import Armazenamento
from painel.referencia import mapa
from painel.referencia.acesso import AcessoNegado
from tests.integracao.perfil_aux import ADMS, conectar, consulta, criar_item, semear

IPI = "zfm_compra_revenda_ao_ipi"
TRECHO = "Fica extinto o benefício de IPI na compra de equipamentos para revenda na Amazônia Ocidental"


@pytest.fixture
def amb(banco, tmp_path):
    semear(banco)
    arm = Armazenamento(tmp_path / "arquivos")
    with conectar(banco) as con:
        item = criar_item(con, arm)
    return arm, item


def _sugerir(banco, item, *, codigo=IPI, status="extinto", trecho=TRECHO):
    with conectar(banco) as con, con.transaction():  # na transação do diagnóstico (005)
        return mapa.registrar_sugestao(
            con,
            beneficio_codigo=codigo,
            status_sugerido=status,
            trecho=trecho,
            diagnostico_id=uuid.uuid4(),
            item_id=item,
        )


def _decidir(banco, arm, sid, decisao, **kw):
    kw.setdefault("ator", "bianca")
    kw.setdefault("justificativa", "Avaliado pelo fiscal")
    with conectar(banco) as con:
        mapa.decidir_sugestao(con, arm, sugestao_id=sid, decisao=decisao, administradoras=ADMS, **kw)


def _status(banco, codigo=IPI):
    return consulta(banco, "SELECT status FROM referencia.beneficio_vigente WHERE codigo = %s", codigo)[0]["status"]


def _pendentes(banco):
    return consulta(banco, "SELECT id, beneficio_codigo, status_sugerido FROM referencia.sugestao_pendente")


def test_sugestao_nao_muda_status_e_fica_pendente(banco, amb):  # CA003-07
    _, item = amb
    sid = _sugerir(banco, item)
    assert _status(banco) == "em_duvida"
    assert _pendentes(banco) == [{"id": sid, "beneficio_codigo": IPI, "status_sugerido": "extinto"}]
    assert consulta(banco, "SELECT revisao FROM referencia.mapa_revisao")[0]["revisao"] == 4
    ev = consulta(banco, "SELECT payload FROM nucleo.evento WHERE tipo = 'mapa.sugestao_registrada'")
    assert ev == [{"payload": {"sugestao_id": str(sid), "beneficio_codigo": IPI, "status_sugerido": "extinto"}}]


def test_codigo_desconhecido(banco, amb):  # CA003-07
    _, item = amb
    with pytest.raises(mapa.BeneficioInexistente):
        _sugerir(banco, item, codigo="nao_existe")
    with pytest.raises(mapa.MapaInvalido):
        _sugerir(banco, item, status="revogado")
    assert _pendentes(banco) == []


def test_recusar_so_registra(banco, amb):  # CA003-07
    arm, item = amb
    sid = _sugerir(banco, item)
    _decidir(banco, arm, sid, "recusar", justificativa="Trecho trata de outro regime")
    assert _status(banco) == "em_duvida" and _pendentes(banco) == []
    d = consulta(banco, "SELECT decisao, beneficio_versao_id, autor, justificativa FROM referencia.decisao_sugestao")
    assert d == [
        {
            "decisao": "recusada",
            "beneficio_versao_id": None,
            "autor": "bianca",
            "justificativa": "Trecho trata de outro regime",
        }
    ]
    ev = consulta(banco, "SELECT payload FROM nucleo.evento WHERE tipo = 'mapa.sugestao_decidida'")
    assert ev[0]["payload"]["decisao"] == "recusada"
    assert (
        consulta(banco, "SELECT count(*) AS n FROM nucleo.auditoria WHERE operacao = 'sugestao_recusada'")[0]["n"] == 1
    )
    with pytest.raises(mapa.SugestaoJaDecidida):
        _decidir(banco, arm, sid, "aceitar")


def test_aceitar_muda_status_com_a_evidencia_da_sugestao(banco, amb):
    arm, item = amb
    sid = _sugerir(banco, item)
    _decidir(banco, arm, sid, "aceitar")
    v = consulta(banco, "SELECT * FROM referencia.beneficio_vigente WHERE codigo = %s", IPI)[0]
    assert (
        v["status"],
        v["evidencia_item_id"],
        v["evidencia_trecho"],
        v["sugestao_id"],
        v["evidencia_verificada"],
    ) == (
        "extinto",
        item,
        TRECHO,
        sid,
        "sim",
    )
    d = consulta(banco, "SELECT decisao, beneficio_versao_id FROM referencia.decisao_sugestao")[0]
    assert (d["decisao"], d["beneficio_versao_id"]) == ("aceita", v["id"])
    ev = consulta(banco, "SELECT payload FROM nucleo.evento WHERE tipo = 'mapa.status_alterado' ORDER BY id")[-1]
    assert ev["payload"]["sugestao_id"] == str(sid) and ev["payload"]["revisao"] == 5
    assert _pendentes(banco) == []


def test_aceitar_com_trecho_que_nao_esta_no_texto_e_recusado(banco, amb):
    arm, item = amb
    sid = _sugerir(banco, item, trecho="Trecho inventado pela IA sobre o IPI")
    with pytest.raises(mapa.EvidenciaInvalida, match="não foi encontrado"):
        _decidir(banco, arm, sid, "aceitar")
    assert _status(banco) == "em_duvida" and len(_pendentes(banco)) == 1
    _decidir(banco, arm, sid, "aceitar", evidencia_trecho=TRECHO)  # a administradora corrige o trecho
    assert _status(banco) == "extinto"


def test_aceitar_sugestao_de_substituido_exige_substituto(banco, amb):
    arm, item = amb
    sid = _sugerir(banco, item, status="substituido")
    with pytest.raises(mapa.MapaInvalido, match="indicando o substituto"):
        _decidir(banco, arm, sid, "aceitar")
    with conectar(banco) as con:
        mapa.mudar_status(
            con,
            arm,
            codigo=IPI,
            status="substituido",
            ator="katiane",
            justificativa="Aceita a sugestão com substituto",
            evidencia_item_id=item,
            evidencia_trecho=TRECHO,
            substituido_por="zfm_compra_revenda_ao_pis",
            sugestao_id=sid,
            administradoras=ADMS,
        )
    assert _status(banco) == "substituido" and _pendentes(banco) == []
    d = consulta(banco, "SELECT decisao FROM referencia.decisao_sugestao WHERE sugestao_id = %s", sid)
    assert d == [{"decisao": "aceita"}]


def test_sugestao_de_outro_beneficio_nao_serve(banco, amb):
    arm, item = amb
    sid = _sugerir(banco, item)
    with conectar(banco) as con, pytest.raises(mapa.MapaInvalido, match="não sobre"):
        mapa.mudar_status(
            con,
            arm,
            codigo="zfm_compra_revenda_ao_pis",
            status="extinto",
            ator="bianca",
            justificativa="x",
            evidencia_item_id=item,
            evidencia_trecho=TRECHO,
            sugestao_id=sid,
            administradoras=ADMS,
        )


def test_decidir_exige_administradora_e_justificativa(banco, amb):
    arm, item = amb
    sid = _sugerir(banco, item)
    with pytest.raises(AcessoNegado):
        _decidir(banco, arm, sid, "recusar", ator="visitante")
    with pytest.raises(mapa.MapaInvalido, match="justificativa"):
        _decidir(banco, arm, sid, "recusar", justificativa=" ")
    with pytest.raises(mapa.MapaInvalido, match="Decisão desconhecida"):
        _decidir(banco, arm, sid, "talvez")
    with pytest.raises(mapa.SugestaoInexistente):
        _decidir(banco, arm, uuid.uuid4(), "recusar")
    assert len(_pendentes(banco)) == 1
