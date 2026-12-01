"""Etapa 003 da semente da demo: garante o Perfil Fiscal v0 e o Mapa v0 (idempotente, pela semente da 003).

Base mínima de que a 004 depende (temas, exclusões e termos da trilha). Clientes e fornecedores fictícios, se a
demo precisar, entram aqui depois.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from painel.demo import ContextoSemente, etapa


@etapa("003")
def semear_003(ctx: ContextoSemente) -> dict[str, Any]:
    from painel.referencia import semente

    return semente.semear(ctx.con, ator=ctx.ator, producao=False, raiz=Path("config"))
