import pytest

from painel.nucleo import banco as nbanco
from painel.referencia.acesso import AcessoNegado, exigir_administradora
from tests.integracao.coleta_aux import consulta


def test_fora_da_lista_e_recusado_e_auditado(banco):
    with nbanco.conectar(banco.url_app) as con:
        exigir_administradora(con, "Bianca", "editar o Perfil Fiscal", lista=frozenset({"bianca", "katiane"}))
        with pytest.raises(AcessoNegado):
            exigir_administradora(con, "visitante", "editar o Perfil Fiscal", lista=frozenset({"bianca"}))
    aud = consulta(banco, "SELECT ator, operacao FROM nucleo.auditoria")
    assert aud == [{"ator": "visitante", "operacao": "acesso_negado"}]


def test_administradora_dentro_de_transacao_tambem_e_recusada(banco):
    # a verificação vale para quem é aceito: o erro de uso aparece já no primeiro teste com administradora
    with nbanco.conectar(banco.url_app) as con:
        con.execute("SELECT 1")
        with pytest.raises(RuntimeError, match="fora de transação"):
            exigir_administradora(con, "bianca", "editar o Perfil Fiscal", lista=frozenset({"bianca"}))
        con.rollback()
        with con.transaction(), pytest.raises(RuntimeError, match="fora de transação"):
            exigir_administradora(con, "bianca", "editar o Perfil Fiscal", lista=frozenset({"bianca"}))
