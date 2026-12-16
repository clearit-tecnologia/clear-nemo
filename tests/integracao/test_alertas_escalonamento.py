"""Escalonamento de ação atrasada na caixa de entrada (spec 009 CA009-16, T17; spec 006 D006-16, D006-19).

A função da 006 (`painel.revisao.consultas.acoes_para_escalonamento`) é substituída por uma fonte
falsa com o contrato esperado: uma linha por destinatária (as duas administradoras), com a responsável atual."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta

import psycopg
import pytest

from painel.alertas import consultas, entrega, escalonamento
from painel.alertas.canais.base import Envio, Mensagem
from painel.alertas.canais.caixa_entrada import CanalCaixaEntrada
from painel.nucleo import banco as nbanco

pytestmark = pytest.mark.integracao

HOJE = date(2026, 12, 21)  # 6º dia útil depois do prazo de 11/12 (D006-19)
PRAZO = date(2026, 12, 11)
ADMINS = ("teste:ana", "teste:leo")


@pytest.fixture
def con(banco):
    with nbanco.conectar(banco.url_app, autocommit=True) as conexao:
        for ator in ADMINS:
            conexao.execute(
                "INSERT INTO alertas.destinatario (lista, endereco, nome, ator_id, criado_por) "
                "VALUES ('fiscal', %s, %s, %s, 'teste')",
                (f"{ator.split(':')[1]}@demo.invalid", ator, ator),
            )
        yield conexao


def _agora(con) -> datetime:
    return con.execute("SELECT now() AS agora").fetchone()["agora"]


def _linhas(acao_id: str, prazo: date = PRAZO, *, responsavel: str | None = "teste:ana") -> list[dict]:
    return [
        {
            "acao_id": acao_id,
            "prazo": prazo,
            "descricao": "Revisar a cláusula de reajuste",
            "item_id": None,
            "dias_uteis_atraso": 6,
            "destinataria_ator_id": dest,
            "responsavel_ator_id": responsavel,
            "responsavel_nome": "Ana (teste)" if responsavel else None,
        }
        for dest in ADMINS
    ]


def _fonte(linhas):
    return lambda _con, _hoje: linhas


def _alertas(con, acao_id: str) -> list[dict]:
    return con.execute(
        "SELECT * FROM alertas.alerta WHERE tipo_alerta = 'escalonamento_acao' AND conteudo->>'acao_id' = %s "
        "ORDER BY para_ator",
        (acao_id,),
    ).fetchall()


def test_um_aviso_por_administradora_e_sem_duplicar(con):
    acao = str(uuid.uuid4())
    agora = _agora(con)
    assert escalonamento.gerar(con, HOJE, agora, fonte=_fonte(_linhas(acao))) == 2
    assert escalonamento.gerar(con, HOJE, agora, fonte=_fonte(_linhas(acao))) == 0
    alertas = _alertas(con, acao)
    assert [a["para_ator"] for a in alertas] == list(ADMINS)
    assert {a["chave_dedup"] for a in alertas} == {f"escalonamento:{acao}:{PRAZO.isoformat()}:{d}" for d in ADMINS}
    assert all(a["lista"] == "fiscal" and a["prioridade"] == "urgente" for a in alertas)
    assert all("prazo_vencido" in a["marcas"] for a in alertas)
    assert all(a["link"] == f"/acoes/{acao}" for a in alertas)
    # só o canal interno; nenhum e-mail
    canais = con.execute(
        "SELECT DISTINCT e.canal FROM alertas.entrega e JOIN alertas.alerta a ON a.id = e.alerta_id "
        "WHERE a.conteudo->>'acao_id' = %s",
        (acao,),
    ).fetchall()
    assert [r["canal"] for r in canais] == ["caixa_entrada"]


def test_prazo_reprogramado_gera_novo_aviso(con):
    acao = str(uuid.uuid4())
    agora = _agora(con)
    escalonamento.gerar(con, HOJE, agora, fonte=_fonte(_linhas(acao)))
    novo_prazo = PRAZO + timedelta(days=3)
    assert escalonamento.gerar(con, HOJE + timedelta(days=3), agora, fonte=_fonte(_linhas(acao, novo_prazo))) == 2
    assert len(_alertas(con, acao)) == 4


def test_sem_responsavel_pede_que_alguem_pegue(con):
    acao = str(uuid.uuid4())
    escalonamento.gerar(con, HOJE, _agora(con), fonte=_fonte(_linhas(acao, responsavel=None)))
    for a in _alertas(con, acao):
        assert a["titulo"].startswith(escalonamento.SEM_RESPONSAVEL)
        assert escalonamento.SEM_RESPONSAVEL in a["corpo_texto"]
        assert a["conteudo"]["sem_responsavel"] is True


def test_entrega_na_caixa_de_entrada_e_cada_uma_ve_so_o_seu(con):
    acao = str(uuid.uuid4())
    agora = _agora(con)
    escalonamento.gerar(con, HOJE, agora, fonte=_fonte(_linhas(acao)))
    contagem = entrega.entregar(con, agora, CanalCaixaEntrada())
    assert contagem["sucesso"] == 2
    ana, leo = _alertas(con, acao)
    for ator, meu, outro in (("teste:ana", ana, leo), ("teste:leo", leo, ana)):
        ids = {str(a["id"]) for a in consultas.listar(con, ator).alertas}
        assert str(meu["id"]) in ids and str(outro["id"]) not in ids
        assert consultas.nao_lidos_por_tipo(con, ator).get("escalonamento_acao") == 1
        assert consultas.detalhe(con, str(outro["id"]), ator) is None
        assert not consultas.marcar(con, str(outro["id"]), ator, lido=True)
    assert consultas.marcar_todos_lidos(con, "teste:ana", tipo="escalonamento_acao") == 1
    assert consultas.nao_lidos_por_tipo(con, "teste:leo").get("escalonamento_acao") == 1


class _CanalInstavel:
    nome = "caixa_entrada"

    def __init__(self) -> None:
        self.chamadas = 0

    def enviar(self, mensagem: Mensagem, responder_a: str | None = None) -> Envio:
        self.chamadas += 1
        if self.chamadas <= 2:
            return Envio("falha_temporaria", "caixa_entrada:fiscal", codigo="indisponivel")
        return Envio("sucesso", f"caixa_entrada:{mensagem.lista}")


def test_falha_temporaria_tenta_de_novo_sem_duplicar(con):
    acao = str(uuid.uuid4())
    agora = _agora(con)
    escalonamento.gerar(con, HOJE, agora, fonte=_fonte(_linhas(acao)))
    canal = _CanalInstavel()
    assert entrega.entregar(con, agora, canal)["falha_temporaria"] == 2
    assert entrega.entregar(con, agora + timedelta(minutes=2), canal)["sucesso"] == 2
    assert len(_alertas(con, acao)) == 2
    assert escalonamento.gerar(con, HOJE, agora, fonte=_fonte(_linhas(acao))) == 0


def test_sem_funcao_da_006_nada_e_gerado(con):
    from painel.revisao import consultas

    if hasattr(consultas, "acoes_para_escalonamento"):
        pytest.skip("a função da 006 já existe neste banco")
    assert escalonamento.gerar(con, HOJE, _agora(con)) == 0


def test_fonte_006_aceita_dataclass(con, monkeypatch):
    from dataclasses import dataclass

    from painel.revisao import consultas

    @dataclass
    class Linha:
        acao_id: str
        chave: str

    monkeypatch.setattr(consultas, "acoes_para_escalonamento", lambda c, h: [Linha("a", "k")], raising=False)
    assert escalonamento.fonte_006(con, HOJE) == [{"acao_id": "a", "chave": "k"}]


def test_migracao_0022_travas(con):
    with pytest.raises(psycopg.errors.CheckViolation):
        with con.transaction():
            con.execute(
                """INSERT INTO alertas.alerta (tipo_alerta, categoria, lista, chave_dedup, titulo, corpo_texto,
                                               corpo_html, modelo_versao)
                   VALUES ('escalonamento_acao', 'conteudo', 'fiscal', 'x-sem-destinataria', 't', 't', 't', 'v')"""
            )
    acao = str(uuid.uuid4())
    escalonamento.gerar(con, HOJE, _agora(con), fonte=_fonte(_linhas(acao)))
    with pytest.raises(psycopg.errors.CheckViolation):
        with con.transaction():
            con.execute(
                "INSERT INTO alertas.entrega (alerta_id, canal, tentativa, agendada_para, resultado) "
                "VALUES (%s, 'pombo_correio', 1, now(), 'agendada')",
                (_alertas(con, acao)[0]["id"],),
            )
