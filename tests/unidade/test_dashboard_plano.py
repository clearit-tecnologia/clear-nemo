"""Plano de ação no Dashboard (spec 008 CA008-06; T06): a ordem é a da 006, a 008 só corta, conta e separa as
"minhas ações" (acompanhante = pessoa logada)."""

from __future__ import annotations

from datetime import date, datetime

from painel.dashboard.servico import montar_plano


def _acao(id_: str, status: str, posicao: int | None, *, acompanhante: str = "ana", situacao: str | None = None):
    return {
        "id": id_,
        "descricao": f"Ação {id_}",
        "status": status,
        "executor": "Jurídico",
        "acompanhante": acompanhante,
        "prazo": date(2026, 12, 10),
        "situacao_prazo": situacao,
        "posicao": posicao,
        "comece_por_aqui": posicao == 1,
        "motivo": "m" if posicao else None,
        "criada_em": datetime(2026, 12, 1),
    }


def test_ca008_06_status_ordem_da_006_e_atrasadas():
    acoes = [  # como a 006 devolve: abertas na ordem (com posição), depois as encerradas
        _acao("x", "em_andamento", 1, situacao="atrasada"),
        _acao("y", "a_fazer", 2, acompanhante="bia", situacao="no_prazo"),
        _acao("z", "concluida", None),
        _acao("w", "cancelada", None),
    ]
    p = montar_plano(acoes, "ana")
    assert [a.acao_id for a in p.acoes] == ["x", "y"]  # a 008 não reordena
    assert p.acoes[0].comece_por_aqui and not p.acoes[1].comece_por_aqui
    assert p.acoes[0].atrasada and p.acoes[0].status_rotulo == "Em andamento"
    assert not p.acoes[1].atrasada
    assert p.por_status == {"a_fazer": 1, "em_andamento": 1, "concluida": 1, "cancelada": 1}
    assert (p.total_abertas, p.atrasadas) == (2, 1)
    assert p.acoes[0].href == "/acoes/x" and p.href == "/acoes"


def test_minhas_acoes_filtra_pela_acompanhante_logada():
    acoes = [_acao("x", "a_fazer", 1, acompanhante="bia"), _acao("y", "a_fazer", 2, acompanhante="ana")]
    p = montar_plano(acoes, "ana")
    assert [a.acao_id for a in p.minhas] == ["y"] and p.total_minhas == 1
    assert p.href_minhas == "/acoes?acompanhante=ana"
    assert montar_plano(acoes, "carla").href_minhas is None


def test_escalar_conta_como_atrasada_e_corte_no_limite():
    acoes = [_acao(str(n), "a_fazer", n, situacao="escalar" if n == 1 else "no_prazo") for n in range(1, 11)]
    p = montar_plano(acoes, "ana", limite=8)
    assert len(p.acoes) == 8 and p.total_abertas == 10 and p.atrasadas == 1
