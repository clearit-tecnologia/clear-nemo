"""Auxiliares dos testes da 002: perfil falso, contexto do trabalhador e laço até a fila esvaziar."""

from __future__ import annotations

from pathlib import Path

from painel import trabalhador
from painel.classificacao.regras import Perfil, Tema
from painel.nucleo import fila

PERFIL = Perfil(
    "perfil-teste-1",
    (
        Tema("split_payment", ("split payment", "pagamento dividido")),
        Tema("cclasstrib", ("cClassTrib",)),
        Tema("zona_franca", ("Zona Franca de Manaus",)),
    ),
)


def contexto(banco, amb, **servicos) -> fila.ContextoTrabalho:
    import painel.classificacao  # noqa: F401  (registra tarefas e consumidor)

    return fila.ContextoTrabalho(
        url_banco=banco.url_app,
        relogio=amb.relogio,
        servicos={"armazenamento": amb.armazenamento, "perfil": PERFIL} | servicos,
    )


def processar_tudo(ctx: fila.ContextoTrabalho, filas=("geral",), maximo: int = 200) -> int:
    """Consome eventos e roda as filas até não haver mais nada disponível agora."""
    feitos = 0
    for _ in range(maximo):
        trabalhador.consumir_uma_vez(ctx)
        algum = False
        for f in filas:
            if fila.executar_um(ctx, f) is not None:
                algum, feitos = True, feitos + 1
        if not algum and trabalhador.consumir_uma_vez(ctx) == 0:
            return feitos
    raise AssertionError("a fila não esvaziou")


def caminho_fixtures() -> Path:
    return Path(__file__).resolve().parent.parent / "fixtures"
