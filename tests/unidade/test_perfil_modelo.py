"""Modelo do Perfil Fiscal: semente válida e documentos inválidos com mensagens em pt-BR (CA003-01, CA003-04)."""

from __future__ import annotations

import copy
from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml

from painel.referencia import perfil, semente

RAIZ = Path(__file__).resolve().parents[2]
CONFIG = RAIZ / "config"
TEMAS = {
    "locacao",
    "notas_de_debito",
    "split_payment",
    "cclasstrib",
    "fornecedores_simples",
    "compras_publicas",
    "zona_franca",
    "revenda_hardware_software",
    "servicos_ti",
    "nfe",
    "nfse",
    "transicao",
    "creditos",
}
EXCLUSOES = {
    "combustiveis",
    "agronegocio",
    "saude",
    "imoveis_construcao",
    "cooperativas",
    "seguros",
    "servicos_financeiros",
    "emissao_simples_mei",
    "bens_minerais",
    "bebidas_tabaco",
}


@pytest.fixture
def doc() -> dict:
    return copy.deepcopy(yaml.safe_load((CONFIG / "perfil_fiscal.v0.yaml").read_text(encoding="utf-8")))


def test_semente_do_perfil_e_valida_e_completa():  # CA003-01
    d = semente.carregar_perfil(CONFIG)
    assert {t.codigo for t in d.temas} == TEMAS
    assert all(t.ativo and t.palavras_chave for t in d.temas)
    assert {x.codigo for x in d.exclusoes} == EXCLUSOES
    assert all(x.palavras_chave for x in d.exclusoes)
    assert {"Suframa", "Zona Franca de Manaus", "ZFM", "Amazônia Ocidental", "Áreas de Livre Comércio", "ALC"} <= set(
        d.trilha_zona_franca.termos
    )
    assert d.aprovado_pelo_fiscal is False  # D003-10
    assert (d.empresa.regime, d.empresa.optante_simples, d.empresa.matriz_uf) == ("lucro_real", False, "AM")
    assert (d.empresa.simples.emissao, d.empresa.simples.recebimento) == ("nao_interessa", "interessa")
    assert "Lucro Real" in d.empresa.texto and "split payment" in d.empresa.texto


def test_semente_do_mapa_tem_os_quatro_beneficios():  # CA003-05 (arquivo)
    m = semente.carregar_mapa(CONFIG)
    assert sorted(b.tributo for b in m.beneficios) == ["Cofins", "ICMS", "IPI", "PIS"]
    assert all(b.regiao == ["AM", "AC", "RO", "RR"] and b.status == "em_duvida" for b in m.beneficios)
    assert {b.base_legal for b in m.beneficios} == {"a preencher pelo fiscal"}


def _sem(d: dict, *caminho):
    alvo = d
    for p in caminho[:-1]:
        alvo = alvo[p]
    del alvo[caminho[-1]]
    return d


INVALIDOS = [
    ("sem regime", lambda d: _sem(d, "empresa", "regime"), "empresa.regime: campo obrigatório ausente"),
    ("sem empresa", lambda d: _sem(d, "empresa"), "empresa: campo obrigatório ausente"),
    (
        "regime fora do domínio",
        lambda d: d["empresa"].update(regime="lucro_arbitrado") or d,
        "empresa.regime: valor não permitido; use um destes:",
    ),
    (
        "campo desconhecido",
        lambda d: d.update(observacao="x") or d,
        "observacao: campo não previsto no formato do Perfil Fiscal",
    ),
    (
        "tema sem palavra-chave",
        lambda d: d["temas"][3].update(palavras_chave=[]) or d,
        "temas[3].palavras_chave: informe ao menos uma palavra-chave",
    ),
    (
        "palavra-chave vazia",
        lambda d: d["temas"][0].update(palavras_chave=["  "]) or d,
        "temas[0].palavras_chave[0]: o texto não pode ficar vazio",
    ),
    (
        "código com maiúscula",
        lambda d: d["temas"][1].update(codigo="Notas") or d,
        "temas[1].codigo: use só letras minúsculas sem acento",
    ),
    (
        "código repetido entre tema e exclusão",
        lambda d: d["exclusoes"][0].update(codigo="locacao") or d,
        "exclusoes[0].codigo: o código 'locacao' já está em uso em temas[0]",
    ),
    (
        "código repetido entre temas",
        lambda d: d["temas"][2].update(codigo="locacao") or d,
        "temas[2].codigo: o código 'locacao' já está em uso em temas[0]",
    ),
    (
        "palavra-chave em tema e exclusão (sem acento nem caixa)",
        lambda d: d["exclusoes"][1]["palavras_chave"].append("SPLIT PAYMENT") or d,
        "exclusoes[1].palavras_chave[5]: a palavra-chave 'SPLIT PAYMENT' também está no tema 'split_payment'",
    ),
    (
        "trilha ZF vazia",
        lambda d: d["trilha_zona_franca"].update(termos=[]) or d,
        "trilha_zona_franca.termos: informe ao menos um termo da trilha Zona Franca",
    ),
    (
        "aprovado_pelo_fiscal como texto",
        lambda d: d.update(aprovado_pelo_fiscal="sim") or d,
        "aprovado_pelo_fiscal: informe verdadeiro ou falso",
    ),
    ("formato desconhecido", lambda d: d.update(versao_formato=2) or d, "versao_formato: valor não permitido"),
]


