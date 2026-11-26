from datetime import date
from pathlib import Path

import pytest

from painel.classificacao.regras import ItemParaClassificar, Perfil, Regras, Tema

RAIZ = Path(__file__).resolve().parents[2]
PERFIL = Perfil(
    "perfil-teste-1",
    (
        Tema("split_payment", ("split payment", "pagamento dividido")),
        Tema("cclasstrib", ("cClassTrib",)),
        Tema("zona_franca", ("Zona Franca de Manaus",)),
    ),
)


@pytest.fixture(scope="module")
def regras():
    return Regras(RAIZ / "config" / "classificacao.yaml")


def _item(**kw):
    base = {"item_id": "i", "papel": "oficial", "natureza": "documento", "titulo": "", "fonte_codigo": "x"}
    return ItemParaClassificar(**(base | kw))


def test_nota_tecnica_por_regra_sem_llm_para_o_tipo(regras):  # CA002-01
    r = regras.aplicar(
        _item(
            titulo="Nota Técnica 2025.002 — v1.30",
            fonte_codigo="nfe-notas-tecnicas",
            chave_canonica="nt-nfe:2025.002:v1.30",
            paginas=("Esta NT altera o leiaute da NF-e para o IBS e a CBS.",),
        ),
        PERFIL,
    )
    assert (r.tipo.valor, r.tipo.regra) == ("nota_tecnica", "titulo_nota_tecnica")
    assert (r.nt_portal, r.nt_numero, r.nt_versao) == ("nfe", "2025.002", "1.30")
    assert "tipo" not in r.faltando
    assert {t.valor for t in r.tributos} == {"IBS", "CBS"}


def test_vigencia_por_regra_com_trecho(regras):  # CA002-05
    texto = "Art. 10. Esta Resolução entra em vigor em 1º de janeiro de 2027."
    r = regras.aplicar(_item(titulo="Resolução CGIBS nº 5/2026", paginas=(texto,)), PERFIL)
    assert [(d.tipo_data, d.data) for d in r.datas] == [("vigencia", date(2027, 1, 1))]
    assert "entra em vigor em 1º de janeiro de 2027" in r.datas[0].trecho
    assert r.vigencia_estado == "identificada" and "datas" not in r.faltando


def test_datas_tipadas_da_nt(regras):  # CA002-15
    texto = (
        "Cronograma. Ambiente de homologação a partir de 05/01/2027. "
        "Ambiente de produção a partir de 01/02/2027. Esta NT entra em vigor na data de sua publicação."
    )
    r = regras.aplicar(_item(titulo="NT 2025.002 v1.30", paginas=(texto,), publicado_em=date(2026, 11, 20)), PERFIL)
    tipos = {(d.tipo_data, d.data) for d in r.datas}
    assert {
        ("homologacao", date(2027, 1, 5)),
        ("producao", date(2027, 2, 1)),
        ("vigencia", date(2026, 11, 20)),
    } <= tipos


def test_proposicao_e_manchete_so_por_regra(regras):  # CA002-17, D002-13
    for natureza, tipo in (("proposicao", "proposicao"), ("manchete", "noticia")):
        r = regras.aplicar(
            _item(papel="complementar", natureza=natureza, titulo="PLP 108/2024 — regulamenta o IBS"), PERFIL
        )
        assert r.tipo.valor == tipo and r.vigencia_estado == "nao_aplicavel" and r.faltando == set()


def test_tabela_svrs(regras):  # spec §5.5
    r = regras.aplicar(_item(titulo="Tabela cClassTrib", chave_canonica="tabela:svrs-cclasstrib"), PERFIL)
    assert r.tipo.valor == "tabela"
    assert [t.valor for t in r.tributos] == ["CBS", "IBS"] and [t.valor for t in r.temas] == ["cclasstrib"]
    assert r.vigencia_estado == "nao_aplicavel"


def test_tipo_fora_da_lista_vira_outro(regras):  # D002-01
    r = regras.aplicar(_item(titulo="PORTARIA RFB Nº 10, DE 3 DE MARÇO DE 2026"), PERFIL)
    assert (r.tipo.valor, r.tipo_detalhe) == ("outro", "portaria")


def test_temas_do_perfil_e_tema_inexistente_nunca(regras):
    texto = "O split payment da CBS será obrigatório. A Zona Franca de Manaus mantém benefícios."
    r = regras.aplicar(_item(titulo="Ato Conjunto RFB/CGIBS nº 1/2026", paginas=(texto,)), PERFIL)
    assert {t.valor for t in r.temas} == {"split_payment", "zona_franca"}
    assert all(t.trecho and t.pagina == 1 for t in r.temas)


def test_sem_texto_o_llm_so_pode_resolver_o_tipo(regras):
    r = regras.aplicar(_item(titulo="Comunicado importante"), PERFIL)
    assert r.faltando <= {"tipo"}


def test_versao_das_regras_muda_com_o_arquivo(tmp_path):
    origem = (RAIZ / "config" / "classificacao.yaml").read_text(encoding="utf-8")
    a = tmp_path / "a.yaml"
    a.write_text(origem, encoding="utf-8")
    b = tmp_path / "b.yaml"
    b.write_text(origem + "\n# mudança\n", encoding="utf-8")
    assert Regras(a).versao != Regras(b).versao
