"""Auditoria dos eventos de acesso da web (spec 010 §5.3): entrada, saída, entrada recusada e acesso negado.

Cada registro é gravado na sua própria transação e confirmado na hora (a conexão da web é autocommit), para
não se perder com o rollback de uma operação recusada. Nunca se grava senha nem token.
A justificativa é fixa, do sistema: a regra de justificativa obrigatória para `tipo_ator="pessoa"` continua.
"""

from __future__ import annotations

import logging

import psycopg

from painel.acesso.contexto import ContextoAcesso
from painel.nucleo import auditoria

log = logging.getLogger(__name__)

ENTIDADE_SESSAO = "acesso.sessao"
ENTIDADE_ROTA = "acesso.rota"
ORIGEM = "web"
LIMITE_ATOR = 80


def _ator_recusado(usuario: str | None) -> str:
    """Só o usuário de uma conta conhecida vai para a auditoria: o que não é conta pode ser, por exemplo, a
    senha digitada no campo errado."""
    if not usuario:
        return "desconhecido"
    limpo = "".join(c for c in usuario.strip().lower() if c.isalnum() or c in "._-")[:LIMITE_ATOR]
    return limpo or "desconhecido"


def login(con: psycopg.Connection, ctx: ContextoAcesso, *, provedor: str) -> None:
    with con.transaction():
        auditoria.registrar(
            con,
            ator=ctx.ator,
            tipo_ator="pessoa",
            entidade=ENTIDADE_SESSAO,
            entidade_id=str(ctx.sessao_id),
            operacao="login",
            antes=None,
            depois={"provedor": provedor, "perfil": str(ctx.perfil)},
            justificativa=f"entrada pelo provedor {provedor}",
            origem=ORIGEM,
            ator_id=ctx.ator_id,
            perfil=str(ctx.perfil),
            ip=ctx.ip,
            sessao_id=ctx.sessao_id,
        )


def logout(con: psycopg.Connection, ctx: ContextoAcesso) -> None:
    with con.transaction():
        auditoria.registrar(
            con,
            ator=ctx.ator,
            tipo_ator="pessoa",
            entidade=ENTIDADE_SESSAO,
            entidade_id=str(ctx.sessao_id),
            operacao="logout",
            antes=None,
            depois=None,
            justificativa="saída pelo botão Sair",
            origem=ORIGEM,
            ator_id=ctx.ator_id,
            perfil=str(ctx.perfil),
            ip=ctx.ip,
            sessao_id=ctx.sessao_id,
        )


def login_recusado(
    con: psycopg.Connection, *, usuario_conhecido: str | None, motivo: str, ip: str | None, provedor: str
) -> None:
    """`motivo` é código fechado (`senha_incorreta`, `conta_inexistente`, `bloqueado`, `csrf`,
    `csrf_em_excesso`: linha única que agrega as recusas por CSRF de um IP acima do limite da janela).
    `usuario_conhecido`: o usuário, só se for uma conta existente; senão None ("desconhecido")."""
    ator = _ator_recusado(usuario_conhecido)
    with con.transaction():
        auditoria.registrar(
            con,
            ator=ator,
            tipo_ator="pessoa",
            entidade=ENTIDADE_SESSAO,
            entidade_id="entrada",
            operacao="login_recusado",
            antes=None,
            depois={"motivo": motivo, "provedor": provedor},
            justificativa=f"entrada recusada pelo painel ({motivo})",
            origem=ORIGEM,
            ip=ip,
        )
    log.warning("entrada recusada", extra={"motivo": motivo, "ip": ip})


def acesso_negado(
    con: psycopg.Connection, ctx: ContextoAcesso, *, metodo: str, rota: str, permissao: str, motivo: str
) -> None:
    """`rota` é o modelo da rota (sem parâmetros); `motivo`: `perfil` ou `csrf`."""
    with con.transaction():
        auditoria.registrar(
            con,
            ator=ctx.ator,
            tipo_ator="pessoa",
            entidade=ENTIDADE_ROTA,
            entidade_id=f"{metodo} {rota}",
            operacao="acesso_negado",
            antes=None,
            depois={"metodo": metodo, "rota": rota, "permissao": permissao, "motivo": motivo},
            justificativa=f"acesso negado pelo painel ({motivo})",
            origem=ORIGEM,
            ator_id=ctx.ator_id,
            perfil=str(ctx.perfil),
            ip=ctx.ip,
            sessao_id=ctx.sessao_id,
        )
    log.warning("acesso negado", extra={"motivo": motivo, "permissao": permissao, "rota": rota, "metodo": metodo})
