"""Esquemas dos eventos novos da 009 (plano §2.3; T01): validam exemplos e recusam payloads inválidos."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from painel.nucleo.eventos import esquemas as e

AGORA = datetime(2026, 12, 16, 15, 0, tzinfo=UTC)

EXEMPLOS = {
    "coleta.processo_retomado": {"processo": "despachante", "parado_desde": AGORA, "voltou_em": AGORA},
    "fila.normalizada": {"fila": "ia", "pendentes": 3, "atrasada_desde": AGORA, "voltou_em": AGORA},
    "alertas.canal_falhou": {
        "canal": "teams_workflows",
        "lista": "fiscal",
        "codigo": "http_503",
        "tentativas": 4,
        "falhou_em": AGORA,
    },
    "alertas.canal_normalizado": {
        "canal": "teams_workflows",
        "lista": "fiscal",
        "falhou_desde": AGORA,
        "voltou_em": AGORA,
    },
    "alertas.bloqueado_privacidade": {
        "tipo_origem": "relevancia.avaliada",
        "tipo_alerta": "relevancia_alta",
        "ocorrencias": 1,
        "bloqueado_em": AGORA,
    },
    "alertas.sem_rota": {"tipo_origem": "x.novo", "evento_id": 10, "ocorrido_em": AGORA},
}


@pytest.mark.parametrize("tipo", sorted(EXEMPLOS))
def test_exemplo_valido_e_registrado(tipo):
    modelo = e.REGISTRO[tipo]
    assert modelo.categoria == "operacional"
    modelo.model_validate(EXEMPLOS[tipo])


@pytest.mark.parametrize("tipo", sorted(EXEMPLOS))
def test_campo_a_mais_ou_faltando_e_recusado(tipo):
    modelo = e.REGISTRO[tipo]
    with pytest.raises(ValidationError):
        modelo.model_validate({**EXEMPLOS[tipo], "texto_da_norma": "não pode"})
    primeiro = next(iter(EXEMPLOS[tipo]))
    with pytest.raises(ValidationError):
        modelo.model_validate({k: v for k, v in EXEMPLOS[tipo].items() if k != primeiro})


def test_valores_fora_do_dominio():
    with pytest.raises(ValidationError):
        e.CanalFalhou.model_validate({**EXEMPLOS["alertas.canal_falhou"], "canal": "caixa_entrada"})
    with pytest.raises(ValidationError):
        e.FilaNormalizada.model_validate({**EXEMPLOS["fila.normalizada"], "fila": "outra"})


def test_processo_parado_aceita_despachante():
    e.ProcessoParado.model_validate({"processo": "despachante", "ultimo_batimento_em": None})
    with pytest.raises(ValidationError):
        e.ProcessoParado.model_validate({"processo": "outro", "ultimo_batimento_em": None})
