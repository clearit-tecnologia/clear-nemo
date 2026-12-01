"""005-T03/T05 (unidade/contrato): schema v1 = modelo, validação P2 e montagem do registro.

CA005-04, 05, 06, 15, 16, 18, 19, 21 (parte pura).
"""

import copy
import json
from datetime import date
from pathlib import Path

import pytest

from painel.diagnostico import configuracao, registro, validacao
from painel.diagnostico.ia_modelos import SaidaDiagnostico, schema_json

RAIZ = Path(__file__).resolve().parents[2]
CFG = configuracao.carregar(RAIZ / "config" / "diagnostico.yaml")
ITEM = "11111111-1111-1111-1111-111111111111"
COMPL = "22222222-2222-2222-2222-222222222222"
TEXTO = (
    "Art. 1º O campo cClassTrib passa a ser obrigatório em todos os itens da nota. "
    "Art. 2º Fica concedida redução de 60% nas saídas internas."
)
CITAVEIS = {
    ITEM: validacao.ItemCitavel(ITEM, "oficial", "NT X", TEXTO, "nfe-notas-tecnicas", 7, (TEXTO,)),
    COMPL: validacao.ItemCitavel(COMPL, "complementar", "Notícia", "Notícia sobre o cClassTrib obrigatório", "rss"),
}
VALIDA = {
    "efeito": "negativo",
    "pendencias_avaliacao": [],
    "como_afeta": "A emissão passa a exigir o cClassTrib em todos os itens.",
    "o_que_fazer": [
        {
            "acao": "Revisar o cadastro",
            "prazo_sugerido_dias_da_vigencia": -30,
            "area_sugerida": "fiscal",
            "esforco": "baixo",
        }
    ],
    "como_contornar": [],
    "fundamento": [{"item_id": ITEM, "trecho": "O campo cClassTrib passa a ser obrigatório em todos os itens"}],
    "confianca": 0.8,
    "requer_juridico": False,
    "justificativa_juridico": None,
    "briefing_fornecedor_sistema": None,
    "beneficios_afetados": [],
}


def _com(**kw):
    d = copy.deepcopy(VALIDA)
    d.update(kw)
    return d


def test_schema_versionado_igual_ao_modelo_ca005_15():
    arquivo = RAIZ / "src" / "painel" / "recursos_ia" / "schemas" / "diagnostico" / "v1.json"
    schema = json.loads(arquivo.read_text(encoding="utf-8"))
    assert schema == schema_json()
    assert schema["properties"]["fundamento"]["minItems"] == 1
    assert "esforco" in schema["$defs"]["AcaoIA"]["required"]  # D006-10
    assert set(schema["$defs"]["AcaoIA"]["properties"]["area_sugerida"]["enum"]) == set(configuracao.AREAS)


def test_prompt_sem_variavel_desconhecida():
    import string

    prompt = (RAIZ / "src" / "painel" / "recursos_ia" / "prompts" / "diagnostico" / "v1.txt").read_text("utf-8")
    nomes = {m.group("named") or m.group("braced") for m in string.Template.pattern.finditer(prompt)} - {None}
    assert nomes == {
        "perfil",
        "mapa",
        "resumo",
        "metadados",
        "itens_citaveis",
        "diagnosticos_relacionados",
        "diff",
        "titulo",
        "texto",
    }


def test_saida_valida():
    r = validacao.validar(VALIDA, CITAVEIS)
    assert r.valida and len(r.fundamentos) == 1
    f = r.fundamentos[0]
    assert (f.pagina, f.fonte_codigo, f.documento_versao_id) == (1, "nfe-notas-tecnicas", 7)


@pytest.mark.parametrize(
    ("alteracao", "motivo"),
    [
        ({"fundamento": []}, "sem_fundamento"),  # CA005-04
        (
            {"fundamento": [{"item_id": ITEM, "trecho": "trecho que não existe no documento"}]},
            "trecho_inexistente",
        ),  # CA005-05
        (
            {"fundamento": [{"item_id": COMPL, "trecho": "Notícia sobre o cClassTrib obrigatório"}]},
            "fonte_complementar",
        ),
        (
            {"fundamento": [{"item_id": "33333333-3333-3333-3333-333333333333", "trecho": "qualquer trecho"}]},
            "item_nao_citavel",
        ),
        ({"como_afeta": "impacto estimado de R$ 120 mil"}, "valor_monetario"),  # CA005-06
        ({"como_afeta": "redução de 60% nas saídas"}, "percentual_fora_do_fundamento"),
        ({"efeito": "a_avaliar"}, "a_avaliar_sem_pendencia"),  # CA005-19
        ({"pendencias_avaliacao": ["falta regulamentação"]}, "pendencia_sem_a_avaliar"),
        ({"confianca": 2}, "saida_invalida"),
    ],
)
def test_saidas_descartadas(alteracao, motivo):
    r = validacao.validar(_com(**alteracao), CITAVEIS)
    assert not r.valida and r.motivo == motivo
    assert r.descartes[-1].escopo == "saida"


def test_campos_faltando_saida_invalida():
    d = _com()
    del d["confianca"]
    assert validacao.validar(d, CITAVEIS).motivo == "saida_invalida"


