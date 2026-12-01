"""Migração 0014 (spec 010, fase A): colunas novas da auditoria e tabela acesso.sessao."""

import uuid
from datetime import UTC, datetime, timedelta

import psycopg
import pytest

from painel.nucleo import auditoria
from painel.nucleo import banco as nbanco

AGORA = datetime(2026, 12, 1, 15, 0, tzinfo=UTC)


def _inserir_sessao(con, *, token: bytes | None = None) -> uuid.UUID:
    return con.execute(
        "INSERT INTO acesso.sessao (token_sha256, ator, ator_id, nome, perfil, ip, user_agent, criada_em, "
        "ultimo_uso_em, expira_em) VALUES (%s, 'ana', 'teste:ana', 'Ana', 'administradora', '10.0.0.1', 'ua', "
        "%s, %s, %s) RETURNING id",
        (token or uuid.uuid4().bytes * 2, AGORA, AGORA, AGORA + timedelta(hours=8)),
    ).fetchone()["id"]


def test_auditoria_aceita_campos_da_web_e_continua_compativel(banco):
    sessao = uuid.uuid4()
    item = uuid.uuid4()
    with nbanco.conectar(banco.url_app) as con:
        auditoria.registrar(
            con,
            ator="sistema",
            tipo_ator="sistema",
            entidade="x",
            entidade_id="1",
            operacao="criar",
            antes=None,
            depois=None,
            justificativa=None,
            origem="cli",
        )
        auditoria.registrar(
            con,
            ator="ana",
            tipo_ator="pessoa",
            entidade="acesso.sessao",
            entidade_id=str(sessao),
            operacao="login",
            antes=None,
            depois=None,
            justificativa="entrada pelo provedor de teste",
            origem="web",
            ator_id="teste:ana",
            perfil="leitura",
            ip="192.0.2.7",
            sessao_id=sessao,
            item_id=item,
        )
        con.commit()
        linhas = con.execute(
            "SELECT ator_id, perfil, host(ip) AS ip, sessao_id, item_id FROM nucleo.auditoria ORDER BY id"
        ).fetchall()
    assert linhas[0] == {"ator_id": None, "perfil": None, "ip": None, "sessao_id": None, "item_id": None}
    assert linhas[1] == {
        "ator_id": "teste:ana",
        "perfil": "leitura",
        "ip": "192.0.2.7",
        "sessao_id": sessao,
        "item_id": item,
    }


def test_auditoria_recusa_perfil_desconhecido(banco):
    with nbanco.conectar(banco.url_app) as con, pytest.raises(psycopg.errors.CheckViolation):
        auditoria.registrar(
            con,
            ator="ana",
            tipo_ator="sistema",
            entidade="x",
            entidade_id="1",
            operacao="login",
            antes=None,
            depois=None,
            justificativa=None,
            origem="web",
            perfil="root",
        )


def test_auditoria_continua_imutavel_para_o_app(banco):
    with nbanco.conectar(banco.url_app) as con:
        auditoria.registrar(
            con,
            ator="ana",
            tipo_ator="sistema",
            entidade="x",
            entidade_id="1",
            operacao="login",
            antes=None,
            depois=None,
            justificativa=None,
            origem="web",
            ip="192.0.2.7",
        )
        con.commit()
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            con.execute("UPDATE nucleo.auditoria SET ip = NULL")
        con.rollback()
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            con.execute("DELETE FROM nucleo.auditoria")


def test_indices_da_auditoria(banco):
    with psycopg.connect(banco.url_admin) as con:
        nomes = {r[0] for r in con.execute("SELECT indexname FROM pg_indexes WHERE tablename = 'auditoria'")}
    assert {"auditoria_em", "auditoria_ator", "auditoria_entidade", "auditoria_item"} <= nomes


def test_sessao_e_mutavel_declarada(banco):
    with psycopg.connect(banco.url_admin) as con:
        comentario = con.execute("SELECT obj_description('acesso.sessao'::regclass, 'pg_class')").fetchone()[0]
    assert comentario.startswith("MUTÁVEL:")


def test_app_so_altera_colunas_permitidas_da_sessao(banco):
    with nbanco.conectar(banco.url_app) as con:
        sid = _inserir_sessao(con)
        con.execute("UPDATE acesso.sessao SET ultimo_uso_em = %s WHERE id = %s", (AGORA + timedelta(minutes=2), sid))
        con.commit()
        for comando in (
            "UPDATE acesso.sessao SET perfil = 'leitura'",
            "UPDATE acesso.sessao SET expira_em = now()",
            "UPDATE acesso.sessao SET token_sha256 = token_sha256",
            "DELETE FROM acesso.sessao",
            "TRUNCATE acesso.sessao",
        ):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                con.execute(comando)
            con.rollback()
        con.execute(
            "UPDATE acesso.sessao SET encerrada_em = %s, motivo_encerramento = 'logout' WHERE id = %s",
            (AGORA + timedelta(minutes=3), sid),
        )
        con.commit()
        with pytest.raises(psycopg.errors.RaiseException, match="já encerrada"):
            con.execute(
                "UPDATE acesso.sessao SET encerrada_em = NULL, motivo_encerramento = NULL WHERE id = %s", (sid,)
            )


def test_sessao_recusa_token_que_nao_e_sha256_e_encerramento_sem_motivo(banco):
    with nbanco.conectar(banco.url_app) as con:
        with pytest.raises(psycopg.errors.CheckViolation):
            _inserir_sessao(con, token=b"curto")
        con.rollback()
        sid = _inserir_sessao(con)
        with pytest.raises(psycopg.errors.CheckViolation):
            con.execute("UPDATE acesso.sessao SET encerrada_em = now() WHERE id = %s", (sid,))
