"""Frases do Resumo do dia (módulo puro `painel.resumo_dia.frases`): uma tabela de casos por tipo, saudação por
horário, ordem, junção por item e limite. Nenhuma frase gerada traz "R$"; "aprovada" só aparece dentro do andamento
literal (entre aspas)."""

from __future__ import annotations

import re
from datetime import UTC, date, datetime
from itertools import permutations

import pytest

from painel.nucleo import tempo
from painel.resumo_dia import frases as fr

HOJE = date(2026, 12, 7)
FONTE = fr.Fonte(
    "Receita RTC — Legislação", "oficial", "https://exemplo.invalid/ato", datetime(2026, 12, 7, 12, tzinfo=UTC)
)
_ASPAS = re.compile(r"“[^”]*”")


def _item(**kw) -> fr.ItemNovo:
    base = {
        "item_id": "i1",
        "titulo": "Resolução CGIBS nº 47/2026",
        "razoes": ["Vigência em 3 dias (10/12/2026)", "Tema do seu perfil: Locação"],
        "trechos": ["Art. 2º Esta Resolução entra em vigor em 10 de dezembro de 2026.", "segundo", "terceiro"],
        "fonte": FONTE,
        "avaliado_em_hoje": True,
    }
    return fr.ItemNovo(**(base | kw))


def _gerado(f: fr.Frase) -> str:
    """Texto montado pelo código (sem os trechos, que são citação literal da fonte)."""
    return f"{f.texto} {f.por_que or ''} {f.acao.rotulo}"


def _sem_rs_nem_aprovada_inventada(f: fr.Frase) -> None:
    texto = _gerado(f)
    assert "R$" not in texto
    assert "aprovad" not in _ASPAS.sub("", texto).casefold()


# ---- saudação ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("hora_local", "esperado"),
    [(0, "Boa noite"), (4, "Boa noite"), (5, "Bom dia"), (11, "Bom dia"), (12, "Boa tarde"), (17, "Boa tarde"),
     (18, "Boa noite"), (23, "Boa noite")],
)  # fmt: skip
def test_saudacao_por_horario_de_sao_paulo(hora_local, esperado):
    agora_utc = datetime(2026, 12, 7, hora_local, 30, tzinfo=tempo.FUSO_LOCAL).astimezone(UTC)
    assert fr.saudacao(tempo.para_local(agora_utc)) == esperado


def test_saudacao_usa_o_fuso_e_nao_o_utc():
    agora_utc = datetime(2026, 12, 7, 14, 0, tzinfo=UTC)  # 11h em São Paulo
    assert fr.saudacao(tempo.para_local(agora_utc)) == "Bom dia"


@pytest.mark.parametrize(
    ("nome", "ator", "esperado"),
    [("Ana Maria Souza", "ana", "Ana"), ("  Bia  ", "bia", "Bia"), ("", "leo", "leo"), (None, None, "")],
)
def test_primeiro_nome(nome, ator, esperado):
    assert fr.primeiro_nome(nome, ator) == esperado


# ---- item novo --------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("extra", "rotulo", "href", "urgencia"),
    [
        ({"diagnostico_id": "d1", "diagnostico_estado": "aguardando_revisao"}, "Abrir pré-diagnóstico", "/revisao/d1",
         "alta"),
        ({"diagnostico_id": "d1", "diagnostico_estado": "descartado"}, "Ler e decidir", "/itens/i1", "alta"),
        ({"sinal_buscar_ato": True}, "Buscar o ato oficial", "/itens/i1", "alta"),
        ({"sinal_buscar_ato": True, "diagnostico_id": "d2"}, "Abrir pré-diagnóstico", "/revisao/d2", "alta"),
        ({}, "Ler e decidir", "/itens/i1", "alta"),
        ({"avaliado_em_hoje": False}, "Ler e decidir", "/itens/i1", "media"),
    ],
)  # fmt: skip
def test_item_novo(extra, rotulo, href, urgencia):
    f = fr.frase_item_novo(_item(**extra))
    assert (f.tipo, f.acao.rotulo, f.acao.href, f.urgencia) == ("item_novo", rotulo, href, urgencia)
    assert f.por_que == "Vigência em 3 dias (10/12/2026)"  # razoes[0]
    assert f.texto == "Novo item de relevância alta: Resolução CGIBS nº 47/2026."
    assert f.link == "/itens/i1" and f.fonte == FONTE and f.item_id == "i1"
    assert len(f.trechos) == 2  # no máximo 2 citações
    _sem_rs_nem_aprovada_inventada(f)


def test_item_novo_sem_razoes():
    assert fr.frase_item_novo(_item(razoes=[])).por_que is None


