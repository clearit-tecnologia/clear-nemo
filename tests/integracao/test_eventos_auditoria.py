from datetime import UTC, datetime

import psycopg
import pytest

from painel.nucleo import auditoria, eventos, logs
from painel.nucleo import banco as nbanco
from painel.nucleo.eventos import esquemas


def _falha(**extra):
    return esquemas.ColetaFalha(
        fonte_codigo="cgibs-resolucoes",
        fonte_nome="CGIBS — Resoluções",
        url="https://cgibs.gov.br/resolucoes",
        tipo_falha="seletor_ausente",
        tentativas=1,
        ocorrido_em=datetime(2026, 11, 25, 12, tzinfo=UTC),
        ultimo_sucesso_em=None,
        captura_id=1,
        **extra,
    )


def test_evento_so_existe_se_a_transacao_confirmar(banco):
    with nbanco.conectar(banco.url_app) as con:
        with con.transaction():
            eventos.publicar(con, _falha(), origem="coletor", chave_agrupamento="falha:cgibs-resolucoes")
        with pytest.raises(RuntimeError), con.transaction():
            eventos.publicar(con, _falha(), origem="coletor")
            raise RuntimeError("desfaz")
        linhas = eventos.listar(con)
    assert len(linhas) == 1
    assert linhas[0]["categoria"] == "operacional"
    assert linhas[0]["chave_agrupamento"] == "falha:cgibs-resolucoes"


def test_payload_operacional_com_campo_fora_do_esquema_e_recusado():
    with pytest.raises(Exception, match="extra"):
        _falha(texto_da_pagina="conteúdo da norma")
    payload = _falha().model_dump(mode="json") | {"texto": "x"}
    with pytest.raises(eventos.EventoInvalido):
        eventos.construir("coleta.falha", payload)


def test_consumo_nao_perde_evento_confirmado_fora_de_ordem(banco):
    t1 = nbanco.conectar(banco.url_app)
    t2 = nbanco.conectar(banco.url_app)
    with nbanco.conectar(banco.url_app, autocommit=True) as leitor:
        id1 = eventos.publicar(t1, _falha(), origem="coletor")  # não confirmado ainda
        id2 = eventos.publicar(t2, _falha(), origem="coletor")
        t2.commit()
        assert id1 < id2
        vistos = [e["id"] for e in eventos.pendentes(leitor, "009")]
        assert vistos == [id2]
        eventos.registrar_consumo(leitor, "009", id2, "enviado")
        t1.commit()
        assert [e["id"] for e in eventos.pendentes(leitor, "009")] == [id1]
    t1.close()
    t2.close()


def test_segredo_mascarado_no_payload(banco):
    logs.registrar_segredo("senha-inlabs-falsa")
    ev = esquemas.CredencialRecusada(
        fonte_codigo="dou-inlabs",
        dominio="inlabs.in.gov.br",
        ocorrido_em=datetime(2026, 11, 25, tzinfo=UTC),
        motivo="login recusado para senha-inlabs-falsa",
    )
    with nbanco.transacao(banco.url_app) as con:
        eventos.publicar(con, ev, origem="coletor")
        payload = eventos.listar(con)[0]["payload"]
    assert "senha-inlabs-falsa" not in str(payload)


def test_auditoria_exige_justificativa_de_pessoa_e_e_imutavel(banco):
    with nbanco.transacao(banco.url_app) as con:
        with pytest.raises(auditoria.AuditoriaInvalida):
            auditoria.registrar(
                con,
                ator="bianca",
                tipo_ator="pessoa",
                entidade="fonte",
                entidade_id="x",
                operacao="alterar",
                antes={},
                depois={},
                justificativa=" ",
                origem="interface",
            )
        aid = auditoria.registrar(
            con,
            ator="bianca",
            tipo_ator="pessoa",
            entidade="fonte",
            entidade_id="x",
            operacao="alterar",
            antes={"a": 1},
            depois={"a": 2},
            justificativa="ajuste",
            origem="interface",
        )
    with nbanco.conectar(banco.url_app) as con, pytest.raises(psycopg.errors.InsufficientPrivilege):
        con.execute("UPDATE nucleo.auditoria SET ator = 'outro' WHERE id = %s", (aid,))


def test_todos_os_tipos_tem_categoria_valida():
    for tipo, modelo in esquemas.REGISTRO.items():
        assert tipo == modelo.tipo
        assert modelo.categoria in ("conteudo", "operacional", "seguranca")
        assert tipo.split(".")[0] == ("seguranca" if modelo.categoria == "seguranca" else "coleta")
