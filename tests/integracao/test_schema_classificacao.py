import psycopg
import pytest

from painel.nucleo import banco as nbanco
from tests.integracao.auxiliares import criar_captura, criar_fonte


def _item(con):
    cap = criar_captura(con, criar_fonte(con))
    return con.execute(
        "INSERT INTO coleta.item (papel, natureza, trilha, titulo, captura_id) "
        "VALUES ('oficial', 'documento', 'geral', 'Portaria RFB nº 10/2026', %s) RETURNING id",
        (cap,),
    ).fetchone()["id"]


def _classificacao(con, item, numero, anterior=None, *, tipo="outro", origem="automatica", justificativa=None):
    return con.execute(
        """INSERT INTO classificacao.classificacao (item_id, numero, anterior_id, tipo, tipo_detalhe, vigencia_estado,
             origem, regras_versao, ator, justificativa)
           VALUES (%s, %s, %s, %s, 'portaria', 'nao_identificada', %s, 'r1', 'sistema', %s) RETURNING id""",
        (item, numero, anterior, tipo, origem, justificativa),
    ).fetchone()["id"]


def test_versoes_e_fila_de_revisao_com_tipo_outro(banco):
    with nbanco.conectar(banco.url_app) as con:
        item = _item(con)
        c1 = _classificacao(con, item, 1)
        motivos = {r["motivo"] for r in con.execute("SELECT motivo FROM classificacao.fila_revisao")}
        assert motivos == {"vigencia_nao_identificada", "tipo_outro"}
        with pytest.raises(psycopg.errors.CheckViolation), con.transaction():
            _classificacao(con, item, 2, c1, tipo="resolucao", origem="humano")  # sem justificativa
        _classificacao(con, item, 2, c1, tipo="resolucao", origem="humano", justificativa="é resolução")
        vig = con.execute("SELECT numero, tipo FROM classificacao.vigente").fetchone()
        assert (vig["numero"], vig["tipo"]) == (2, "resolucao")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            con.execute("UPDATE classificacao.classificacao SET tipo = 'lei'")


def test_tributos_fora_da_lista_recusados(banco):
    with nbanco.conectar(banco.url_app) as con:
        item = _item(con)
        with pytest.raises(psycopg.errors.CheckViolation):
            con.execute(
                """INSERT INTO classificacao.classificacao (item_id, numero, tributos, vigencia_estado, origem,
                     regras_versao, ator) VALUES (%s, 1, ARRAY['ICMS'], 'nao_aplicavel', 'automatica', 'r1', 's')""",
                (item,),
            )
