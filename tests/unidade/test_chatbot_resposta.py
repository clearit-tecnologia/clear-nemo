"""Intenções, validação pós-resposta, gerador extrativo e artefatos do chatbot (spec 007; plano 007 §7.4)."""

from __future__ import annotations

import json
from pathlib import Path
from uuid import uuid4

import pytest

from painel import chatbot
from painel.chatbot import intencao, resposta
from painel.chatbot.busca import TrechoRecuperado, tsquery_ou
from painel.chatbot.resposta import FraseChat, SaidaChat
from painel.nucleo.config import ConfiguracaoInvalida
from painel.nucleo.ia.artefatos import RECURSOS_IA
from painel.nucleo.ia.configuracao import carregar_tarefas

CFG = chatbot.carregar()
TEXTO_1 = (
    "Disciplina o recolhimento na liquidação financeira (split payment) do IBS nas compras governamentais. "
    "O fornecedor de órgão público passa a apropriar o crédito de IBS somente após a confirmação do recolhimento."
)
TEXTO_2 = "Esta Resolução entra em vigor em 01/07/2027, com alíquota de 0,9%."


def _trecho(texto: str, n: int = 1) -> TrechoRecuperado:
    return TrechoRecuperado(n, uuid4(), None, 1, None, texto, f"Ato {n}", "Fonte", None, f"/itens/{n}",
                            1.0, None, n, None, 0.03)  # fmt: skip


TRECHOS = [_trecho(TEXTO_1, 1), _trecho(TEXTO_2, 2)]


def _saida(*frases: tuple[str, list[int]], tipo: str = "resposta") -> SaidaChat:
    return SaidaChat(tipo=tipo, frases=[FraseChat(texto=t, citacoes=c) for t, c in frases])


@pytest.mark.parametrize(
    ("pergunta", "calculo", "svrs"),
    [
        ("Quanto vou pagar de CBS sobre R$ 50 mil?", True, False),
        ("Calcule o IBS da fatura", True, False),
        ("qual é o valor do crédito?", True, False),
        ("Como funciona o split payment?", False, False),
        ("Qual o cClassTrib da locação?", False, True),
        ("CST de serviços de TI", False, True),
        ("custos da obra", False, False),
    ],
)
def test_intencoes(pergunta, calculo, svrs):
    i = intencao.reconhecer(pergunta, CFG)
    assert (i.pedido_calculo, i.tabelas_svrs) == (calculo, svrs)


def test_pedido_de_calculo_sai_do_texto_da_busca():
    i = intencao.reconhecer("Quanto vou pagar de CBS sobre R$ 50 mil?", CFG)
    assert "50" not in i.texto_busca and "pagar" not in i.texto_busca and "cbs" in i.texto_busca


def test_validacao_aceita_resposta_e_tira_marcadores():
    v = resposta.validar(_saida(("Disciplina o split payment do IBS [1].", [1]), ("Vigora em 01/07/2027.", [2])),
                         TRECHOS)  # fmt: skip
    assert v.resultado == "respondida"
    assert v.frases == [{"texto": "Disciplina o split payment do IBS.", "citacoes": [1]},
                        {"texto": "Vigora em 01/07/2027.", "citacoes": [2]}]  # fmt: skip


def test_ca03_citacao_fora_dos_trechos_recuperados():
    v = resposta.validar(_saida(("O split payment vale para todos.", [3])), TRECHOS)
    assert v.resultado == "substituida_citacao" and v.frases == []


@pytest.mark.parametrize(
    ("texto", "citacoes"),
    [("O tributo fica em R$ 4.500,00.", [1]), ("O valor é de 50 mil reais.", [1]), ("Alíquota de 12,5%.", [2])],
)
def test_valor_ou_numero_fora_do_trecho_substitui_por_calculo(texto, citacoes):
    assert resposta.validar(_saida((texto, citacoes)), TRECHOS).resultado == "substituida_calculo"


def test_numero_presente_no_trecho_citado_passa():
    assert resposta.validar(_saida(("A alíquota é de 0,9%.", [2])), TRECHOS).resultado == "respondida"
    # o número tem de estar no trecho citado por AQUELA frase
    assert resposta.validar(_saida(("A alíquota é de 0,9%.", [1])), TRECHOS).resultado == "substituida_calculo"


def test_sem_base_e_resposta_vazia():
    assert resposta.validar(_saida(tipo="sem_base"), TRECHOS).resultado == "sem_base_modelo"
    assert resposta.validar(_saida(), TRECHOS).resultado == "substituida_citacao"


def test_gerador_extrativo_copia_frases_dos_trechos():
    dados = json.loads(resposta.gerar_extrativo(TRECHOS, ["fornec", "credit"]))
    assert dados["tipo"] == "resposta"
    assert dados["frases"][0] == {
        "texto": "O fornecedor de órgão público passa a apropriar o crédito de IBS somente após a confirmação do "
        "recolhimento.",
        "citacoes": [1],
    }
    assert dados["frases"][1]["citacoes"] == [2] and len(dados["frases"]) == 2
    saida = SaidaChat.model_validate_json(resposta.gerar_extrativo(TRECHOS, []))
    assert saida.frases[0].texto.startswith("Disciplina o recolhimento")  # sem lexemas → 1ª frase
    assert resposta.validar(saida, TRECHOS).resultado == "respondida"
    assert json.loads(resposta.gerar_extrativo([], [])) == {"tipo": "sem_base", "frases": []}


def test_schema_versionado_igual_ao_modelo_e_especializacao():
    arquivo = RECURSOS_IA / "schemas" / "chat_resposta" / "v1.json"
    schema = json.loads(arquivo.read_text(encoding="utf-8"))
    assert schema == SaidaChat.model_json_schema()
    especial = resposta.especializar(3)(schema)
    assert especial["$defs"]["FraseChat"]["properties"]["citacoes"]["items"]["enum"] == [1, 2, 3]
    assert (RECURSOS_IA / "prompts" / "chat_resposta" / "v1.txt").is_file()
    tarefa = carregar_tarefas().tarefa("chat_resposta")
    assert (tarefa.prompt.nome, tarefa.schema_.nome) == ("chat_resposta", "chat_resposta")


def test_configuracao_invalida_falha_alto(tmp_path: Path):
    ruim = tmp_path / "chatbot.yaml"
    ruim.write_text("versao_formato: 1\n", encoding="utf-8")
    with pytest.raises(ConfiguracaoInvalida):
        chatbot.carregar(ruim)
    with pytest.raises(ConfiguracaoInvalida):
        chatbot.carregar(tmp_path / "nao-existe.yaml")
    assert CFG.tabelas_svrs.link.startswith("https://") and CFG.tabelas_svrs.presumido == "fis-d001-12-svrs"


def test_tsquery_escapa_aspas():
    assert tsquery_ou(["split", "d'agua"]) == "'split' | 'd''agua'"
