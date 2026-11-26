"""Parser e diff de NT sobre páginas já extraídas (CA002-09 a 12 no nível da estrutura)."""

from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pytest

from painel.classificacao import nt

RAIZ = Path(__file__).resolve().parents[2]
CAB_LEIAUTE = ("#", "Campo", "Ele", "Pai", "Tipo", "Ocor.", "Tam.", "Descrição")
CAB_REGRAS = ("Regra", "Campo", "Descrição", "Efeito")


@dataclass(frozen=True)
class Pg:
    n: int
    texto: str
    tabelas: tuple = ()


def _versao(tam_cclasstrib: str, *, campo_novo: bool, regra_condicao: str, regra_nova: bool, producao: str):
    leiaute = [
        CAB_LEIAUTE,
        ("UB01", "gIBSCBS", "G", "imposto", "", "0-1", "", "Grupo IBS/CBS"),
        ("UB12", "cClassTrib", "E", "gIBSCBS", "N", "1-1", tam_cclasstrib, "Código de classificação"),
    ]
    if campo_novo:
        leiaute.append(("UB13", "vRedutor", "E", "gIBSCBS", "N", "0-1", "13v2", "Valor do redutor"))
    regras = [CAB_REGRAS, ("UB12-10", "cClassTrib", f"Rejeição se {regra_condicao}", "Rej.")]
    if regra_nova:
        regras.append(("UB13-10", "vRedutor", "Rejeição se vRedutor negativo", "Rej."))
    return [
        Pg(
            1,
            "Nota Técnica 2025.002\nCronograma\nAmbiente de homologação a partir de 05/01/2027.\n"
            f"Ambiente de produção a partir de {producao}.",
        ),
        Pg(2, "Leiaute do grupo IBS/CBS", (tuple(leiaute),)),
        Pg(3, "Regras de validação", (tuple(regras),)),
    ]


@pytest.fixture(scope="module")
def parser():
    return nt.ParserNT(RAIZ / "config" / "classificacao.yaml")


def test_campos_regras_e_datas(parser):
    v120 = parser.analisar(
        _versao("3", campo_novo=False, regra_condicao="cClassTrib inexistente", regra_nova=False, producao="01/02/2027")
    )
    v130 = parser.analisar(
        _versao(
            "6",
            campo_novo=True,
            regra_condicao="cClassTrib inexistente na tabela vigente",
            regra_nova=True,
            producao="01/03/2027",
        )
    )
    diff = nt.comparar(v120, v130)
    campos = {(d.operacao, d.chave, d.atributo) for d in diff if d.secao == "campo"}
    assert campos == {("alterado", "UB12", "tamanho"), ("incluido", "UB13", None)}  # CA002-09
    tam = next(d for d in diff if d.chave == "UB12")
    assert (tam.valor_anterior, tam.valor_novo, tam.pagina_anterior, tam.pagina_nova) == ("3", "6", 2, 2)
    regras = {(d.operacao, d.chave) for d in diff if d.secao == "regra"}
    assert regras == {("alterado", "UB12-10"), ("incluido", "UB13-10")}  # CA002-10
    alterada = next(d for d in diff if d.chave == "UB12-10")
    assert "na tabela vigente" in alterada.valor_novo and "na tabela vigente" not in alterada.valor_anterior
    datas = [d for d in diff if d.secao == "data"]  # CA002-11
    assert [(d.chave, d.valor_anterior, d.valor_novo) for d in datas] == [("producao", "2027-02-01", "2027-03-01")]
    assert v130.datas["homologacao"].data == date(2027, 1, 5)


def test_so_formatacao_sem_alteracao_estrutural(parser):  # CA002-12
    a = _versao("3", campo_novo=False, regra_condicao="x", regra_nova=False, producao="01/02/2027")
    b = [Pg(p.n, p.texto.replace("\n", "\n\n  "), p.tabelas) for p in a]
    assert nt.comparar(parser.analisar(a), parser.analisar(b)) == []
    assert nt.diff_textual(a, b) == ""


def test_pagina_de_leiaute_sem_tabela_reconhecida_e_parcial(parser):
    e = parser.analisar([Pg(4, "Leiaute: campo, Ocor. e Tam. em imagem")])
    assert e.estrutura_parcial and e.paginas_parciais == [4]
