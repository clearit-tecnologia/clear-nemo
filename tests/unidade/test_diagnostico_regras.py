"""005-T05/T06/T07/T08 (unidade): detector monetário, prazos, matriz, jurídico, RN19 e briefing.

CA005-06, 07, 08, 16, 17, 20, 21, 22 (parte pura); tabelas de casos.
"""

from datetime import date
from pathlib import Path

import pytest

from painel.diagnostico import briefing, configuracao
from painel.diagnostico.regras import juridico, monetario, prazos, prioridade, rn19

RAIZ = Path(__file__).resolve().parents[2]
CFG = configuracao.carregar(RAIZ / "config" / "diagnostico.yaml")
TERMOS = {k: tuple(v) for k, v in CFG.juridico_termos.termos.items()}


# ---- monetário (CA005-06, D005-05) ------------------------------------------------------------


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("impacto estimado de R$ 120 mil", "R$"),
        ("custo de R$120,00", "R$"),
        ("cerca de 50 mil reais por mês", "reais"),
        ("Dois milhões de Reais", "Reais"),
        ("efeitos reais na apuração", "reais"),  # falso positivo aceito (lado seguro)
        ("vigência em 01/01/2027, art. 134 da Lei 14.133/2021", None),
        ("NT 2025.002 versão 1.40", None),
        ("realização do crédito", None),
    ],
)
def test_valor_monetario(texto, esperado):
    assert monetario.valor_monetario(texto) == esperado


@pytest.mark.parametrize(
    ("texto", "permite", "esperado"),
    [
        ("redução de 60% na alíquota", False, "60%"),
        ("redução de 12,5 % na base", False, "12,5 %"),
        ("sessenta por cento", False, "por cento"),
        ('a norma prevê "redução de 60%" nas saídas', True, None),  # citação literal do fundamento
        ("a norma prevê “redução de 60%” nas saídas", True, None),  # aspas tipográficas
        ('a norma prevê "redução de 40%" nas saídas', True, "40%"),  # citação que não está no fundamento
        ("redução de 60% sem aspas", True, "60%"),
        ("artigo 60 e data 01/02/2027", False, None),
    ],
)
def test_percentual(texto, permite, esperado):
    fundamento = ["Fica concedida redução de 60% nas saídas internas."]
    assert monetario.percentual_fora_do_fundamento(texto, fundamento, permite_citacao=permite) == esperado


# ---- prazos (CA005-07) ------------------------------------------------------------------------


def test_prazo_da_vigencia_ca005_07():
    ref = prazos.data_referencia("lei", {"vigencia": date(2027, 1, 1)})
    assert prazos.prazo_data(ref.data, -30) == date(2026, 12, 2)
    assert not ref.pendente


def test_sem_vigencia_fica_pendente_e_sem_data():
    ref = prazos.data_referencia("resolucao", {})
    assert ref.pendente and prazos.prazo_data(ref.data, -30) is None


def test_nt_usa_producao_e_nao_vigencia():
    datas = {"vigencia": date(2027, 1, 1), "producao": date(2027, 3, 1), "homologacao": date(2027, 2, 1)}
    assert prazos.data_referencia("nota_tecnica", datas) == prazos.DataReferencia(date(2027, 3, 1), "producao")
    assert prazos.data_referencia("nota_tecnica", {"vigencia": date(2027, 1, 1)}).pendente


def test_datas_por_tipo_fica_com_a_menor():
    linhas = [("vigencia", date(2027, 5, 1)), ("vigencia", date(2027, 1, 1)), ("producao", date(2027, 2, 1))]
    assert prazos.datas_por_tipo(linhas) == {"vigencia": date(2027, 1, 1), "producao": date(2027, 2, 1)}


# ---- matriz (CA005-08, PRESUMIDO fis-d005-03) ---------------------------------------------------

HOJE = date(2026, 12, 1)


