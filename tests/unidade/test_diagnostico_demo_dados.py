"""Dados da semente da demo da 005: trechos literais nos textos da 004 e cenários pedidos (a) a (d)."""

import re
from pathlib import Path

import pytest

from painel.demo import etapa_005
from painel.diagnostico import validacao

RAIZ = Path(__file__).resolve().parents[2]
ITENS_004 = etapa_005.titulos_004()
CASOS = etapa_005.carregar_dados()["casos"]
ID = "00000000-0000-0000-0000-000000000001"


def _citaveis(ref: str) -> dict:
    item = ITENS_004[ref]
    # as datas da 004 entram no lugar de {vigencia}/{producao}/{homologacao}; os trechos da 005 não as usam
    texto = re.sub(r"\{(vigencia|producao|homologacao)\}", "01/01/2027", item["texto"])
    return {ID: validacao.ItemCitavel(ID, "oficial", item["titulo"], f"{item['titulo']}\n{texto}", "demo")}


@pytest.mark.parametrize("caso", CASOS, ids=[c["id"] for c in CASOS])
def test_item_existe_oficial_com_texto(caso):
    item = ITENS_004[caso["item"]]
    assert item.get("natureza", "documento") == "documento"  # nenhum complementar (DIA-01)
    assert item.get("texto")
    assert item["esperado"]["relevancia"] in ("media", "alta")


@pytest.mark.parametrize("caso", CASOS, ids=[c["id"] for c in CASOS])
def test_ultima_resposta_valida_e_anteriores_descartadas(caso):
    import json

    cits = _citaveis(caso["item"])
    resultados = [validacao.validar(json.loads(etapa_005._resposta(r, ID)), cits) for r in caso["respostas"]]
    assert resultados[-1].valida, resultados[-1].mensagens
    assert not resultados[-1].descartes  # nenhum trecho removido na demo
    assert all(not r.valida for r in resultados[:-1])
    esp = caso.get("esperado", {})
    assert len(resultados) - 1 == esp.get("descartes", 0)
    if esp.get("descarte_motivo"):
        assert resultados[0].motivo == esp["descarte_motivo"]


def test_cenarios_pedidos_estao_cobertos():
    por_id = {c["id"]: c for c in CASOS}
    a = ITENS_004[por_id["a_nt_rn19_briefing"]["item"]]
    tipos = {d["tipo"] for d in a["classificacao"]["datas"]}
    assert a["classificacao"]["tipo"] == "nota_tecnica" and {"producao", "homologacao"} <= tipos
    b = ITENS_004[por_id["b_media_vigencia_matriz"]["item"]]
    assert b["esperado"]["relevancia"] == "media" and b["classificacao"]["datas"][0]["tipo"] == "vigencia"
    c = por_id["c_juridico_por_termo"]["respostas"][-1]
    assert any("reequilíbrio" in x["alternativa"] for x in c["como_contornar"])
    d = por_id["d_descarte_e_nova_tentativa"]["respostas"]
    assert len(d) == 2 and "R$" in d[0]["como_afeta"]


def test_complementares_da_004_nao_tem_caso():
    complementares = {k for k, v in ITENS_004.items() if v.get("natureza") in ("manchete", "proposicao")}
    assert complementares  # a 004 tem manchete alta: é ela que não pode gerar diagnóstico
    assert not complementares & {c["item"] for c in CASOS}
