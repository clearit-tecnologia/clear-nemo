"""Auxiliares comuns às rotas da API: corpo `multipart` já lido pelo `exige`, campos de texto, erros por campo, id de
item e autor da sessão.

Vieram de `painel.web.rotas` (`_formulario`, `feed`, `revisao`) quando as telas Jinja2 saíram do servidor
(20/12/2026, ADR-100): em `painel.web.rotas` ficam só os endereços antigos, que redirecionam para o React.

O corpo do formulário é lido uma vez só: o `exige` já o leu para conferir o CSRF (campo ou cabeçalho) e o Starlette
guarda o resultado; `formulario` devolve o mesmo objeto para a rota `def` (que não pode usar `await`).
"""

from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException, Request
from starlette.datastructures import FormData

from painel.acesso.contexto import ContextoAcesso
from painel.referencia.acesso import LIMITE_JUSTIFICATIVA
from painel.revisao import Autor

LIMITE_CAMPO = 10_000  # lista de palavras-chave/termos ou trecho: acima disso é erro de uso, não conteúdo
# Justificativa das decisões humanas na API: relevância (004) e, desde 20/12/2026, Perfil, Mapa e Referências (003).
# PRESUMIDO(fis-d003-justificativa-10): o mínimo de 10 caracteres da 004/006 vale também para a 003.
JUSTIFICATIVA_MIN, JUSTIFICATIVA_MAX = 10, LIMITE_JUSTIFICATIVA


async def formulario(request: Request) -> FormData:
    return await request.form()


def texto(form: FormData, nome: str, erros: dict[str, str], *, maximo: int = LIMITE_CAMPO) -> str | None:
    """Campo de texto (sem espaços nas pontas) ou None se ausente/vazio. Valor que não é texto (arquivo) ou
    acima de `maximo` caracteres é anotado em `erros[nome]` (e volta None)."""
    valor = form.get(nome)
    if valor is None:
        return None
    if not isinstance(valor, str):
        erros[nome] = "Valor inválido para este campo."
        return None
    valor = valor.strip()
    if len(valor) > maximo:
        erros[nome] = f"O campo tem {len(valor)} caracteres; o limite é {maximo}."
        return None
    return valor or None


def linhas(valor: str | None) -> list[str]:
    """Um item por linha; linhas vazias são ignoradas."""
    return [x.strip() for x in (valor or "").splitlines() if x.strip()]


def adicionar_erro(erros: dict[str, str], chave: str, mensagem: str) -> None:
    erros[chave] = f"{erros[chave]} {mensagem}" if chave in erros else mensagem


def justificativa(valor: str | None, erros: dict[str, str], *, obrigatoria: bool = True) -> str:
    """Justificativa sem espaços nas pontas, entre `JUSTIFICATIVA_MIN` e `JUSTIFICATIVA_MAX` caracteres; o erro vai
    para `erros["justificativa"]`. Opcional (`obrigatoria=False`): vazia passa, mas, se vier, segue o mesmo mínimo."""
    limpa = (valor or "").strip()
    if not limpa:
        if obrigatoria:
            erros["justificativa"] = "Informe a justificativa (obrigatória)."
    elif len(limpa) < JUSTIFICATIVA_MIN:
        erros["justificativa"] = f"A justificativa precisa de pelo menos {JUSTIFICATIVA_MIN} caracteres."
    elif len(limpa) > JUSTIFICATIVA_MAX:
        erros["justificativa"] = f"A justificativa tem {len(limpa)} caracteres; o limite é {JUSTIFICATIVA_MAX}."
    return limpa


def item_id(valor: str) -> str:
    """Id de item na forma canônica; o que não é UUID → 404."""
    try:
        return str(UUID(valor))
    except ValueError:
        raise HTTPException(404, "Item inexistente.") from None


def autor_da_sessao(ctx: ContextoAcesso) -> Autor:
    return Autor(ator=ctx.ator, ator_id=ctx.ator_id, perfil=str(ctx.perfil), ip=ctx.ip, sessao_id=ctx.sessao_id)
