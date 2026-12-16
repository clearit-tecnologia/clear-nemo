"""Ordem das Prioridades da semana (ADR-96; D008-05 validada pelo fiscal em 15/12/2026): atrasada → diagnóstico que
substitui outro aprovado ou ajustado (D008-12, D006-28) → prazo → relevância → criação; entre as ações, a ordem
sugerida da 006 (D008-11)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

from painel.dashboard import servico
from painel.dashboard.modelos import LinhaPrioridade
from painel.dashboard.servico import (
    aplicar_ordem_acoes,
    juntar_prioridades,
    linha_acao,
    linha_diagnostico,
    linha_item,
    ordenar_prioridades,
)
from painel.revisao import ordem as ordem_006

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
    assert diag.href == "/revisao/d" and diag.item_href == "/itens/a" and not diag.atrasada and diag.demo
    acao = linha_acao({"acao_id": "x", "prazo": date(2026, 12, 8), "status": "a_fazer", "descricao": "Fazer"}, HOJE)
    assert acao.href == "/acoes/x" and acao.dias_ate_prazo == 7 and acao.tipo_rotulo == "Ação"


# ---- T02: CA008-01, CA008-21 ------------------------------------------------------------------------------


def test_ca008_01_cinco_tipos_atrasada_primeiro_e_motivo():
    itens = [_l("alta-dia6", prazo=HOJE + timedelta(days=6)), _l("alta-dia2", prazo=HOJE + timedelta(days=2))]
    diag = _l("diag", tipo="diagnostico", prazo=HOJE + timedelta(days=4), relevancia="media", item_id="i-d")
    acoes = [
        _l("acao-dia3", tipo="acao", prazo=HOJE + timedelta(days=3), item_id="i-a"),
        _l("acao-atrasada", tipo="acao", prazo=HOJE - timedelta(days=2), item_id="i-b"),
    ]
    linhas, total = juntar_prioridades(itens, [diag], acoes, posicoes_acoes={"acao-atrasada": 1, "acao-dia3": 2})
    assert total == 5
    assert _refs(linhas) == ["acao-atrasada", "alta-dia2", "acao-dia3", "diag", "alta-dia6"]
    assert {ln.tipo_rotulo for ln in linhas} == {"Item normativo", "Diagnóstico", "Ação"}


def _substituto(ref: str, *, aprovado: bool) -> LinhaPrioridade:
    return linha_diagnostico(
        {"diagnostico_id": ref, "item_id": f"i-{ref}", "titulo": ref, "nivel": "baixa",
         "data_referencia": HOJE + timedelta(days=6), "criado_em": datetime(2026, 11, 20, tzinfo=UTC),
         "substitui_diagnostico_id": "anterior", "substitui_aprovado": aprovado},
        HOJE,
    )  # fmt: skip


def test_ca008_21_substituto_logo_depois_das_atrasadas_e_com_selo():
    acoes = [
        _l("a1", tipo="acao", prazo=HOJE - timedelta(days=1), item_id="x1"),
        _l("a2", tipo="acao", prazo=HOJE + timedelta(days=1), item_id="x2"),
        _l("a3", tipo="acao", prazo=HOJE + timedelta(days=5), item_id="x3"),
    ]
    sub, comum = _substituto("sub", aprovado=True), _substituto("comum", aprovado=False)
    # a 006 põe a3 (menor esforço) antes de a2: a ordem relativa das ações é a dela
    linhas, _ = juntar_prioridades([], [comum, sub], acoes, posicoes_acoes={"a1": 1, "a3": 2, "a2": 3})
    assert _refs(linhas) == ["a1", "sub", "a3", "a2", "comum"]
    assert sub.substitui_anterior and "substitui diagnóstico anterior" in sub.motivo
    assert not comum.substitui_anterior and "substitui" not in comum.motivo  # anterior não aprovado: ordem comum


def test_razao_do_substituto_vem_primeiro():
    linha = servico.completar_razoes(_substituto("sub", aprovado=True), None, HOJE)
    assert linha.razoes[0] == servico.RAZAO_SUBSTITUICAO and len(linha.razoes) <= servico.MAX_RAZOES_LINHA


def test_acoes_seguem_a_006_sem_tirar_itens_do_lugar():
    linhas = [
        _l("acao-b", tipo="acao", prazo=HOJE),
        _l("item", prazo=HOJE + timedelta(days=1)),
        _l("acao-a", tipo="acao", prazo=HOJE + timedelta(days=2)),
        _l("acao-sem-posicao", tipo="acao", prazo=HOJE + timedelta(days=3)),
    ]
    saida = aplicar_ordem_acoes(linhas, {"acao-a": 1, "acao-b": 2})
    assert _refs(saida) == ["acao-a", "item", "acao-b", "acao-sem-posicao"]


def test_lista_completa_sem_limite():
    linhas, total = juntar_prioridades([_l(f"i{n:02d}", prazo=HOJE) for n in range(20)], [], [], limite=None)
    assert len(linhas) == total == 20


def _acao_006(ref: str, dias: int, esforco: str) -> dict:
    return {"acao_id": ref, "prazo": HOJE + timedelta(days=dias), "esforco": esforco, "status": "a_fazer",
            "criada_em": datetime(2026, 11, 1, tzinfo=UTC)}  # fmt: skip


CFG_006 = SimpleNamespace(ordem=SimpleNamespace(vence_em_breve_dias=2, faixas_urgencia_dias=(30, 90), regra_versao="v"))


def test_ordem_da_006_e_chamada_nao_recalculada(monkeypatch):
    chamadas = []

    def espia(acoes, hoje, **kw):
        acoes = list(acoes)
        chamadas.append(([a.id for a in acoes], hoje, kw))
        return [ordem_006.Posicao(a.id, i, i == 1, f"motivo {a.id}", "faixa_1") for i, a in enumerate(acoes, 1)]

    monkeypatch.setattr(servico, "config_006", lambda: CFG_006)
    monkeypatch.setattr(ordem_006, "ordenar", espia)
    pos = servico.ordem_sugerida_006([_acao_006("x", 5, "alto"), _acao_006("y", 1, "baixo")], HOJE)
    assert chamadas == [(["x", "y"], HOJE, {"vence_em_breve_dias": 2, "faixas_dias": (30, 90), "regra_versao": "v"})]
    assert {k: p.posicao for k, p in pos.items()} == {"x": 1, "y": 2}  # a 008 usa o que a 006 devolve


def test_ordem_da_006_num_subconjunto_e_a_mesma_da_lista_completa(monkeypatch):
    monkeypatch.setattr(servico, "config_006", lambda: CFG_006)
    casos = [(-3, "alto"), (-1, "baixo"), (0, "medio"), (2, "alto"), (5, "alto"), (6, "baixo"), (40, "baixo")]
    todas = [_acao_006(f"a{n}", dias, esforco) for n, (dias, esforco) in enumerate(casos)]
    completa = sorted(servico.ordem_sugerida_006(todas, HOJE).values(), key=lambda p: p.posicao)
    janela = [r for r in todas if r["prazo"] <= HOJE + timedelta(days=7)]
    parcial = sorted(servico.ordem_sugerida_006(janela, HOJE).values(), key=lambda p: p.posicao)
    assert [p.acao_id for p in parcial] == [p.acao_id for p in completa if p.acao_id in {r["acao_id"] for r in janela}]


def test_esforco_desconhecido_cai_no_adr_96(monkeypatch, caplog):
    monkeypatch.setattr(servico, "config_006", lambda: CFG_006)
    assert servico.ordem_sugerida_006([_acao_006("x", 1, "gigante")], HOJE) == {}
    assert "ordem sugerida da 006 indisponível" in caplog.text
