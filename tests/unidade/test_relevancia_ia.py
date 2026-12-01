"""Camada 2 e Sugestão da IA sem banco: contrato schema = pydantic, especialização, validação de trechos
(CA004-06, CA004-17), entrada da D004-15 e renderização dos prompts."""

from __future__ import annotations

import json
import string
from types import SimpleNamespace

import pytest

from painel.nucleo.fila import FalhaTemporaria
from painel.nucleo.ia.privacidade import GuardaPrivacidade
from painel.nucleo.ia.servico import montar_mensagens
from painel.nucleo.ia.tipos import SaidaValidada
from painel.relevancia import camada2, sugestao
from painel.relevancia.ia_modelos import SaidaRelevancia, SaidaSugestao
from tests.unidade.test_relevancia_apoio import RAIZ, cfg, perfil

RECURSOS = RAIZ / "src" / "painel" / "recursos_ia"
TEXTO = "Altera a alíquota de referência do IBS. O crédito de IBS passa a ser apropriado na liquidação."


@pytest.mark.parametrize(("nome", "modelo"), [("relevancia", SaidaRelevancia), ("relevancia_sugestao", SaidaSugestao)])
def test_contrato_schema_igual_ao_pydantic(nome, modelo):
    arquivo = RECURSOS / "schemas" / nome / "v1.json"
    assert json.loads(arquivo.read_text(encoding="utf-8")) == modelo.model_json_schema()


def _saida(**kw) -> SaidaRelevancia:
    base = {
        "relevancia": "media",
        "justificativa": "Afeta créditos de IBS da ClearIT.",
        "trechos": ["O crédito de IBS passa a ser apropriado na liquidação."],
        "temas": [],
        "alteracoes": [],
    }
    return SaidaRelevancia.model_validate(base | kw)


def _validar(s: SaidaRelevancia, leiaute: bool = False):
    return camada2.validar(s, TEXTO, paginas=(TEXTO,), codigos_temas=perfil().codigos_temas, leiaute_resolvido=leiaute)


def test_trecho_inventado_rejeita_a_saida_inteira():  # CA004-06
    with pytest.raises(camada2.TrechoInventado) as erro:
        _validar(_saida(trechos=["O crédito de IBS passa a ser apropriado na liquidação.", "Trecho que não existe."]))
    assert erro.value.causa == "saida_invalida"


def test_alteracao_sem_trecho_cai_e_nao_vira_estrutural():  # CA004-17
    r = _validar(_saida(alteracoes=[{"tipo": "aliquota", "trecho": "Altera a alíquota para 30%."}]))
    assert r.alteracoes == () and not r.estrutural
    assert [(d.campo, d.motivo) for d in r.descartes] == [("alteracoes", "trecho_nao_encontrado")]


def test_alteracao_com_trecho_literal_e_estrutural():
    r = _validar(_saida(alteracoes=[{"tipo": "aliquota", "trecho": "Altera a alíquota de referência do IBS."}]))
    assert r.estrutural and r.alteracoes[0][2] == 1


def test_tema_fora_do_perfil_e_leiaute_resolvido_caem():
    r = _validar(
        _saida(
            temas=[{"codigo": "inexistente", "trecho": "Altera a alíquota de referência do IBS."}],
            alteracoes=[{"tipo": "leiaute", "trecho": "Altera a alíquota de referência do IBS."}],
        ),
        leiaute=True,
    )
    assert sorted(d.motivo for d in r.descartes) == ["alteracao_resolvida_por_regra", "tema_inexistente"]


def test_especializacao():
    schema = json.loads((RECURSOS / "schemas" / "relevancia" / "v1.json").read_text(encoding="utf-8"))
    s = camada2.especializar(frozenset({"locacao", "nfe"}), True)(schema)
    assert s["$defs"]["TemaRelevanciaIA"]["properties"]["codigo"] == {"enum": ["locacao", "nfe"]}
    assert "leiaute" not in s["$defs"]["AlteracaoIA"]["properties"]["tipo"]["enum"]


def test_entrada_da_d004_15():
    oficial = camada2.EntradaCamada2("i", "oficial", "Título", resumo="Ementa", paginas=("x" * 1500,))
    assert camada2.texto_norma(oficial, cfg())["texto"] == "x" * 1000
    noticia = camada2.EntradaCamada2("i", "complementar", "Manchete", resumo="Resumo RSS", paginas=("ignorado",))
    assert camada2.texto_norma(noticia, cfg()) == {"titulo": "Manchete", "texto": "Resumo RSS"}


@pytest.mark.parametrize("nome", ["relevancia", "relevancia_sugestao"])
def test_prompts_renderizam_com_as_variaveis_fornecidas(nome):
    e = camada2.EntradaCamada2("i", "oficial", "Título", paginas=(TEXTO,), tributos=("IBS",))
    if nome == "relevancia":
        variaveis = camada2.texto_norma(e, cfg()) | camada2.contexto(e, perfil(), "Resumo agregado.")
    else:
        variaveis = {"titulo": "T", "texto": TEXTO, "perfil": "p", "relevancia": "alta", "motivos": "m",
                     "data_referencia": "d"}  # fmt: skip
    for k, v in variaveis.items():
        if k not in ("titulo", "texto"):
            GuardaPrivacidade().exigir_limpo(k, v)  # contexto da ClearIT sem CNPJ/CPF (P4)
    bruto = (RECURSOS / "prompts" / nome / "v1.txt").read_text(encoding="utf-8")
    mensagens = montar_mensagens(string.Template(bruto).substitute(variaveis))
    assert [m.papel for m in mensagens] == ["system", "user"]


class _ServicoFalso:
    adaptador = SimpleNamespace(nome="fixo")

    def __init__(self, resultado):
        self.resultado = resultado

    def executar(self, tarefa, **kw):
        if isinstance(self.resultado, Exception):
            raise self.resultado
        return SaidaValidada(self.resultado, 7, "fixo", "fixo", 1, 1, kw["texto_norma"])


def _gerar(resultado):
    return sugestao.gerar(_ServicoFalso(resultado), titulo="T", texto=TEXTO, perfil=perfil(), relevancia="alta",
                          motivos="vigencia_proxima", data_referencia="vigência em 01/01/2027")  # fmt: skip


def test_sugestao_ok():
    s = _gerar(SaidaSugestao(atencao="prioritaria", justificativa="Muda o crédito de IBS.",
                             trechos=["O crédito de IBS passa a ser apropriado na liquidação."]))  # fmt: skip
    assert (s.resultado, s.atencao, s.adaptador, s.ia_chamada_id) == ("ok", "prioritaria", "fixo", 7)


def test_sugestao_com_trecho_inventado_vira_falha():
    s = _gerar(SaidaSugestao(atencao="normal", justificativa="Sem efeito direto.", trechos=["Não existe no texto."]))
    assert (s.resultado, s.causa, s.atencao) == ("falha", "trecho_nao_encontrado", None)


def test_sugestao_com_saida_invalida_vira_falha():
    falha = FalhaTemporaria("saida_invalida", "fora do schema")
    falha.ia_chamada_id = 9  # type: ignore[attr-defined]
    s = _gerar(falha)
    assert (s.resultado, s.causa, s.ia_chamada_id) == ("falha", "saida_invalida", 9)