@pytest.mark.parametrize(
    ("dias", "esforco", "urgencia", "nivel"),
    [
        (10, "baixo", "alta", "alta"),
        (30, "medio", "alta", "alta"),
        (-5, "alto", "alta", "alta"),
        (31, "baixo", "media", "media"),
        (90, "medio", "media", "media"),
        (60, "alto", "media", "alta"),
        (91, "baixo", "baixa", "baixa"),
        (200, "medio", "baixa", "baixa"),
        (None, "alto", "baixa", "media"),
    ],
)
def test_matriz_nove_casos(dias, esforco, urgencia, nivel):
    from datetime import timedelta

    ref = None if dias is None else HOJE + timedelta(days=dias)
    p = prioridade.calcular(
        data_ref=ref,
        tipo_data="vigencia",
        hoje=HOJE,
        esforcos=[esforco],
        corte_alta=CFG.urgencia_dias.alta,
        corte_media=CFG.urgencia_dias.media,
        matriz=CFG.matriz,
    )
    assert (p.urgencia, p.esforco, p.nivel) == (urgencia, esforco, nivel)
    assert "Matriz: urgência" in p.justificativa


def test_justificativa_explica_a_regra():
    p = prioridade.calcular(
        data_ref=date(2026, 12, 13),
        tipo_data="producao",
        hoje=HOJE,
        esforcos=["baixo", "alto", "medio"],
        corte_alta=30,
        corte_media=90,
        matriz=CFG.matriz,
    )
    assert p.esforco == "alto"  # D006-10: o maior entre as ações
    assert "faltam 12 dia(s) para a produção em 13/12/2026" in p.justificativa
    assert "até 30 dias = alta" in p.justificativa
    assert "urgência alta × esforço alto = prioridade alta" in p.justificativa


def test_sem_acoes_esforco_baixo():
    assert prioridade.esforco_do_diagnostico([]) == "baixo"
    with pytest.raises(ValueError):
        prioridade.esforco_do_diagnostico(["enorme"])


# ---- jurídico (CA005-20, 21, 22) ----------------------------------------------------------------


def test_juridico_pela_categoria_ca005_20():
    r = juridico.avaliar(
        [juridico.Contorno("Pedir revisão do contrato", "demora", ("revisao_preco_contrato_publico",))],
        ia_requer=False,
        ia_justificativa=None,
        termos=TERMOS,
    )
    assert (r.requer, r.origem) == (True, "regra")
    assert [d.regra for d in r.divergencias] == ["rn16_categoria:revisao_preco_contrato_publico"]


def test_juridico_pelo_termo_ca005_21():
    r = juridico.avaliar(
        [juridico.Contorno("propor aditivo de reequilíbrio ao contrato", "negativa do órgão", ())],
        ia_requer=False,
        ia_justificativa=None,
        termos=TERMOS,
    )
    assert (r.requer, r.origem) == (True, "termo")
    assert "aditivo" in r.termos and "reequilíbrio" in r.termos
    assert any(d.termo == "aditivo" for d in r.divergencias)


def test_termo_sem_acento_e_palavra_inteira():
    assert juridico.termos_no_texto("Pedir REEQUILIBRIO do contrato", ["reequilíbrio"]) == ["reequilíbrio"]
    assert juridico.termos_no_texto("aditivos químicos", ["aditivo"]) == []


def test_baixa_confianca_nao_leva_ao_juridico_ca005_22():
    r = juridico.avaliar(
        [juridico.Contorno("ajustar cadastro", "nenhum", ())], ia_requer=False, ia_justificativa=None, termos=TERMOS
    )
    assert (r.requer, r.origem, r.destaque_contrato) == (False, None, False)


def test_ia_so_marca_com_justificativa_e_nunca_desmarca():
    sem = juridico.avaliar([], ia_requer=True, ia_justificativa="  ", termos=TERMOS)
    com = juridico.avaliar([], ia_requer=True, ia_justificativa="Risco de autuação", termos=TERMOS)
    assert (sem.requer, com.requer, com.origem) == (False, True, "ia")
    regra = juridico.avaliar(
        [juridico.Contorno("cisão parcial", "custo", ("estrutura_societaria",))],
        ia_requer=True,
        ia_justificativa="x",
        termos=TERMOS,
    )
    assert (regra.requer, regra.origem) == (True, "regra")


