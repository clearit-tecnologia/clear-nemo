"""Cartões por tema (D008-04): temas do Perfil vigente, os seis padrão primeiro; sem novidade → recolhido."""

from __future__ import annotations

from datetime import UTC, datetime

from painel.dashboard.servico import TEMAS_PADRAO, montar_temas, ordenar_temas


def test_padrao_primeiro_e_demais_na_ordem_do_documento():
    perfil = {"nfe": "NF-e", "split_payment": "Split payment", "zona_franca": "ZF", "locacao": "Locação"}
    assert [c for c, _ in ordenar_temas(perfil)] == ["locacao", "split_payment", "nfe", "zona_franca"]


def test_tema_padrao_fora_do_perfil_nao_aparece():
    assert ordenar_temas({"nfe": "NF-e"}) == [("nfe", "NF-e")]
    assert len(TEMAS_PADRAO) == 6


def test_cartoes_com_novidade_e_recolhidos():
    publicado = datetime(2026, 11, 30, 13, tzinfo=UTC)
    t = montar_temas(
        [("locacao", "Locação"), ("split_payment", "Split payment")],
        {"locacao": {"novidades": 2, "em_avaliacao": 1}, "split_payment": {"novidades": 0, "em_avaliacao": 3}},
        {"locacao": 1},
        {"locacao": {"item_id": "abc", "titulo": "Último", "publicado_em": publicado}},
    )
    assert [c.codigo for c in t.cartoes] == ["locacao"]
    assert [c.codigo for c in t.recolhidos] == ["split_payment"]
    c = t.cartoes[0]
    assert (c.novidades, c.em_avaliacao, c.diag_pendentes) == (2, 1, 1)
    assert c.ultimo.href == "/itens/abc" and c.href_lista == "/feed?aba=governo&tema=locacao"
    assert c.href_novidades == "/temas/locacao"  # CA008-20: a contagem leva à lista dos mesmos itens
    assert t.janela_dias == 7
