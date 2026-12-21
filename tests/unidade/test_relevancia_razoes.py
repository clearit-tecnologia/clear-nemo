"""Razões e trechos do item, montados por código (`relevancia/razoes.py`), e as razões do Dashboard e da revisão."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from painel.dashboard.modelos import LinhaPrioridade
from painel.dashboard.servico import completar_razoes
from painel.relevancia import razoes as r
from painel.relevancia.consultas import ItemFeed, fonte_curta, texto_do_motivo
from painel.revisao.consultas import razoes_fila

HOJE = date(2026, 12, 1)
DATA = date(2026, 12, 19)


def _m(codigo, **kw):
    return {"codigo": codigo, "detalhe": None, "termo": None, "trecho": None, "data": None} | kw


@pytest.mark.parametrize(
    ("motivo", "esperado"),
    [
        (_m("trilha_zona_franca", termo="Áreas de Livre Comércio"), "Trilha Zona Franca: cita Áreas de Livre Comércio"),
        (_m("trilha_zona_franca", detalhe="fonte:suframa-resolucoes-cas"), "Trilha Zona Franca: fonte da trilha"),
        (_m("trilha_zona_franca"), "Trilha Zona Franca"),
        (
            _m("trilha_zona_franca", detalhe="fonte:sefaz-am-noticias", termo="IBS"),
            "Trilha Zona Franca: fonte da trilha (cita IBS)",
        ),  # D004-18: fonte da trilha com termo
        (_m("lei_da_reforma", detalhe="fonte:planalto-lc214"), "Lei da reforma (linha de base)"),
        (_m("reforco_zona_franca", termo="crédito presumido"), "Cita crédito presumido, termo da Zona Franca"),
        (_m("vigencia_proxima", data=DATA), "Vigência em 18 dias (19/12/2026)"),
        (_m("alteracao_vigencia_90d", data=DATA), "Alteração estrutural · vigência em 18 dias (19/12/2026)"),
        (_m("vigencia_365d", data=DATA), "Vigência em 18 dias (19/12/2026)"),
        (_m("camada2"), "Trata de IBS/CBS"),
        (_m("reclassificacao_humana"), "Reclassificado pelo time fiscal"),
        (_m("exclusao", detalhe="combustiveis"), "Fora do interesse: Combustíveis"),
        (_m("sem_termos_da_reforma"), "Sem termos da reforma tributária"),
    ],
)
def test_cada_motivo_gera_a_frase(motivo, esperado):
    saida = r.montar_razoes(
        [motivo],
        motivo_principal=motivo["codigo"],
        data_referencia=DATA,
        tipo_data="vigencia",
        dias=18,
        tributos=["IBS", "CBS"],
        nomes_exclusoes={"combustiveis": "Combustíveis"},
    )
    assert saida[0].startswith(esperado)


def test_camada2_descartada_nao_diz_que_importa():
    saida = r.montar_razoes([_m("camada2")], tributos=["IBS"], relevancia="nao_se_aplica")
    assert saida == ["Fora do interesse pela avaliação com trecho da norma"]


def test_producao_e_dias_curtos():
    assert r.frase_prazo(0, DATA, "producao") == "Produção de efeitos hoje (19/12/2026)"
    assert r.frase_prazo(1, DATA, "vigencia") == "Vigência amanhã (19/12/2026)"


def test_principal_primeiro_e_no_maximo_tres():
    motivos = [
        _m("camada2"),
        _m("vigencia_proxima", data=DATA),
        _m("reforco_zona_franca", termo="crédito presumido"),
    ]
    saida = r.montar_razoes(
        motivos,
        motivo_principal="vigencia_proxima",
        marcas=["sinal_buscar_ato"],
        data_referencia=DATA,
        tipo_data="vigencia",
        dias=18,
        temas=["fornecedores_simples"],
        tributos=["CBS"],
        nomes_temas={"fornecedores_simples": "Fornecedores do Simples"},
    )
    assert len(saida) == r.MAX_RAZOES
    assert saida[0] == "Vigência em 18 dias (19/12/2026)"
    assert saida[1] == "Trata de CBS"


def test_prazo_vencido_vira_razao_principal():
    vencida = date(2026, 11, 30)
    saida = r.montar_razoes(
        [_m("camada2"), _m("vigencia_proxima", data=vencida)],
        motivo_principal="vigencia_proxima",
        marcas=["prazo_vencido"],
        data_referencia=vencida,
        dias=-1,
    )
    assert saida[0] == "Prazo vencido em 30/11; rebaixar exige revisão"
    assert not any("Vigência" in s for s in saida)  # sem contagem negativa


def test_marcas_tema_data_e_fallback():
    saida = r.montar_razoes(
        [_m("trilha_zona_franca", termo="ALC")],
        motivo_principal="trilha_zona_franca",
        marcas=["trilha_zona_franca", "sinal_buscar_ato"],
        data_referencia=date(2027, 3, 1),
        dias=90,
        temas=["outro", "fornecedores_simples"],
        nomes_temas={"fornecedores_simples": "Fornecedores do Simples"},
    )
    assert saida == [
        "Trilha Zona Franca: cita ALC",
        "Sinal de mercado: ainda sem ato oficial",
        "Vigência em 90 dias (01/03/2027)",
    ]
    assert r.montar_razoes([], temas=["fornecedores_simples"], nomes_temas={"fornecedores_simples": "F"}) == [
        "Tema do seu perfil: F"
    ]
    assert r.montar_razoes([], fallback="Avaliação da IA com trecho da norma") == [
        "Avaliação da IA com trecho da norma"
    ]
    assert r.montar_razoes([]) == []


def test_trechos_prioridade_e_limite():
    motivos = [_m("camada2"), _m("vigencia_proxima", trecho="Esta Lei entra em vigor em 19 de dezembro.")]
    saida = r.montar_trechos(motivos, ["Trecho  da\nIA."], "trecho da data", motivo_principal="vigencia_proxima")
    assert saida == ["Esta Lei entra em vigor em 19 de dezembro.", "Trecho da IA."]
    assert r.montar_trechos([], [], "só a data") == ["só a data"]
    assert r.montar_trechos([_m("camada2", trecho="x")], ["x"], "x") == ["x"]


def test_razoes_nunca_trazem_valor_em_dinheiro():
    motivos = [_m(c, data=DATA, termo="ALC") for c in ("trilha_zona_franca", "camada2", "vigencia_proxima")]
    for s in r.montar_razoes(motivos, data_referencia=DATA, dias=18, tributos=["IBS", "IS", "transicao"]):
        assert "R$" not in s


def test_fonte_curta():
    assert fonte_curta("Receita RTC — Legislação") == "Receita RTC"
    assert fonte_curta("DOU") == "DOU"
    assert fonte_curta(None) is None


# ---- Dashboard -------------------------------------------------------------------------------------------


def _linha(tipo, **kw):
    base = dict(
        tipo=tipo, ref_id="x", titulo="t", href="/", prazo=None, tipo_prazo=None, dias_ate_prazo=None,
        atrasada=False, relevancia="alta", criado_em=None, item_id="i",
    )  # fmt: skip
    return LinhaPrioridade(**(base | kw))


def _item(razoes, trechos=()):
    return ItemFeed(
        item_id="i", titulo="t", papel="oficial", fonte_nome=None, url_fonte=None, trilha="geral",
        publicado_em=None, relevancia="alta", motivo_codigo="camada2", motivo_texto="m", data_referencia=None,
        tipo_data=None, dias_ate_data=None, razoes=list(razoes), trechos=list(trechos),
    )  # fmt: skip


def test_dashboard_diagnostico_acao_e_item():
    item = _item(["Trilha Zona Franca: cita ALC", "Tema do seu perfil: F", "outra"], ["citação"])
    criado = datetime(2026, 11, 27, 15, tzinfo=UTC)
    d = completar_razoes(_linha("diagnostico", criado_em=criado), item, HOJE)
    assert d.razoes == ["Pré-diagnóstico aguardando sua revisão há 4 dias", "Trilha Zona Franca: cita ALC"]
    assert d.trecho == "citação"
    a = completar_razoes(_linha("acao", dias_ate_prazo=-3, origem_acao="regra_rn16"), item, HOJE)
    assert a.razoes == ["Atrasada há 3 dias", "Origem: Regra RN16 · jurídico"]
    a = completar_razoes(_linha("acao", dias_ate_prazo=5, origem_acao="ia"), None, HOJE)
    assert a.razoes == ["Vence em 5 dias", "Origem: Sugestão da IA"] and a.trecho is None
    i = completar_razoes(_linha("item"), item, HOJE)
    assert i.razoes == item.razoes[:2]
    assert completar_razoes(_linha("item", motivo="Vigência"), None, HOJE).razoes == ["Vigência"]


# ---- revisão ---------------------------------------------------------------------------------------------


def test_razoes_da_fila_de_revisao():
    linha = {
        "requer_juridico": True, "baixa_confianca": True, "data_referencia": date(2026, 12, 26),
        "destaque_contrato": True,
    }  # fmt: skip
    assert razoes_fila(linha, HOJE, 0.52) == [
        "Exige manifestação do jurídico",
        "Confiança baixa (0,52)",
        "Vigência em 25 dias (26/12/2026)",
    ]
    assert razoes_fila({"destaque_contrato": True}, HOJE) == ["Cita contrato ou licitação"]
    assert razoes_fila({"vigencia_pendente": True}, HOJE) == ["Vigência ainda não identificada"]


def test_lei_da_reforma_nao_vira_trilha_zona_franca():
    """LC 214 compilada: a fonte é da trilha no catálogo (marca), mas a razão é ser a lei (20/12/2026)."""
    saida = r.montar_razoes(
        [_m("lei_da_reforma", detalhe="fonte:planalto-lc214")],
        motivo_principal="lei_da_reforma",
        marcas=["trilha_zona_franca"],
    )
    assert saida == ["Lei da reforma (linha de base)"]
    assert texto_do_motivo("lei_da_reforma", "fonte:planalto-lc214") == "Lei da reforma (linha de base)"
    assert r.montar_razoes([_m("camada2")], marcas=["trilha_zona_franca"], tributos=["CBS"]) == [
        "Trata de CBS",
        "Trilha Zona Franca",
    ]