def test_destaque_contrato_so_sem_juridico():
    d = juridico.avaliar(
        [juridico.Contorno("Revisar proposta nas licitações", "competitividade", ("licitacao",))],
        ia_requer=False,
        ia_justificativa=None,
        termos=TERMOS,
    )
    assert (d.requer, d.destaque_contrato) == (False, True)


# ---- RN19 (CA005-16, 17) ------------------------------------------------------------------------


def test_rn19_prazo_15_dias_antes_ca005_16():
    a = rn19.calcular(
        tipo_item="nota_tecnica", nt_numero="2025.002", nt_versao="1.40", producao=date(2027, 2, 1), hoje=HOJE
    )
    assert a is not None and (a.prazo, a.prazo_esgotado) == (date(2027, 1, 17), False)
    r = a.como_registro()
    assert (r["area_sugerida"], r["origem"], r["esforco"]) == ("fornecedor_sistema", "regra_rn19", "medio")
    assert "NT 2025.002 versão 1.40" in r["acao"]


def test_rn19_prazo_esgotado_ca005_17():
    a = rn19.calcular(tipo_item="nota_tecnica", nt_numero="1", nt_versao=None, producao=date(2026, 12, 11), hoje=HOJE)
    assert a is not None and (a.prazo, a.prazo_esgotado) == (HOJE, True)


@pytest.mark.parametrize(("tipo", "producao"), [("lei", date(2027, 2, 1)), ("nota_tecnica", None)])
def test_rn19_nao_se_aplica(tipo, producao):
    assert rn19.calcular(tipo_item=tipo, nt_numero="1", nt_versao="1", producao=producao, hoje=HOJE) is None


# ---- briefing (CA005-09, 10; D005-11) -------------------------------------------------------------


def test_briefing_nt_campos_do_diff_e_dois_prazos():
    campos = [briefing.CampoAfetado("cClassTrib", "alterado", "opcional", "obrigatório")]
    b, div = briefing.montar(
        tipo_item="nota_tecnica",
        titulo="NT X",
        nt_numero="2025.002",
        nt_versao="1.30",
        o_que_mudou_ia=None,
        campos_ia=[],
        campos_diff=campos,
        homologacao=date(2027, 1, 5),
        producao=date(2027, 2, 1),
    )
    assert b is not None and b.campos_origem == "diff_nt" and not b.prazo_pendente
    assert "- Homologação: 05/01/2027" in b.texto_pronto and "- Produção: 01/02/2027" in b.texto_pronto
    assert "cClassTrib (alterado): de “opcional” para “obrigatório”" in b.texto_pronto
    assert [d.campo for d in div] == ["briefing"]  # IA devolveu null; o código gerou


def test_briefing_nt_sem_homologacao_nunca_estima():
    b, _ = briefing.montar(
        tipo_item="nota_tecnica",
        titulo="NT X",
        nt_numero="1",
        nt_versao=None,
        o_que_mudou_ia="muda o leiaute",
        campos_ia=[],
        campos_diff=[],
        homologacao=None,
        producao=date(2027, 2, 1),
        exigido_rn19=True,
    )
    assert b is not None and b.prazo_pendente
    assert "- Homologação: não informado na NT" in b.texto_pronto


def test_sem_efeito_em_sistema_briefing_nulo_ca005_10():
    b, div = briefing.montar(
        tipo_item="lei",
        titulo="Lei",
        nt_numero=None,
        nt_versao=None,
        o_que_mudou_ia=None,
        campos_ia=[],
        campos_diff=[],
        homologacao=None,
        producao=None,
    )
    assert (b, div) == (None, [])


def test_configuracao_presumidos_marcados():
    texto = (RAIZ / "config" / "diagnostico.yaml").read_text(encoding="utf-8")
    for marca in ("PRESUMIDO(fis-d005-03)", "PRESUMIDO(dir-d005-06)", "PRESUMIDO(fis-d005-15)"):
        assert marca in texto
    assert "PRESUMIDO(dir-d005-02)" in (RAIZ / "config" / "ia.yaml").read_text(encoding="utf-8")
    assert CFG.regras_versao.startswith("diagnostico-1/")
    assert set(CFG.areas) == set(configuracao.AREAS)