@pytest.mark.parametrize(("caso", "alterar", "mensagem"), INVALIDOS, ids=[c[0] for c in INVALIDOS])
def test_documento_invalido_tem_mensagem_em_portugues_com_caminho(doc, caso, alterar, mensagem):  # CA003-04
    with pytest.raises(perfil.PerfilInvalido) as erro:
        perfil.validar(alterar(doc))
    assert any(m.startswith(mensagem) for m in erro.value.erros), erro.value.erros
    assert "Perfil Fiscal inválido" in str(erro.value)


def test_documento_que_nao_e_secao_e_recusado():
    with pytest.raises(perfil.PerfilInvalido, match="documento com seções"):
        perfil.validar(["temas"])


def test_todos_os_erros_aparecem_juntos(doc):
    _sem(doc, "empresa", "regime")
    doc["temas"][0]["palavras_chave"] = []
    with pytest.raises(perfil.PerfilInvalido) as erro:
        perfil.validar(doc)
    assert len(erro.value.erros) == 2


def test_hash_canonico_ignora_ordem_de_chaves(doc):
    a = perfil.validar(doc)
    b = perfil.validar(dict(reversed(list(doc.items()))))
    assert perfil.sha256(a) == perfil.sha256(b)


def test_secoes_alteradas(doc):
    a = perfil.validar(doc)
    doc["exclusoes"][5]["palavras_chave"].append("sinistro")
    doc["temas"][0]["ativo"] = False
    assert perfil.secoes_alteradas(a, perfil.validar(doc)) == ["temas", "exclusoes"]
    assert perfil.secoes_alteradas(None, a) == list(perfil.SECOES)


def _vigente(doc: dict) -> perfil.PerfilVigente:
    d = perfil.validar(doc)
    return perfil._vigente_de(
        {
            "numero": 7,
            "conteudo": d.model_dump(mode="json"),
            "conteudo_sha256": perfil.sha256(d),
            "criado_em": datetime(2026, 11, 26, tzinfo=UTC),
        }
    )


def test_perfil_vigente_so_com_temas_ativos_e_texto_para_ia(doc):
    doc["temas"][0]["ativo"] = False  # locacao desativado (D003-13)
    pv = _vigente(doc)
    assert "locacao" not in pv.temas and len(pv.temas) == 12
    assert "seguros" in pv.exclusoes and pv.exclusoes["seguros"].palavras_chave
    assert pv.termos_zona_franca[0] == "Suframa"
    assert pv.texto_para_ia.startswith("A ClearIT apura pelo Lucro Real")
    assert "Revenda de hardware e software (nfe)" in pv.texto_para_ia
    with pytest.raises(TypeError):
        pv.temas["novo"] = None  # type: ignore[index]


def test_para_regras_e_compativel_com_as_regras_da_002(doc):
    from painel.classificacao.regras import ItemParaClassificar, Perfil, Regras

    pv = _vigente(doc)
    r = pv.para_regras()
    assert isinstance(r, Perfil)
    assert r.versao == f"perfil-7/{pv.sha256[:12]}"
    assert r.codigos == frozenset(pv.temas)
    item = ItemParaClassificar(
        item_id="i",
        papel="oficial",
        natureza="documento",
        titulo="Resolução CGIBS",
        fonte_codigo="cgibs-resolucoes",
        paginas=("O split payment será aplicado na liquidação. O cClassTrib passa a ser obrigatório na NF-e.",),
    )
    resultado = Regras(CONFIG / "classificacao.yaml").aplicar(item, r)
    assert {"split_payment", "cclasstrib", "nfe"} <= {t.valor for t in resultado.temas}