# ---- tramitação -------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("descricao", "situacao", "esperado"),
    [
        ("Aprovada a redação final pela Comissão de Finanças", None,
         "Tramitação de “PLP 108/2024”: “Aprovada a redação final pela Comissão de Finanças”. "
         "Proposição ainda não é norma."),
        ("Remetido ao Senado Federal", "Aguardando apreciação",
         "Tramitação de “PLP 108/2024”: “Remetido ao Senado Federal” (situação na fonte: “Aguardando apreciação”). "
         "Proposição ainda não é norma."),
        ("Apresentado  o parecer\n do relator", "apresentado o parecer",
         "Tramitação de “PLP 108/2024”: “Apresentado o parecer do relator”. Proposição ainda não é norma."),
        ("Leitura em Plenário.", "",
         "Tramitação de “PLP 108/2024”: “Leitura em Plenário.”. Proposição ainda não é norma."),
    ],
)  # fmt: skip
def test_tramitacao_cita_o_andamento_literal_e_avisa_que_nao_e_norma(descricao, situacao, esperado):
    t = fr.Tramitacao("p1", "PLP 108/2024", descricao, situacao, datetime(2026, 12, 6, tzinfo=UTC), FONTE)
    f = fr.frase_tramitacao(t)
    assert f.texto == esperado
    assert f.texto.endswith(fr.AVISO_PROPOSICAO)
    assert (f.tipo, f.urgencia, f.acao.href, f.item_id) == ("tramitacao", "media", "/itens/p1", "p1")
    assert f.trechos == [" ".join(descricao.split())]
    _sem_rs_nem_aprovada_inventada(f)


# ---- vigência ---------------------------------------------------------------------------------------------

ACAO_ANDAMENTO = fr.AcaoAberta("a1", "Ajustar o contrato de locação", "em_andamento", date(2026, 12, 9))
ACAO_ATRASADA = fr.AcaoAberta("a2", "Parametrizar o sistema fiscal", "a_fazer", date(2026, 12, 1))
ACAO_A_FAZER = fr.AcaoAberta("a3", "Revisar a nota de débito", "a_fazer", date(2026, 12, 20))


@pytest.mark.parametrize(
    ("data", "tipo_data", "relevancia", "acoes", "texto", "por_que", "href"),
    [
        (date(2026, 12, 10), "vigencia", "alta", [], "Vigência em 3 dias (10/12/2026): Ato X.", fr.SEM_ACAO,
         "/itens/v1"),
        (date(2026, 12, 7), "producao", "media", [], "Produção de efeitos hoje (07/12/2026): Ato X.", fr.SEM_ACAO,
         "/itens/v1"),
        (date(2026, 12, 8), "vigencia", "alta", [ACAO_ANDAMENTO], "Vigência amanhã (08/12/2026): Ato X.",
         "Ação “Ajustar o contrato de locação” em andamento", "/acoes/a1"),
        (date(2026, 12, 14), "vigencia", "media", [ACAO_A_FAZER, ACAO_ATRASADA],
         "Vigência em 7 dias (14/12/2026): Ato X.",
         "Ação “Parametrizar o sistema fiscal” atrasada", "/acoes/a2"),
        (date(2026, 12, 14), "vigencia", "alta", [ACAO_A_FAZER], "Vigência em 7 dias (14/12/2026): Ato X.",
         "Ação “Revisar a nota de débito” a fazer", "/acoes/a3"),
    ],
)  # fmt: skip
def test_vigencia(data, tipo_data, relevancia, acoes, texto, por_que, href):
    f = fr.frase_vigencia(fr.Vigencia("v1", "Ato X", data, tipo_data, relevancia, FONTE, acoes=acoes), HOJE)
    assert (f.texto, f.por_que, f.acao.href, f.urgencia) == (texto, por_que, href, "alta")
    _sem_rs_nem_aprovada_inventada(f)


@pytest.mark.parametrize(
    ("data", "relevancia"),
    [(date(2026, 12, 6), "alta"), (date(2026, 12, 15), "alta"), (date(2026, 12, 10), "baixa"),
     (date(2026, 12, 10), "nao_se_aplica")],
)  # fmt: skip
def test_vigencia_fora_da_janela_ou_da_relevancia(data, relevancia):
    assert fr.frase_vigencia(fr.Vigencia("v1", "Ato X", data, "vigencia", relevancia, None), HOJE) is None


# ---- revisão ----------------------------------------------------------------------------------------------


def _diag(n: int, *, ref: date | None = None, dia: date | None = HOJE) -> fr.DiagnosticoPendente:
    return fr.DiagnosticoPendente(f"d{n}", f"i{n}", f"Item {n}", ref, dia)


