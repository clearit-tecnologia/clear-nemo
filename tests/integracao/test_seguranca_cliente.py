"""Achados da auditoria de segurança (25/11/2026): SSRF, POST redirecionado, domínio proibido."""

import pytest

from painel.coleta.contrato import FalhaColeta
from painel.coleta.http import ClienteEducado
from painel.nucleo import banco as nbanco
from painel.nucleo.config import registrar_url_banco
from painel.nucleo.logs import higienizar
from tests.servidor_falso import RespostaFalsa


def _cliente(banco, **kw):
    return ClienteEducado(url_banco=banco.url_app, contato="c@x", intervalo_dominio_s=0, dormir=lambda s: None, **kw)


def test_rede_interna_recusada_por_padrao(banco, servidor):
    s = servidor()
    s.definir("/robots.txt", "")
    s.definir("/x", "ok")
    with _cliente(banco) as c, pytest.raises(FalhaColeta, match="endereço interno"):
        c.get(s.url("/x"))
    assert s.requisicoes == []


def test_post_com_senha_nao_segue_307_para_outra_origem(banco, servidor):
    a, b = servidor(), servidor("127.0.0.2")
    for s in (a, b):
        s.definir("/robots.txt", "")
    a.definir("/logar.php", RespostaFalsa(307, "", {"Location": b.url("/coleta-senha")}))
    with _cliente(banco, permitir_rede_local=True) as c, pytest.raises(FalhaColeta, match="outra origem"):
        c.post(a.url("/logar.php"), dados={"email": "e", "password": "segredo"})
    assert all(r.caminho != "/coleta-senha" for r in b.requisicoes)


def test_redirecionamento_para_dominio_proibido(banco, servidor):
    s = servidor()
    s.definir("/robots.txt", "")
    s.definir("/x", RespostaFalsa(302, "", {"Location": "https://www.in.gov.br/web/dou"}))
    with _cliente(banco, permitir_rede_local=True) as c, pytest.raises(FalhaColeta, match="domínio proibido"):
        c.get(s.url("/x"))


def test_senha_isolada_da_url_do_banco_e_mascarada():
    registrar_url_banco("postgresql://app:S3nh%40Forte@db/painel")
    assert "S3nh@Forte" not in higienizar("falha de autenticação: S3nh@Forte")


def test_retomada_direta_sem_funcao_e_recusada(banco):
    import psycopg

    with nbanco.conectar(banco.url_app) as con, pytest.raises(psycopg.errors.InsufficientPrivilege):
        con.execute(
            "INSERT INTO coleta.retomada (suspensao_id, ator, justificativa, criada_em) VALUES (1, 'x', 'y', now())"
        )
