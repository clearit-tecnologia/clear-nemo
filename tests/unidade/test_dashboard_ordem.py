"""Ordem das Prioridades da semana (D008-05, PRESUMIDO fis-d008): atrasada → prazo → relevância → criação."""

from __future__ import annotations

from datetime import UTC, date, datetime

from painel.dashboard.modelos import LinhaPrioridade
from painel.dashboard.servico import juntar_prioridades, linha_acao, linha_diagnostico, linha_item, ordenar_prioridades

HOJE = date(2026, 12, 1)


def _l(ref, *, tipo="item", prazo=None, relevancia="alta", criado=1, item_id=None) -> LinhaPrioridade:
    return LinhaPrioridade(
        tipo=tipo,
        ref_id=ref,
        item_id=item_id or ref,
        titulo=ref,
        href=f"/x/{ref}",
        prazo=prazo,
        tipo_prazo=None,
        dias_ate_prazo=(prazo - HOJE).days if prazo else None,
        atrasada=prazo is not None and prazo < HOJE,
        relevancia=relevancia,
        criado_em=datetime(2026, 11, criado, tzinfo=UTC),
    )


def _refs(linhas):
    return [linha.ref_id for linha in linhas]


def test_atrasada_vem_antes_de_alta_no_prazo():
    linhas = [_l("alta-hoje", prazo=HOJE), _l("baixa-atrasada", prazo=date(2026, 11, 30), relevancia="baixa")]
    assert _refs(ordenar_prioridades(linhas)) == ["baixa-atrasada", "alta-hoje"]


def test_prazo_antes_de_relevancia_e_sem_prazo_no_fim():
    linhas = [
        _l("sem-prazo", prazo=None),
        _l("media-dia3", prazo=date(2026, 12, 3), relevancia="media"),
        _l("alta-dia5", prazo=date(2026, 12, 5)),
    ]
    assert _refs(ordenar_prioridades(linhas)) == ["media-dia3", "alta-dia5", "sem-prazo"]


def test_empate_de_prazo_por_relevancia_e_depois_criacao_mais_antiga():
    d = date(2026, 12, 4)
    linhas = [
        _l("media", prazo=d, relevancia="media", criado=1),
        _l("alta-nova", prazo=d, criado=20),
        _l("alta-antiga", prazo=d, criado=2),
    ]
    assert _refs(ordenar_prioridades(linhas)) == ["alta-antiga", "alta-nova", "media"]


def test_item_com_diagnostico_pendente_aparece_uma_vez_como_diagnostico():
    item = _l("item-1", prazo=date(2026, 12, 2))
    diag = _l("diag-1", tipo="diagnostico", prazo=date(2026, 12, 2), item_id="item-1")
    outro = _l("item-2", prazo=date(2026, 12, 3))
    linhas, total = juntar_prioridades([item, outro], [diag], [])
    assert _refs(linhas) == ["diag-1", "item-2"] and total == 2


def test_limite_corta_mas_total_conta_tudo():
    linhas, total = juntar_prioridades([_l(f"i{n:02d}", prazo=HOJE) for n in range(20)], [], [], limite=15)
    assert len(linhas) == 15 and total == 20


def test_linhas_de_cada_tipo_tem_href_e_atraso():
    item = linha_item(
        {"item_id": "a", "titulo": "T", "relevancia": "alta", "data_referencia": date(2026, 11, 30),
         "tipo_data": "vigencia", "motivo_principal": "vigencia_proxima", "publicado_em": None},
        HOJE,
    )  # fmt: skip
    assert item.href == "/itens/a" and item.atrasada and item.dias_ate_prazo == -1 and "prazo vencido" in item.motivo
    diag = linha_diagnostico(
        {"diagnostico_id": "d", "item_id": "a", "titulo": "T", "nivel": "media", "data_referencia": None,
         "criado_em": datetime(2026, 11, 1, tzinfo=UTC), "demo": True},
        HOJE,
    )  # fmt: skip
    assert diag.href == "/revisao/diagnosticos/d" and diag.item_href == "/itens/a" and not diag.atrasada and diag.demo
    acao = linha_acao({"acao_id": "x", "prazo": date(2026, 12, 8), "status": "a_fazer", "descricao": "Fazer"}, HOJE)
    assert acao.href == "/acoes/x" and acao.dias_ate_prazo == 7 and acao.tipo_rotulo == "Ação"