@pytest.mark.parametrize(
    ("diags", "pode", "texto", "por_que", "rotulo", "href", "urgencia", "item_id"),
    [
        ([_diag(1)], True, "Pré-diagnóstico aguardando revisão: Item 1.",
         "Pré-diagnóstico aguardando sua revisão desde hoje",
         "Revisar o pré-diagnóstico", "/revisao/d1", "media", "i1"),
        ([_diag(1, dia=date(2026, 12, 4))], False, "Pré-diagnóstico aguardando revisão: Item 1.",
         "Pré-diagnóstico aguardando sua revisão há 3 dias", "Ver o pré-diagnóstico", "/revisao/d1", "media", "i1"),
        ([_diag(1), _diag(2, dia=date(2026, 12, 6))], True, "2 pré-diagnósticos aguardando revisão.",
         "O mais antigo aguarda há 1 dia", "Abrir a fila de revisão", "/revisao", "media", None),
        ([_diag(1), _diag(2, ref=date(2026, 12, 1))], False, "2 pré-diagnósticos aguardando revisão.",
         "Todos chegaram hoje; há prazo vencido", "Ver a fila de revisão", "/revisao", "alta", None),
    ],
)  # fmt: skip
def test_revisao_agrupada(diags, pode, texto, por_que, rotulo, href, urgencia, item_id):
    f = fr.frase_revisao(diags, HOJE, pode_revisar=pode)
    assert (f.texto, f.por_que, f.acao.rotulo, f.acao.href, f.urgencia, f.item_id) == (
        texto, por_que, rotulo, href, urgencia, item_id)  # fmt: skip
    _sem_rs_nem_aprovada_inventada(f)


def test_revisao_vazia():
    assert fr.frase_revisao([], HOJE, pode_revisar=True) is None


# ---- ações ------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("prazo", "status", "texto", "urgencia"),
    [
        (date(2026, 12, 2), "a_fazer", "Ação “Ajustar o ERP”: atrasada há 5 dias.", "alta"),
        (date(2026, 12, 6), "em_andamento", "Ação “Ajustar o ERP”: atrasada há 1 dia.", "alta"),
        (date(2026, 12, 7), "a_fazer", "Ação “Ajustar o ERP”: vence hoje.", "alta"),
        (date(2026, 12, 8), "a_fazer", "Ação “Ajustar o ERP”: vence em 1 dia.", "media"),
        (date(2026, 12, 14), "em_andamento", "Ação “Ajustar o ERP”: vence em 7 dias.", "media"),
    ],
)
def test_acao(prazo, status, texto, urgencia):
    f = fr.frase_acao(fr.AcaoPendente("a1", "Ajustar o ERP", status, prazo, "i1", "Ato X"), HOJE)
    assert (f.texto, f.urgencia, f.acao.href, f.item_id) == (texto, urgencia, "/acoes/a1", "i1")
    assert f.por_que == f"Prazo {prazo:%d/%m/%Y} · item: Ato X"
    _sem_rs_nem_aprovada_inventada(f)


@pytest.mark.parametrize(("prazo", "status"), [(date(2026, 12, 15), "a_fazer"), (date(2026, 12, 1), "concluida")])
def test_acao_fora_da_janela_ou_fechada(prazo, status):
    assert fr.frase_acao(fr.AcaoPendente("a1", "X", status, prazo, None, None), HOJE) is None


# ---- alertas e coleta -------------------------------------------------------------------------------------

ROTULOS = {"relevancia_alta": "Relevância alta", "lembrete_acao": "Lembrete de ação"}


@pytest.mark.parametrize(
    ("contagens", "texto", "por_que"),
    [
        ({"relevancia_alta": 1}, "1 alerta não lido.", "1 de Relevância alta"),
        ({"lembrete_acao": 1, "relevancia_alta": 2, "outro": 0}, "3 alertas não lidos.",
         "2 de Relevância alta, 1 de Lembrete de ação"),
        ({"tipo_sem_rotulo": 4}, "4 alertas não lidos.", "4 de tipo_sem_rotulo"),
    ],
)  # fmt: skip
def test_alertas(contagens, texto, por_que):
    f = fr.frase_alertas(contagens, ROTULOS)
    assert (f.texto, f.por_que, f.urgencia, f.item_id) == (texto, por_que, "baixa", None)
    assert f.acao.href == "/alertas?estado=nao_lidos"


def test_alertas_sem_nao_lidos():
    assert fr.frase_alertas({}, ROTULOS) is None and fr.frase_alertas({"relevancia_alta": 0}, ROTULOS) is None


@pytest.mark.parametrize(
    ("fontes", "texto", "por_que"),
    [
        (["Câmara"], "1 fonte com falha na coleta.", "Novidades destas fontes podem chegar atrasadas: Câmara"),
        (["A", "B", "C", "D", "E"], "5 fontes com falha na coleta.",
         "Novidades destas fontes podem chegar atrasadas: A, B, C e mais 2"),
    ],
)  # fmt: skip
def test_coleta_so_com_falha(fontes, texto, por_que):
    f = fr.frase_coleta(fontes)
    assert (f.texto, f.por_que, f.urgencia) == (texto, por_que, "media")
    assert fr.frase_coleta([]) is None


