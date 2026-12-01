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


def test_mudar_status_com_sugestao_exige_o_status_sugerido(banco, amb):
    arm, item = amb
    sid = _sugerir(banco, item)  # sugere "extinto"
    with conectar(banco) as con, pytest.raises(mapa.MapaInvalido, match="propõe 'extinto', não 'alterado'"):
        mapa.mudar_status(
            con,
            arm,
            codigo=IPI,
            status="alterado",
            ator="bianca",
            justificativa="x",
            evidencia_item_id=item,
            evidencia_trecho=TRECHO,
            sugestao_id=sid,
            administradoras=ADMS,
        )
    assert _status(banco) == "em_duvida" and len(_pendentes(banco)) == 1
    assert consulta(banco, "SELECT * FROM referencia.decisao_sugestao") == []


def test_sugestao_sem_item_e_recusada(banco, amb):
    with pytest.raises(mapa.MapaInvalido, match="item da norma"):
        _sugerir(banco, None)
    assert _pendentes(banco) == []


def test_aceitar_com_evidencia_e_base_legal_informadas_substitui_as_da_sugestao(banco, amb):
    arm, item = amb
    with conectar(banco) as con:
        noticia = criar_item(con, arm, papel="complementar", texto=None)
    sid = _sugerir(banco, noticia, trecho="Trecho que a IA tirou da notícia")
    with pytest.raises(mapa.EvidenciaInvalida, match="fonte complementar"):
        _decidir(banco, arm, sid, "aceitar")
    _decidir(banco, arm, sid, "aceitar", evidencia_item_id=item, evidencia_trecho=TRECHO, base_legal="Lei fictícia 1")
    v = consulta(banco, "SELECT * FROM referencia.beneficio_vigente WHERE codigo = %s", IPI)[0]
    assert (v["status"], v["evidencia_item_id"], v["evidencia_trecho"], v["base_legal"], v["sugestao_id"]) == (
        "extinto", item, TRECHO, "Lei fictícia 1", sid,
    )  # fmt: skip


def test_aceitar_sugestao_em_duvida_nao_exige_evidencia(banco, amb):
    arm, item = amb
    with conectar(banco) as con:
        mapa.mudar_status(
            con, arm, codigo=IPI, status="extinto", ator="bianca", justificativa="Conforme ato oficial",
            evidencia_item_id=item, evidencia_trecho=TRECHO, administradoras=ADMS,
        )  # fmt: skip
        noticia = criar_item(con, arm, papel="complementar", texto=None)
    sid = _sugerir(banco, noticia, status="em_duvida", trecho="A notícia diz que o benefício pode voltar")
    _decidir(banco, arm, sid, "aceitar")
    v = consulta(banco, "SELECT * FROM referencia.beneficio_vigente WHERE codigo = %s", IPI)[0]
    assert (v["status"], v["evidencia_item_id"], v["evidencia_trecho"], v["sugestao_id"]) == (
        "em_duvida", None, None, sid,
    )  # fmt: skip
    assert _pendentes(banco) == []


def test_aceitar_sugestao_de_substituido_indicando_o_substituto_na_decisao(banco, amb):
    arm, item = amb
    sid = _sugerir(banco, item, status="substituido")
    _decidir(banco, arm, sid, "aceitar", substituido_por="zfm_compra_revenda_ao_pis")
    v = consulta(banco, "SELECT * FROM referencia.beneficio_vigente WHERE codigo = %s", IPI)[0]
    assert (v["status"], v["substituido_por_codigo"], v["sugestao_id"]) == (
        "substituido", "zfm_compra_revenda_ao_pis", sid,
    )  # fmt: skip
    d = consulta(banco, "SELECT decisao FROM referencia.decisao_sugestao WHERE sugestao_id = %s", sid)
    assert d == [{"decisao": "aceita"}]


def test_substituto_na_decisao_so_vale_para_sugestao_de_substituido(banco, amb):
    arm, item = amb
    sid = _sugerir(banco, item)  # "extinto"
    with pytest.raises(mapa.MapaInvalido, match="Substituto só se indica"):
        _decidir(banco, arm, sid, "aceitar", substituido_por="zfm_compra_revenda_ao_pis")
    assert _status(banco) == "em_duvida" and len(_pendentes(banco)) == 1


def test_decidir_sugestao_recusa_documento_na_justificativa(banco, amb):
    from painel.referencia.acesso import TextoLivreRecusado

    arm, item = amb
    sid = _sugerir(banco, item)
    with pytest.raises(TextoLivreRecusado) as erro:
        _decidir(banco, arm, sid, "recusar", justificativa="Conferido com o CPF 529.982.247-25")
    assert "529.982.247-25" not in str(erro.value)
    with pytest.raises(TextoLivreRecusado, match="limite é 1000"):
        _decidir(banco, arm, sid, "recusar", justificativa="y" * 1001)
    assert len(_pendentes(banco)) == 1


def test_link_do_item_so_com_avaliacao_de_relevancia(banco, amb):
    """Item sem linha em `relevancia.vigente` dá 404 em /itens/<id>: a sugestão vem sem link."""
    from painel.classificacao import persistencia as cpersistencia
    from painel.classificacao.regras import Atributo
    from painel.referencia import consultas_web

    _, item = amb
    _sugerir(banco, item)
    with conectar(banco) as con:
        assert consultas_web.sugestoes_pendentes(con)[0]["item_href"] is None
        with con.transaction():
            cpersistencia.gravar(
                con,
                cpersistencia.NovaClassificacao(
                    item_id=str(item),
                    tipo=Atributo("tipo", "lei", "titulo_lei"),
                    tipo_detalhe=None,
                    tributos=[],
                    temas=[],
                    datas=[],
                    vigencia_estado="nao_identificada",
                    regras_versao="r",
                ),
            )
            con.execute(
                """INSERT INTO relevancia.avaliacao (item_id, numero, papel, origem, gatilho, camada, relevancia_camada,
                     relevancia_final, motivo_principal, data_avaliacao, classificacao_id, regras_versao, ator)
                   SELECT %s, 1, 'oficial', 'regra', 'classificacao', '1', 'media', 'media', 'teste', current_date,
                          id, 'r', 'teste'
                   FROM classificacao.vigente WHERE item_id = %s""",
                (item, item),
            )
        assert consultas_web.sugestoes_pendentes(con)[0]["item_href"] == f"/itens/{item}"
