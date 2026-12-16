"""Sessões web guardadas no PostgreSQL (plano 010 §1 e §5.2; D010-03).

O cookie só carrega um token opaco (`secrets.token_urlsafe(32)`); no banco fica só o SHA-256 dele. A sessão
expira após `inatividade` sem uso e, de qualquer forma, em `maxima` após a entrada. `ultimo_uso_em` é
atualizado no máximo uma vez por minuto. Cada entrada gera um token novo. Consultas automáticas da tela (o aviso
de informações novas, `GET /api/estado`) carregam a sessão sem tocá-la (`tocar=False`): uma aba aberta não pode
manter a sessão viva sem uso (D010-03, ADR-94 do plano 008).
"""

from __future__ import annotations

import hashlib
import logging
import secrets
from datetime import timedelta
from typing import Literal
from uuid import UUID

import psycopg

from painel.acesso import csrf
from painel.acesso.contexto import ContextoAcesso, Identidade
from painel.acesso.perfis import Perfil
from painel.nucleo.tempo import Relogio

log = logging.getLogger(__name__)

INATIVIDADE_PADRAO = timedelta(minutes=30)
MAXIMA_PADRAO = timedelta(hours=8)
INTERVALO_TOQUE = timedelta(minutes=1)
LIMITE_USER_AGENT = 512

MotivoEncerramento = Literal["logout", "inatividade", "expirada", "perfil_alterado"]


def _hash(token: str) -> bytes:
    return hashlib.sha256(token.encode("utf-8")).digest()


def criar(
    con: psycopg.Connection,
    identidade: Identidade,
    *,
    ip: str | None,
    user_agent: str | None,
    relogio: Relogio,
    maxima: timedelta = MAXIMA_PADRAO,
) -> tuple[str, ContextoAcesso]:
    """Cria a sessão e devolve (token para o cookie, contexto). O token não é gravado nem registrado."""
    token = secrets.token_urlsafe(32)
    agora = relogio.agora()
    sessao_id = con.execute(
        "INSERT INTO acesso.sessao (token_sha256, ator, ator_id, nome, perfil, ip, user_agent, criada_em, "
        "ultimo_uso_em, expira_em) VALUES (%s, %s, %s, %s, %s, %s::inet, %s, %s, %s, %s) RETURNING id",
        (
            _hash(token),
            identidade.ator,
            identidade.ator_id,
            identidade.nome,
            str(identidade.perfil),
            ip,
            (user_agent or "")[:LIMITE_USER_AGENT] or None,
            agora,
            agora,
            agora + maxima,
        ),
    ).fetchone()["id"]
    ctx = ContextoAcesso(
        ator=identidade.ator,
        ator_id=identidade.ator_id,
        nome=identidade.nome,
        perfil=identidade.perfil,
        sessao_id=sessao_id,
        ip=ip,
        csrf_token=csrf.token_de_sessao(token),
    )
    return token, ctx


def carregar(
    con: psycopg.Connection,
    token: str | None,
    *,
    ip: str | None,
    relogio: Relogio,
    inatividade: timedelta = INATIVIDADE_PADRAO,
    tocar: bool = True,
) -> ContextoAcesso | None:
    """Contexto da sessão do token, ou None (inexistente, encerrada, expirada ou inativa). Sessão vencida
    encontrada aqui é encerrada com o motivo correspondente. Com `tocar=False`, `ultimo_uso_em` não muda."""
    if not token or len(token) > 128:
        return None
    linha = con.execute(
        "SELECT id, ator, ator_id, nome, perfil, ultimo_uso_em, expira_em, encerrada_em "
        "FROM acesso.sessao WHERE token_sha256 = %s",
        (_hash(token),),
    ).fetchone()
    if linha is None or linha["encerrada_em"] is not None:
        return None
    agora = relogio.agora()
    if agora >= linha["expira_em"]:
        encerrar(con, linha["id"], "expirada", relogio=relogio)
        return None
    if agora - linha["ultimo_uso_em"] >= inatividade:
        encerrar(con, linha["id"], "inatividade", relogio=relogio)
        return None
    if tocar and agora - linha["ultimo_uso_em"] >= INTERVALO_TOQUE:
        con.execute(
            "UPDATE acesso.sessao SET ultimo_uso_em = %s WHERE id = %s AND encerrada_em IS NULL",
            (agora, linha["id"]),
        )
    return ContextoAcesso(
        ator=linha["ator"],
        ator_id=linha["ator_id"],
        nome=linha["nome"],
        perfil=Perfil(linha["perfil"]),
        sessao_id=linha["id"],
        ip=ip,
        csrf_token=csrf.token_de_sessao(token),
    )


def encerrar(con: psycopg.Connection, sessao_id: UUID, motivo: MotivoEncerramento, *, relogio: Relogio) -> bool:
    """Encerra a sessão (idempotente). Devolve True se esta chamada a encerrou."""
    linha = con.execute(
        "UPDATE acesso.sessao SET encerrada_em = %s, motivo_encerramento = %s "
        "WHERE id = %s AND encerrada_em IS NULL RETURNING id",
        (relogio.agora(), motivo, sessao_id),
    ).fetchone()
    if linha is not None:
        log.info("sessão encerrada", extra={"sessao_id": str(sessao_id), "motivo": motivo})
    return linha is not None