# ---- ordem, junção e limite -------------------------------------------------------------------------------


def _todas() -> list[fr.Frase]:
    return [
        fr.frase_alertas({"relevancia_alta": 2}, ROTULOS),  # baixa
        fr.frase_coleta(["Câmara"]),  # media
        fr.frase_item_novo(_item(item_id="n1", avaliado_em_hoje=False)),  # media
        fr.frase_revisao([_diag(1), _diag(2)], HOJE, pode_revisar=True),  # media
        fr.frase_acao(fr.AcaoPendente("a1", "Ajustar o ERP", "a_fazer", date(2026, 12, 3), "x1", "Ato"), HOJE),  # alta
        fr.frase_vigencia(fr.Vigencia("v1", "Ato V", date(2026, 12, 9), "vigencia", "alta", None), HOJE),  # alta
        fr.frase_item_novo(_item(item_id="n2")),  # alta
    ]


def test_ordem_urgencia_depois_tipo():
    exibidas, ha_mais, total = fr.organizar(_todas())
    assert [(f.urgencia, f.tipo) for f in exibidas] == [
        ("alta", "acao"), ("alta", "vigencia"), ("alta", "item_novo"),
        ("media", "item_novo"), ("media", "revisao"), ("media", "coleta"),
        ("baixa", "alerta"),
    ]  # fmt: skip
    assert (ha_mais, total) == (False, 7)


def test_ordem_nao_depende_da_entrada():
    esperado = [f.texto for f in fr.organizar(_todas())[0]]
    for perm in list(permutations(_todas()))[:50]:
        assert [f.texto for f in fr.organizar(perm)[0]] == esperado


def test_vigencia_mais_proxima_primeiro():
    v = [fr.frase_vigencia(fr.Vigencia(f"v{d}", f"Ato {d}", date(2026, 12, d), "vigencia", "alta", None), HOJE)
         for d in (12, 8, 10)]  # fmt: skip
    assert [f.item_id for f in fr.organizar(v)[0]] == ["v8", "v10", "v12"]


def test_limite_de_sete_com_ha_mais():
    muitas = [fr.frase_item_novo(_item(item_id=f"n{i}", titulo=f"Item {i}")) for i in range(10)]
    exibidas, ha_mais, total = fr.organizar(muitas)
    assert len(exibidas) == fr.MAX_FRASES == 7 and ha_mais and total == 10
    assert [f.item_id for f in exibidas] == [f"n{i}" for i in range(7)]  # empate: ordem de chegada


def test_mesmo_item_vira_uma_frase():
    novo = fr.frase_item_novo(_item(item_id="i1", titulo="Ato X"))
    vig = fr.frase_vigencia(fr.Vigencia("i1", "Ato X", date(2026, 12, 10), "vigencia", "alta", None,
                                        acoes=[ACAO_ANDAMENTO]), HOJE)  # fmt: skip
    tram = fr.frase_tramitacao(fr.Tramitacao("i1", "Ato X", "Aprovado o requerimento de urgência", None, None, None))
    acao = fr.frase_acao(fr.AcaoPendente("a1", "Ajustar o contrato de locação", "em_andamento", date(2026, 12, 9),
                                         "i1", "Ato X"), HOJE)  # fmt: skip
    outro = fr.frase_alertas({"relevancia_alta": 1}, ROTULOS)
    exibidas, ha_mais, total = fr.organizar([novo, outro, tram, vig, acao])
    assert total == 2 and not ha_mais
    junta = exibidas[0]
    assert junta.tipo == "vigencia" and junta.tipos == ["vigencia", "item_novo", "acao", "tramitacao"]
    assert junta.texto.startswith("Vigência em 3 dias (10/12/2026): Ato X.")
    assert "Item novo de relevância alta." in junta.texto and junta.texto.count("Ato X") == 2  # título + tramitação
    assert junta.texto.endswith(fr.AVISO_PROPOSICAO)  # a tramitação entra inteira, com o aviso
    assert "Vigência em 3 dias (10/12/2026)" not in (junta.por_que or "")  # o porquê não repete o texto
    assert junta.acao.href == "/acoes/a1" and junta.fonte == FONTE and len(junta.trechos) <= 2
    _sem_rs_nem_aprovada_inventada(junta)


def test_nenhuma_frase_gerada_tem_rs():
    """O código não gera "R$" (só um título ou trecho literal da fonte poderia trazer)."""
    for f in _todas():
        assert "R$" not in _gerado(f)
