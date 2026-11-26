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
