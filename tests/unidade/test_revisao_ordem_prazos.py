"""Funções puras da 006: ordem-v2 (D006-13, CA006-16/17), situação do prazo (D006-03), prazo do jurídico (D006-12)
e conferência de tipo das evidências (D006-05)."""

from __future__ import annotations

import random
from datetime import UTC, date, datetime, timedelta

import pytest

from painel.revisao import evidencias, prazos
from painel.revisao.ordem import AcaoOrdenavel, ordenar

HOJE = date(2026, 12, 1)  # terça-feira
CRIADA = datetime(2026, 11, 30, tzinfo=UTC)


def _a(id_: str, dias: int, esforco: str = "baixo", status: str = "a_fazer", criada: datetime = CRIADA):
    return AcaoOrdenavel(id_, HOJE + timedelta(days=dias), esforco, status, criada)


def _ids(acoes):
    return [p.acao_id for p in ordenar(acoes, HOJE)]


def test_ca006_16_atrasada_primeiro():
    r = ordenar([_a("A", 30), _a("B", 10), _a("C", -2)], HOJE)
    assert [p.acao_id for p in r] == ["C", "B", "A"]
    assert r[0].comece_por_aqui and not r[1].comece_por_aqui
    assert r[0].motivo == "atrasada há 2 dias; esforço baixo" and r[0].regra_versao == "ordem-v2"


def test_ca006_17_menor_esforco_primeiro_na_mesma_faixa():
    r = ordenar([_a("D", 12, "alto"), _a("E", 10, "baixo")], HOJE)
    assert [p.acao_id for p in r] == ["E", "D"]
    assert "menor esforço primeiro" in r[0].motivo and "vence em 10 dias" in r[0].motivo


def test_vence_em_ate_dois_dias_vem_antes_do_esforco():
    assert _ids([_a("baixo_longe", 5, "baixo"), _a("alto_perto", 2, "alto"), _a("hoje", 0, "alto")]) == [
        "hoje",
        "alto_perto",
        "baixo_longe",
    ]


def test_faixas_de_urgencia():
    assert _ids([_a("f3", 120, "baixo"), _a("f2", 60, "baixo"), _a("f1", 25, "alto")]) == ["f1", "f2", "f3"]


def test_mais_atrasada_primeiro_e_encerradas_fora():
    acoes = [_a("x", -1), _a("y", -5, "alto"), _a("ok", -9, status="concluida"), _a("c", 3, status="cancelada")]
    assert _ids(acoes) == ["y", "x"]


def test_deterministica_e_independente_da_entrada():
    rnd = random.Random(7)  # noqa: S311 — embaralhamento reprodutível, sem uso criptográfico
    acoes = [
        _a(f"a{i}", rnd.randint(-10, 150), rnd.choice(["baixo", "medio", "alto"]), criada=CRIADA + timedelta(i))
        for i in range(40)
    ]
    esperado = _ids(acoes)
    for _ in range(5):
        rnd.shuffle(acoes)
        assert _ids(acoes) == esperado
    atrasadas = {a.id for a in acoes if a.prazo < HOJE}
    assert set(esperado[: len(atrasadas)]) == atrasadas


def test_esforco_desconhecido_falha_alto():
    with pytest.raises(ValueError):
        ordenar([_a("x", 3, "enorme")], HOJE)


@pytest.mark.parametrize(
    ("prazo", "status", "esperado"),
    [
        (date(2026, 12, 10), "a_fazer", "no_prazo"),
        (date(2026, 12, 4), "a_fazer", "lembrete_d3"),
        (date(2026, 12, 1), "em_andamento", "vence_hoje"),
        (date(2026, 11, 27), "a_fazer", "atrasada"),  # sexta → 2 dias úteis (seg, ter)
        (date(2026, 11, 24), "a_fazer", "atrasada"),  # terça → exatamente 5 dias úteis
        (date(2026, 11, 23), "a_fazer", "escalar"),  # segunda → 6 dias úteis
        (date(2026, 11, 1), "concluida", None),
    ],
)
def test_situacao_prazo(prazo, status, esperado):
    assert prazos.situacao_prazo({"prazo": prazo, "status": status}, HOJE) == esperado


def test_dias_uteis_e_feriado():
    assert prazos.dias_uteis_entre(date(2026, 11, 26), HOJE) == 3
    assert prazos.dias_uteis_entre(date(2026, 11, 19), date(2026, 11, 23)) == 1  # 20/11 é feriado
    assert prazos.somar_dias_uteis(HOJE, -3) == date(2026, 11, 26)
    assert prazos.somar_dias_uteis(date(2026, 12, 24), 1) == date(2026, 12, 28)  # Natal no meio


def test_prazo_juridico():
    assert prazos.prazo_juridico(HOJE, None) == date(2026, 12, 15)
    assert prazos.prazo_juridico(HOJE, date(2026, 12, 9)) == date(2026, 12, 7)  # 2 dias úteis antes da vigência
    assert prazos.prazo_juridico(HOJE, date(2026, 11, 1)) == HOJE  # vigência já passou: nunca antes de hoje


@pytest.mark.parametrize(
    ("nome", "conteudo", "ok"),
    [
        ("a.pdf", b"%PDF-1.4\n...", True),
        ("a.pdf", b"MZ\x90\x00", False),
        ("a.png", b"\x89PNG\r\n\x1a\nxxx", True),
        ("a.jpg", b"\xff\xd8\xff\xe0", True),
        ("a.csv", b"cnpj;valor\n1;2\n", True),
        ("a.txt", b"\x00\x01binario", False),
        ("a.eml", b"From: alguem\r\nSubject: x\r\n\r\ncorpo", True),
        ("a.msg", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1resto", True),
        ("a.docx", b"PK\x03\x04nao-e-zip", False),
    ],
)
def test_assinatura(nome, conteudo, ok, monkeypatch):
    monkeypatch.chdir(__import__("pathlib").Path(__file__).resolve().parents[2])
    if ok:
        assert evidencias.validar_arquivo(evidencias.ArquivoRecebido(nome, conteudo))[0] == nome
    else:
        with pytest.raises(evidencias.ErroValidacao):
            evidencias.validar_arquivo(evidencias.ArquivoRecebido(nome, conteudo))


def test_extensao_fora_da_lista_e_nome_sem_caminho(monkeypatch):
    monkeypatch.chdir(__import__("pathlib").Path(__file__).resolve().parents[2])
    with pytest.raises(evidencias.ErroValidacao, match="não aceito"):
        evidencias.validar_arquivo(evidencias.ArquivoRecebido("a.exe", b"MZ"))
    assert evidencias.nome_seguro("../../etc/passwd.pdf") == "passwd.pdf"
    with pytest.raises(evidencias.ErroValidacao):
        evidencias.validar_url("javascript:alert(1)")
    assert evidencias.validar_url("https://exemplo.invalid/a") == "https://exemplo.invalid/a"
