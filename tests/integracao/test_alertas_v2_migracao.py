"""Migração 0030 (spec 009, plano §5; T01): tipos de alerta novos, versão das listas, ativação e falha de envio."""

from __future__ import annotations

import psycopg
import pytest

from painel.nucleo import banco as nbanco

pytestmark = pytest.mark.integracao

TIPOS_NOVOS = (
    "resumo_linha_de_base",
    "silencio_fonte",
    "infraestrutura",
    "situacao_ativacao",
    "despachante_parado",
    "canal",
    "escalonamento_acao",
)


@pytest.fixture
def con(banco):
    with nbanco.conectar(banco.url_app, autocommit=True) as conexao:
        yield conexao


def _alerta(con, tipo: str, lista: str = "equipe_clearai", chave: str | None = None) -> str:
    categoria = "operacional"
    para = "teste:ana" if tipo == "escalonamento_acao" else None
    return con.execute(
        """INSERT INTO alertas.alerta (tipo_alerta, categoria, lista, para_ator, chave_dedup, titulo, corpo_texto,
                                       corpo_html, modelo_versao)
           VALUES (%s, %s, %s, %s, %s, 't', 't', 't', 'v') RETURNING id""",
        (tipo, categoria, "fiscal" if para else lista, para, chave or f"teste:{tipo}"),
    ).fetchone()["id"]


def test_tipos_novos_aceitos_e_desconhecido_recusado(con):
    for tipo in TIPOS_NOVOS:
        _alerta(con, tipo)
    with pytest.raises(psycopg.errors.CheckViolation):
        _alerta(con, "inventado")


def test_lista_versao_vigente_e_imutavel(con):
    for n, permitidos in ((1, ["a@clearit.com.br"]), (2, ["a@clearit.com.br", "b@clearit.com.br"])):
        con.execute(
            """INSERT INTO alertas.lista_versao (lista, numero, permitidos, autor, justificativa)
               VALUES ('fiscal', %s, %s, 'teste', 'carga')""",
            (n, permitidos),
        )
    vigente = con.execute("SELECT numero, permitidos FROM alertas.lista_vigente WHERE lista = 'fiscal'").fetchone()
    assert vigente == {"numero": 2, "permitidos": ["a@clearit.com.br", "b@clearit.com.br"]}
    for invalido in (["A@clearit.com.br"], ["sem-arroba"], [None]):
        with pytest.raises(psycopg.errors.CheckViolation), con.transaction():
            con.execute(
                """INSERT INTO alertas.lista_versao (lista, numero, permitidos, autor, justificativa)
                   VALUES ('fiscal', 9, %s, 'teste', 'x')""",
                (invalido,),
            )
    with pytest.raises(psycopg.errors.UniqueViolation), con.transaction():
        con.execute(
            """INSERT INTO alertas.lista_versao (lista, numero, permitidos, autor, justificativa)
               VALUES ('fiscal', 2, '{}', 'teste', 'x')"""
        )
    with pytest.raises(psycopg.Error), con.transaction():
        con.execute("UPDATE alertas.lista_versao SET autor = 'outro'")
    with pytest.raises(psycopg.Error), con.transaction():
        con.execute("INSERT INTO alertas.lista_vigente (lista, numero, permitidos, autor, justificativa) "
                    "VALUES ('fiscal', 5, '{}', 'x', 'x')")  # fmt: skip


def test_ativacao_so_insercao(con):
    con.execute(
        """INSERT INTO alertas.ativacao (eventos_ignorados, episodios_abertos, ator, justificativa)
           VALUES (1000, 2, 'teste', 'ativação de teste')"""
    )
    with pytest.raises(psycopg.Error), con.transaction():
        con.execute("DELETE FROM alertas.ativacao")
    with pytest.raises(psycopg.errors.CheckViolation), con.transaction():
        con.execute(
            "INSERT INTO alertas.ativacao (eventos_ignorados, episodios_abertos, ator, justificativa) "
            "VALUES (-1, 0, 'teste', 'x')"
        )


def _entrega(con, alerta: str, canal: str, resultado: str) -> None:
    con.execute(
        "INSERT INTO alertas.entrega (alerta_id, canal, agendada_para, resultado) VALUES (%s, %s, now(), %s)",
        (alerta, canal, resultado),
    )


def test_falha_envio_aberta_ate_o_proximo_sucesso_no_canal(con):  # CA009-05 (base)
    fiscal = _alerta(con, "relevancia_alta", "fiscal", "alta:x:fiscal")
    equipe = _alerta(con, "infraestrutura", "equipe_clearai", "infra:x")
    _entrega(con, equipe, "email_graph", "falha_definitiva")  # equipe ClearAI não gera o aviso do painel
    _entrega(con, fiscal, "teams_workflows", "falha_definitiva")
    _entrega(con, fiscal, "email_graph", "sucesso")
    abertas = con.execute("SELECT canal, alerta_id FROM alertas.falha_envio_aberta").fetchall()
    assert abertas == [{"canal": "teams_workflows", "alerta_id": fiscal}]
    outro = _alerta(con, "relevancia_alta", "fiscal", "alta:y:fiscal")
    _entrega(con, outro, "teams_workflows", "sucesso")
    assert con.execute("SELECT count(*) AS n FROM alertas.falha_envio_aberta").fetchone()["n"] == 0
