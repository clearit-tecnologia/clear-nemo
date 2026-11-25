from datetime import UTC, datetime

from painel.nucleo import banco as nbanco
from painel.nucleo import eventos
from painel.nucleo.eventos import esquemas


def _publicar(banco, n):
    with nbanco.transacao(banco.url_app) as con:
        for i in range(n):
            eventos.publicar(
                con,
                esquemas.ProcessoParado(processo="vigia", ultimo_batimento_em=datetime(2026, 11, 25, i, tzinfo=UTC)),
                origem="teste",
            )


def test_falha_no_tratamento_nao_marca_consumido_e_nao_trava_os_outros(banco):
    _publicar(banco, 3)
    vistos = []

    def tratar(con, ev):
        if ev["payload"]["ultimo_batimento_em"].startswith("2026-11-25T01"):
            con.execute(
                "INSERT INTO nucleo.auditoria (ator, tipo_ator, entidade, entidade_id, operacao, origem) "
                "VALUES ('x', 'sistema', 'e', '1', 'o', 't')"
            )
            raise ValueError("quebrou")
        vistos.append(ev["id"])

    assert eventos.consumir(banco.url_app, "teste", ["coleta.processo_parado"], tratar) == (2, 1)
    with nbanco.conectar(banco.url_app) as con:
        assert con.execute("SELECT count(*) AS n FROM nucleo.auditoria").fetchone()["n"] == 0
        assert len(eventos.pendentes(con, "teste", ["coleta.processo_parado"])) == 1
    # na próxima varredura, sem a falha, o pendente é consumido
    assert eventos.consumir(banco.url_app, "teste", ["coleta.processo_parado"], lambda con, ev: None) == (1, 0)
    assert eventos.consumir(banco.url_app, "teste", ["coleta.processo_parado"], lambda con, ev: None) == (0, 0)


def test_filtra_por_tipo(banco):
    _publicar(banco, 1)
    assert eventos.consumir(banco.url_app, "teste", ["coleta.item_criado"], lambda con, ev: None) == (0, 0)
