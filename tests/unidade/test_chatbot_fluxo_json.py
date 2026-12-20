"""Leitura incremental de `frases[]` na saída em streaming do `chat_resposta` (spec 007, CA007-07)."""

from __future__ import annotations

import json

import pytest

from painel.chatbot.fluxo_json import LeitorFrases

SAIDA = {  # ordem do schema v2: frases antes da decisão
    "frases": [
        {"texto": 'Com aspas "x", colchetes [1] e chaves {y}.', "citacoes": [1]},
        {"texto": "Segunda frase \\ com barra.", "citacoes": [2, 3]},
    ],
    "tipo": "resposta",
}


@pytest.mark.parametrize("passo", [1, 2, 5, 13, 1000])
def test_cada_frase_sai_quando_fecha_qualquer_que_seja_o_corte(passo):
    texto = json.dumps(SAIDA, ensure_ascii=False)
    leitor, saidas, ate_primeira = LeitorFrases(), [], None
    for i in range(0, len(texto), passo):
        novos = leitor.alimentar(texto[i : i + passo])
        if novos and ate_primeira is None:
            ate_primeira = i + passo
        saidas += novos
    assert saidas == SAIDA["frases"]
    assert leitor.tipo == "resposta"
    if passo < 50:  # a primeira frase sai antes do fim do documento
        assert ate_primeira < len(texto)


def test_tipo_depois_das_frases_e_objeto_invalido():
    leitor = LeitorFrases()
    assert leitor.alimentar('{"frases": [{"texto": "a", "citacoes": [1]}], "tipo": "sem_base"}') == [
        {"texto": "a", "citacoes": [1]}
    ]
    assert leitor.tipo == "sem_base"
    leitor = LeitorFrases()
    assert leitor.alimentar('{"tipo": "resposta", "frases": [{"texto": "a", "citacoes": [1,]}]}') == [None]


def test_chaves_aninhadas_fora_de_frases_sao_ignoradas():
    leitor = LeitorFrases()
    texto = '{"extra": {"frases": [{"texto": "não"}]}, "tipo": "resposta", "frases": []}'
    assert leitor.alimentar(texto) == [] and leitor.tipo == "resposta"


@pytest.mark.parametrize("passo", [1, 3, 7])
def test_schema_v2_frases_saem_antes_do_tipo(passo):
    """Schema v2: as frases são emitidas enquanto `tipo` ainda não foi lido; a decisão chega só no fim."""
    texto = json.dumps(SAIDA, ensure_ascii=False, indent=2)  # o Qwen formata com quebras e indentação
    leitor, tipos_ao_emitir = LeitorFrases(), []
    for i in range(0, len(texto), passo):
        for _ in leitor.alimentar(texto[i : i + passo]):
            tipos_ao_emitir.append(leitor.tipo)
    assert tipos_ao_emitir == [None, None] and leitor.tipo == "resposta"


def test_sem_base_com_frases_vazias():
    leitor = LeitorFrases()
    assert leitor.alimentar('{"frases": [], "tipo": "sem_base"}') == [] and leitor.tipo == "sem_base"


def test_ordem_da_v1_continua_lida():
    leitor = LeitorFrases()
    assert leitor.alimentar('{"tipo": "resposta", "frases": [{"texto": "a", "citacoes": [1]}]}') == [
        {"texto": "a", "citacoes": [1]}
    ]
    assert leitor.tipo == "resposta"
