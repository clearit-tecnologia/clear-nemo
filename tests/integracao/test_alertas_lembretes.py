from datetime import UTC, date, datetime

from painel.alertas import entrega, lembretes, resumos
from painel.alertas.canais.caixa_entrada import CanalCaixaEntrada
from tests.integracao.test_alertas_regras_v2 import con as con


def test_d3_pessoal(con, monkeypatch, caplog):
    agora = datetime(2026, 11, 24, 12, tzinfo=UTC)
    assert lembretes.gerar(con, agora.date(), agora) == 0
    assert "acoes_para_lembrete" in caplog.text
    con.execute("UPDATE alertas.destinatario SET ator_id='bianca' WHERE lista='fiscal'")

    def fonte(con, dia):
        if dia.day not in (24, 25, 27):
            return []
        return [
            dict(
                acao_id="a",
                responsavel_ator_id="bianca",
                descricao="Conferir",
                prazo=date(2026, 11, 27),
                responsavel_nome="Bianca",
                item_id=None,
            )
        ]

    monkeypatch.setattr(lembretes, "fonte_lembrete", fonte)
    assert [lembretes.gerar(con, date(2026, 11, d), agora) for d in (24, 24, 25, 27, 28)] == [1, 0, 0, 0, 0]
    assert entrega.entregar(con, agora, CanalCaixaEntrada())["sucesso"] == 1
    assert con.execute("SELECT para_ator FROM alertas.alerta").fetchone()["para_ator"] == "bianca"


def test_atrasos(con, monkeypatch):
    hoje = date(2026, 11, 24)
    agora = datetime(2026, 11, 24, 20, tzinfo=UTC)
    monkeypatch.setattr(
        lembretes,
        "acoes_com_prazo",
        lambda *_: [lembretes.AcaoPrazo("a", "Conferir", date(2026, 11, 10), "escalar", None, None)],
    )
    for gerar in (resumos.gerar_previa_diaria, resumos.gerar_previa_semanal):
        chave = gerar(con, hoje, agora)
        assert (
            "Conferir"
            in con.execute("SELECT corpo_texto FROM alertas.alerta WHERE id=%s", (chave,)).fetchone()["corpo_texto"]
        )
