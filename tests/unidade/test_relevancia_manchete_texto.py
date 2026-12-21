"""Texto do trabalho da manchete (D004-20, adendo de 21/12/2026): ementa primeiro, sem sumário, números de página e
cabeçalhos repetidos, até `manchete.max_caracteres` (limitado pelos tokens de entrada da tarefa)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from painel.nucleo.config import ConfiguracaoInvalida
from painel.nucleo.ia.configuracao import carregar_tarefas
from painel.relevancia import config
from painel.relevancia import manchete as m
from tests.unidade.test_relevancia_apoio import RAIZ, cfg

TITULO = "ATO CONJUNTO RFB/CGIBS Nº 12, DE 9 DE DEZEMBRO DE 2026"
CABECALHO = "DIÁRIO OFICIAL DA UNIÃO - Seção 1 - Edição 233"
SUMARIO = f"""{TITULO}
SUMÁRIO
CAPÍTULO I......................................................... 6
DISPOSIÇÕES PRELIMINARES .......................................... 6
Do Bilhete de Passagem Eletrônico para Transporte Metropolitano
e do Bilhete de Passagem Eletrônico ............................... 12
Seção II . . . . . . . . . . . . . . . . . . . . . . . . . . . . . 7
"""
CORPO = f"""{CABECALHO}
{TITULO}
Dispõe sobre a emissão dos documentos fiscais eletrônicos.
Art. 1º Este Ato Conjunto dispõe sobre a NF-e com IBS e CBS.
2
"""
CORPO_2 = f"""{CABECALHO}
Página 3 de 40
Art. 2º A NF-e deve informar o cClassTrib.
"""


def test_sumario_numero_de_pagina_e_cabecalho_repetido_saem():
    t = m.texto_para_manchete(titulo=TITULO, paginas=(SUMARIO, CORPO, CORPO_2), max_caracteres=6000)
    assert t.splitlines() == [
        CABECALHO,  # primeira ocorrência fica; a repetição da página seguinte sai
        "Dispõe sobre a emissão dos documentos fiscais eletrônicos.",
        "Art. 1º Este Ato Conjunto dispõe sobre a NF-e com IBS e CBS.",
        "Art. 2º A NF-e deve informar o cClassTrib.",
    ]
    assert "SUMÁRIO" not in t and "Bilhete" not in t  # entrada de sumário quebrada em duas linhas também sai
    assert TITULO not in t  # o título vai à parte (variável `titulo` do prompt)


def test_ementa_vem_primeiro_e_nao_se_repete():
    t = m.texto_para_manchete(titulo="Resolução", ementa="Altera o regulamento do IBS.", paginas=("Art. 1º Fica...",),
                              max_caracteres=6000)  # fmt: skip
    assert t.splitlines() == ["Altera o regulamento do IBS.", "Art. 1º Fica..."]
    ja_no_texto = m.texto_para_manchete(
        titulo="Resolução", ementa="Altera o regulamento\ndo IBS.", paginas=("Altera o regulamento do\nIBS.\nArt. 1º",),
        max_caracteres=6000,
    )  # fmt: skip
    assert ja_no_texto.count("regulamento") == 1


def test_ato_que_altera_outro_mantem_o_conteudo_entre_pontilhados():
    texto = """“Art. 11. ....................
........................................
1. a base de cálculo corresponderá ao valor de cada parcela paga
no § 5º-A;
........................................” (NR)"""
    t = m.texto_para_manchete(titulo="RESOLUÇÃO CGIBS Nº 23", paginas=(texto,), max_caracteres=6000)
    assert t.splitlines() == [
        "“Art. 11. ....................",
        "1. a base de cálculo corresponderá ao valor de cada parcela paga",
        "no § 5º-A;",
        "........................................” (NR)",
    ]


def test_limite_corta_em_linha_inteira():
    paginas = ("\n".join(f"Art. {i}º Linha de texto número {i} do ato normativo." for i in range(1, 400)),)
    t = m.texto_para_manchete(titulo="T", ementa="Ementa do ato.", paginas=paginas, max_caracteres=1000)
    assert len(t) <= 1000 and t.startswith("Ementa do ato.\nArt. 1º")
    assert t.endswith("do ato normativo.")  # não corta no meio da linha


def test_sem_texto_vai_so_o_titulo():
    assert m.texto_para_manchete(titulo="CAS atualiza normas", paginas=(), max_caracteres=6000) == ""
    assert m.texto_para_manchete(titulo="Notícia", ementa="Resumo RSS.", max_caracteres=6000) == "Resumo RSS."


def test_limite_respeita_os_tokens_da_tarefa():
    tarefa = carregar_tarefas(RAIZ / "config" / "ia.yaml").tarefa(m.TAREFA)
    assert cfg().manchete.max_caracteres == 6000
    assert m.limite_texto(6000, tarefa) == 6000  # 4500 tokens de entrada comportam 6000 caracteres de texto
    assert m.limite_texto(6000, SimpleNamespace(max_tokens_entrada=2000)) == 4000
    assert m.limite_texto(6000, None) == 6000


def test_config_manchete_opcional_e_validada(tmp_path):
    bruto = (RAIZ / "config" / "relevancia.yaml").read_text(encoding="utf-8")
    sem = tmp_path / "sem.yaml"
    sem.write_text(bruto.replace("manchete:\n  max_caracteres: 6000\n", ""), encoding="utf-8")
    assert config.carregar(sem).manchete.max_caracteres == 6000  # padrão
    ruim = tmp_path / "ruim.yaml"
    ruim.write_text(bruto.replace("max_caracteres: 6000", "max_caracteres: 10"), encoding="utf-8")
    with pytest.raises(ConfiguracaoInvalida):
        config.carregar(ruim)