def test_percentual_citado_do_fundamento_em_como_afeta_d005_05():
    d = _com(
        como_afeta='A norma prevê "redução de 60% nas saídas internas".',
        fundamento=[{"item_id": ITEM, "trecho": "Fica concedida redução de 60% nas saídas internas."}],
    )
    assert validacao.validar(d, CITAVEIS).valida
    fora = _com(
        o_que_fazer=[
            {
                "acao": 'Aplicar "redução de 60% nas saídas internas"',
                "prazo_sugerido_dias_da_vigencia": 0,
                "area_sugerida": "fiscal",
                "esforco": "baixo",
            }
        ],
        fundamento=d["fundamento"],
    )
    assert validacao.validar(fora, CITAVEIS).motivo == "percentual_fora_do_fundamento"


def test_trecho_que_nao_confere_e_removido_e_o_resto_vale():
    d = _com(fundamento=[VALIDA["fundamento"][0], {"item_id": ITEM, "trecho": "frase inventada pela IA aqui"}])
    r = validacao.validar(d, CITAVEIS)
    assert r.valida and len(r.fundamentos) == 1
    assert [(x.escopo, x.motivo) for x in r.descartes] == [("fundamento", "trecho_inexistente")]


def test_a_avaliar_com_pendencias_vale_ca005_18():
    r = validacao.validar(_com(efeito="a_avaliar", pendencias_avaliacao=["aguarda resolução do CGIBS"]), CITAVEIS)
    assert r.valida


def test_beneficio_fora_do_mapa_ou_sem_trecho_e_removido():
    d = _com(
        beneficios_afetados=[
            {
                "beneficio_id": "ipi",
                "status_sugerido": "extinto",
                "trecho": "O campo cClassTrib passa a ser obrigatório",
            },
            {"beneficio_id": "zfm", "status_sugerido": "alterado", "trecho": "trecho que não está no item"},
            {
                "beneficio_id": "xyz",
                "status_sugerido": "alterado",
                "trecho": "O campo cClassTrib passa a ser obrigatório",
            },
        ]
    )
    r = validacao.validar(d, CITAVEIS, beneficios_validos={"ipi", "zfm"})
    assert r.valida and [b.beneficio_id for b in r.beneficios] == ["ipi"]
    assert sorted(x.motivo for x in r.descartes) == ["beneficio_inexistente", "trecho_inexistente"]


def _registro(saida: dict, **ctx) -> registro.Registro:
    r = validacao.validar(saida, CITAVEIS)
    base = {
        "tipo_item": "nota_tecnica",
        "titulo": "NT X",
        "nt_numero": "2025.002",
        "nt_versao": "1.40",
        "datas": {"producao": date(2027, 2, 1), "homologacao": date(2027, 1, 5)},
        "hoje": date(2026, 12, 1),
    }
    return registro.montar(r, registro.ContextoRegras(**(base | ctx)), CFG)


def test_registro_nt_rn19_em_primeiro_mesmo_sem_acao_da_ia_ca005_16():
    reg = _registro(_com(o_que_fazer=[]))
    a = reg.conteudo["o_que_fazer"]
    assert len(a) == 1 and a[0]["origem"] == "regra_rn19" and a[0]["prazo_sugerido_data"] == "2027-01-17"
    assert reg.colunas["rn19_aplicada"] and not reg.colunas["rn19_prazo_esgotado"]
    assert reg.colunas["tem_briefing"] and not reg.colunas["briefing_prazo_pendente"]  # briefing anexado
    assert reg.colunas["esforco"] == "medio"  # D006-10: ação da RN19 é média
    assert any(d.campo == "acao_rn19" for d in reg.divergencias)


def test_registro_prazos_e_matriz():
    reg = _registro(VALIDA)
    ia = reg.conteudo["o_que_fazer"][1]
    assert (ia["origem"], ia["prazo_sugerido_data"]) == ("ia", "2027-01-02")  # produção − 30
    assert reg.colunas["urgencia"] == "media" and reg.colunas["nivel"] == "media"  # 62 dias × médio
    assert reg.conteudo["prioridade"]["data_referencia"] == "2027-02-01"


def test_registro_sem_data_vigencia_pendente():
    reg = _registro(VALIDA, tipo_item="lei", nt_numero=None, nt_versao=None, datas={})
    assert reg.colunas["vigencia_pendente"] and reg.conteudo["o_que_fazer"][0]["prazo_sugerido_data"] is None
    assert reg.colunas["urgencia"] == "baixa" and not reg.colunas["rn19_aplicada"]


def test_registro_juridico_por_termo_e_baixa_confianca():
    reg = _registro(
        _com(
            confianca=0.45,
            como_contornar=[
                {"alternativa": "propor aditivo de reequilíbrio ao contrato", "riscos": "negativa", "envolve": []}
            ],
        )
    )
    c = reg.colunas
    assert (c["requer_juridico"], c["requer_juridico_origem"], c["baixa_confianca"]) == (True, "termo", True)
    assert "aditivo" in reg.conteudo["juridico"]["termos"]


def test_saida_invalida_nao_vira_registro():
    r = validacao.validar(_com(fundamento=[]), CITAVEIS)
    with pytest.raises(ValueError):
        registro.montar(r, registro.ContextoRegras(None, "x", None, None, {}, date(2026, 12, 1)), CFG)


def test_modelo_aceita_fundamento_vazio_para_registrar_descarte():
    assert SaidaDiagnostico.model_validate(_com(fundamento=[])).fundamento == []
