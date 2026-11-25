from datetime import UTC, datetime, timedelta

import psycopg
import pytest

from painel.nucleo import banco as nbanco
from tests.integracao.auxiliares import criar_captura, criar_fonte

AGORA = datetime(2026, 11, 25, 12, tzinfo=UTC)


def _item(con, captura_id, papel="oficial", natureza="documento", chave="resolucao-cgibs:5/2026"):
    return con.execute(
        "INSERT INTO coleta.item (papel, natureza, trilha, chave_canonica, titulo, captura_id) "
        "VALUES (%s, %s, 'geral', %s, 'Resolução', %s) RETURNING id",
        (papel, natureza, chave, captura_id),
    ).fetchone()["id"]


def test_indice_unico_impede_item_oficial_duplicado(banco):
    with nbanco.conectar(banco.url_app) as con:
        cap = criar_captura(con, criar_fonte(con))
        _item(con, cap)
        with pytest.raises(psycopg.errors.UniqueViolation):
            _item(con, cap)


def test_fonte_complementar_nao_gera_item_oficial(banco):
    with nbanco.conectar(banco.url_app) as con:
        fv = criar_fonte(con, "contabeis-rss", papel="complementar", tipo="rss", url="https://www.contabeis.com.br/rss")
        cap = criar_captura(con, fv)
        _item(con, cap)
        with pytest.raises(psycopg.errors.RaiseException, match="papel oficial"):
            con.commit()


def test_complementar_so_guarda_manchete_ou_proposicao(banco):
    with nbanco.conectar(banco.url_app) as con:
        fv = criar_fonte(con, "contabeis-rss", papel="complementar", tipo="rss", url="https://www.contabeis.com.br/rss")
        cap = criar_captura(con, fv)
        with pytest.raises(psycopg.errors.CheckViolation), con.transaction():
            _item(con, cap, papel="complementar", natureza="documento", chave=None)
        _item(con, cap, papel="complementar", natureza="manchete", chave=None)
        pendentes = con.execute("SELECT count(*) AS n FROM coleta.item_pendente_ato_oficial").fetchone()["n"]
        assert pendentes == 1


def test_fonte_ativa_exige_validacao(banco):
    with nbanco.conectar(banco.url_app) as con:
        con.execute("INSERT INTO coleta.fonte (codigo) VALUES ('x')")
        with pytest.raises(psycopg.errors.CheckViolation):
            con.execute(
                "INSERT INTO coleta.fonte_versao (fonte_codigo, numero, nome, url, tipo_coletor, papel, "
                "trilha, intervalo, ativa, origem, alterado_por, justificativa) VALUES ('x', 1, 'X', "
                "'https://x', 'html', 'oficial', 'geral', '6 hours', true, 'config', 'op', 'j')"
            )


def test_saude_falha_e_limiar(banco):
    with nbanco.conectar(banco.url_app) as con:
        fv = criar_fonte(con)

        def estado(agora):
            return con.execute("SELECT * FROM coleta.saude_em(%s)", (agora,)).fetchone()

        assert estado(datetime(2026, 11, 1, 1, tzinfo=UTC))["estado"] == "nunca_coletada"
        assert estado(AGORA)["estado"] == "com_falha"  # ativa há semanas e nunca coletou
        criar_captura(con, fv, capturada_em=AGORA)
        assert estado(AGORA)["estado"] == "ok"
        criar_captura(con, fv, resultado="falha", tipo_falha="seletor_ausente", capturada_em=AGORA + timedelta(hours=6))
        s = estado(AGORA + timedelta(hours=7))
        assert (s["estado"], s["tipo_falha_atual"], s["falhas_consecutivas"]) == (
            "com_falha",
            "seletor_ausente",
            1,
        )
        criar_captura(con, fv, capturada_em=AGORA + timedelta(hours=8))
        assert estado(AGORA + timedelta(hours=8))["estado"] == "ok"
        # D001-16: saúde do coletor = 24 h fixas desde a última tentativa bem-sucedida
        assert estado(AGORA + timedelta(hours=8 + 24, minutes=1))["estado"] == "com_falha"
        assert estado(AGORA + timedelta(hours=8 + 23, minutes=59))["estado"] == "ok"
