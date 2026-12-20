"""Resumo do dia com tramitação real: o coletor legislativo grava os eventos (servidor falso da Câmara) e a frase cita
o andamento literal com o aviso "Proposição ainda não é norma." (o código nunca diz "aprovada" por conta própria)."""

from __future__ import annotations

import re
from datetime import timedelta

import pytest

from painel.coleta import executor
from painel.nucleo.tempo import RelogioFalso
from painel.resumo_dia.frases import AVISO_PROPOSICAO
from tests.apoio.web import ClienteWeb, app_de_teste
from tests.integracao.coleta_aux import ambiente
from tests.integracao.test_coletor_legislativo import ONZE_SP, _camara, _fonte_camara, _tram

pytestmark = pytest.mark.integracao


def test_tramitacao_relevante_entra_com_o_andamento_literal(banco, servidor, tmp_path):
    t1 = _tram((1, "2026-11-01T10:00", "Apresentação", "Apresentado"))
    t2 = _tram(
        (1, "2026-11-01T10:00", "Apresentação", "Apresentado"),
        (3, "2026-11-20T18:00", "Aprovada", "Aprovado em Plenário o substitutivo"),
    )
    s = _camara(servidor, t1, t2)
    _fonte_camara(banco, s)
    amb = ambiente(banco, tmp_path, relogio=RelogioFalso(ONZE_SP))
    executor.executar(amb, "camara-proposicoes")
    executor.executar(amb, "camara-proposicoes")

    c = ClienteWeb(app_de_teste(banco.url_app, RelogioFalso(ONZE_SP + timedelta(hours=2))))
    assert c.entrar("leo").status_code == 200
    corpo = c.get("/api/resumo-do-dia").json()
    [f] = [f for f in corpo["frases"] if f["tipo"] == "tramitacao"]
    assert f["texto"] == (
        "Tramitação de “PLP 108/2024 — Institui o Comitê Gestor do IBS e altera a LC 214/2025.”: "
        "“Aprovado em Plenário o substitutivo” (situação na fonte: “Aprovada”). " + AVISO_PROPOSICAO
    )
    assert "aprovad" not in re.sub(r"“[^”]*”", "", f["texto"] + (f["por_que"] or "")).casefold()
    assert f["trechos"] == ["Aprovado em Plenário o substitutivo"]
    assert f["fonte"]["papel"] == "complementar" and f["fonte"]["url"].startswith("https://www.camara.leg.br/")
    assert f["acao"] == {"rotulo": "Acompanhar a tramitação", "href": f"/itens/{f['item_id']}"}
    # o andamento não relevante ("Apresentado") não vira frase; uma frase por proposição
    assert sum(1 for x in corpo["frases"] if x["tipo"] == "tramitacao") == 1
    # fora da janela (a captura é de antes da sessão anterior): some
    c2 = ClienteWeb(app_de_teste(banco.url_app, RelogioFalso(ONZE_SP + timedelta(days=2))))
    assert c2.entrar("leo").status_code == 200
    assert not any(x["tipo"] == "tramitacao" for x in c2.get("/api/resumo-do-dia").json()["frases"])
