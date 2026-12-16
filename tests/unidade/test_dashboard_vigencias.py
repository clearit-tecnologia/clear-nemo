"""Linha do tempo de vigências (spec 008 CA008-05; T05): ordem cronológica, seções pela distância de hoje e a
vigência não identificada numa seção própria, com link para o item."""

from __future__ import annotations

from datetime import date

from painel.dashboard.servico import montar_linha_do_tempo

HOJE = date(2026, 11, 10)


def _data(item_id: str, data: date, tipo: str = "vigencia", titulo: str | None = None) -> dict:
    return {"item_id": item_id, "titulo": titulo or f"Ato {item_id}", "tipo_data": tipo, "data": data, "trecho": "t"}


def test_ca008_05_duas_vigencias_nos_proximos_30_dias_e_a_nao_identificada_a_parte():
    datas = [_data("b", date(2026, 12, 1)), _data("a", date(2026, 11, 15))]
    sem = [{"item_id": "c", "titulo": "Ato sem vigência"}]
    linha = montar_linha_do_tempo(datas, sem, 1, HOJE, completo=False)
    assert [(d.item_id, d.data, d.dias) for d in linha.proximos] == [
        ("a", date(2026, 11, 15), 5),
        ("b", date(2026, 12, 1), 21),
    ]
    assert linha.recentes == [] and linha.depois == []
    assert [(s.item_id, s.href) for s in linha.nao_identificadas] == [("c", "/itens/c")]
    assert (linha.total_proximos, linha.total_nao_identificadas, linha.janela_dias) == (2, 1, 30)
    assert linha.proximos[0].href == "/itens/a" and linha.proximos[0].tipo_rotulo == "Vigência"


def test_pagina_completa_separa_recentes_proximos_e_depois():
    datas = [
        _data("depois", date(2026, 12, 11)),  # hoje + 31
        _data("limite", date(2026, 12, 10)),  # hoje + 30: ainda nos próximos
        _data("hoje", HOJE, tipo="producao"),
        _data("recente", date(2026, 10, 11)),  # hoje − 30
    ]
    linha = montar_linha_do_tempo(datas, [], 0, HOJE, completo=True)
    assert [d.item_id for d in linha.recentes] == ["recente"]
    assert [d.item_id for d in linha.proximos] == ["hoje", "limite"]
    assert [d.item_id for d in linha.depois] == ["depois"]
    assert linha.proximos[0].dias == 0 and linha.proximos[0].tipo_rotulo == "Produção"
    assert linha.completo


def test_bloco_corta_em_dez_e_conta_todos():
    datas = [_data(f"i{n:02d}", date(2026, 11, 11 + n)) for n in range(12)]
    linha = montar_linha_do_tempo(datas, [], 0, HOJE, completo=False)
    assert len(linha.proximos) == 10 and linha.total_proximos == 12
    assert linha.proximos[0].item_id == "i00"


def test_mesma_data_desempata_por_tipo_titulo_e_item():
    d = date(2026, 11, 20)
    datas = [_data("z", d, "vigencia", "B"), _data("y", d, "prazo", "A"), _data("x", d, "vigencia", "A")]
    linha = montar_linha_do_tempo(datas, [], 0, HOJE, completo=False)
    assert [x.item_id for x in linha.proximos] == ["y", "x", "z"]
