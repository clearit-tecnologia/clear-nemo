"""Regras dos alertas (spec 009, plano 009 §6.1): contrato com o REGISTRO, travas de destino e destinos por evento."""

from __future__ import annotations

import pytest

from painel.alertas import regras
from painel.nucleo.eventos.esquemas import REGISTRO

NIVEIS = ("alta", "media", "baixa", "nao_se_aplica")


def test_contrato_todo_tipo_registrado_tem_regra():
    faltam = sorted(set(REGISTRO) - set(regras.REGRAS))
    assert not faltam, f"tipos de evento sem regra de alerta: {faltam}"


def test_nenhuma_regra_para_tipo_inexistente():
    sobram = sorted(set(regras.REGRAS) - set(REGISTRO))
    assert not sobram, f"regras para tipos que não existem no REGISTRO: {sobram}"


def _payloads():
    for nivel in NIVEIS:
        for base in (False, True):
            yield {"relevancia_final": nivel, "linha_de_base": base, "item_id": "x"}


@pytest.mark.parametrize("tipo", sorted(REGISTRO))
def test_travas_valem_para_toda_regra(tipo):
    categoria = REGISTRO[tipo].categoria
    for p in _payloads():
        for d in regras.rotear(tipo, categoria, p):
            alvo = d.categoria if d.modo in ("resumo_diario", "resumo_semanal") else categoria
            assert not (alvo == "conteudo" and d.lista == "equipe_clearai"), tipo
            assert not (alvo == "seguranca" and d.lista == "fiscal"), tipo


@pytest.mark.parametrize(
    ("categoria", "lista"), [("conteudo", "equipe_clearai"), ("seguranca", "fiscal"), ("operacional", "diretoria")]
)
def test_trava_recusa(categoria, lista):
    with pytest.raises(regras.TravaViolada):
        regras.conferir_trava(categoria, lista)


def test_trava_recusa_regra_mal_escrita(monkeypatch):
    monkeypatch.setitem(
        regras.REGRAS,
        "relevancia.avaliada",
        lambda p: (regras.Destino("equipe_clearai", "imediato", "relevancia_alta", "conteudo"),),
    )
    with pytest.raises(regras.TravaViolada):
        regras.rotear("relevancia.avaliada", "conteudo", {"relevancia_final": "alta"})


@pytest.mark.parametrize(
    ("nivel", "base", "esperado"),
    [
        ("alta", False, [("fiscal", "imediato")]),
        ("media", False, [("fiscal", "resumo_diario")]),
        ("baixa", False, [("fiscal", "resumo_semanal")]),
        ("nao_se_aplica", False, []),
        ("alta", True, []),
    ],
)
def test_relevancia(nivel, base, esperado):
    destinos = regras.rotear("relevancia.avaliada", "conteudo", {"relevancia_final": nivel, "linha_de_base": base})
    assert [(d.lista, d.modo) for d in destinos] == esperado


def test_destinos_dos_eventos_operacionais_e_de_seguranca():
    def destinos(tipo):
        return {(d.lista, d.modo) for d in regras.rotear(tipo, REGISTRO[tipo].categoria, {})}

    assert destinos("coleta.sem_sucesso_24h") == {
        ("fiscal", "episodio_abertura"),
        ("equipe_clearai", "episodio_abertura"),
    }
    assert destinos("coleta.falha") == set()  # a falha isolada não alerta (D001-16)
    assert destinos("coleta.fonte_em_silencio") == {
        ("fiscal", "resumo_diario"),
        ("equipe_clearai", "episodio_abertura"),
    }
    assert destinos("seguranca.acesso_bloqueado") == {("equipe_clearai", "imediato"), ("fiscal", "resumo_diario")}
    assert destinos("diagnostico.gerado") == {("fiscal", "continuacao")}
    assert (
        destinos("mapa.sugestao_registrada") == destinos("referencia.carga_recebida") == {("fiscal", "resumo_diario")}
    )
    for tipo in (
        "relevancia.pendente",
        "diagnostico.falhou",
        "classificacao.pendente",
        "classificacao.extracao_falhou",
        "classificacao.diff_nt_falhou",
    ):
        assert destinos(tipo) == {("fiscal", "imediato")}, tipo


def test_destinos_novos_da_t02():  # plano 009 §6.1
    def destinos(tipo):
        return {(d.lista, d.modo, d.tipo_alerta) for d in regras.rotear(tipo, REGISTRO[tipo].categoria, {})}

    for abre, fecha in (
        ("coleta.processo_parado", "coleta.processo_retomado"),
        ("ia.indisponivel", "ia.normalizada"),
        ("fila.atrasada", "fila.normalizada"),
    ):
        assert destinos(abre) == {(lista, "episodio_abertura", "infraestrutura") for lista in regras.LISTAS}, abre
        assert destinos(fecha) == {(lista, "episodio_encerramento", "normalizacao") for lista in regras.LISTAS}, fecha
    for tipo in ("seguranca.credencial_ausente", "seguranca.credencial_recusada"):
        assert destinos(tipo) == {("equipe_clearai", "imediato", "seguranca")}, tipo
    assert destinos("alertas.canal_falhou") == {("equipe_clearai", "episodio_abertura", "canal")}
    assert destinos("alertas.canal_normalizado") == {("equipe_clearai", "episodio_encerramento", "normalizacao")}
    for tipo in ("alertas.bloqueado_privacidade", "alertas.sem_rota"):
        assert destinos(tipo) == {("equipe_clearai", "imediato", "infraestrutura")}, tipo


def test_sem_regra():
    with pytest.raises(regras.SemRegra):
        regras.rotear("inexistente.tipo", "conteudo", {})
