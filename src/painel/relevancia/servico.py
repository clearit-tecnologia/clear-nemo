"""Decisões humanas sobre a relevância (spec 004 §5.4, plano 004 §6.2; CA004-10, 18 e 19).

- `reclassificar`: nova avaliação `humano` (camada `humano`), com justificativa, concorrência otimista por
  `numero_base` e auditoria `nova_versao` na mesma transação. Se havia sinalização pendente, registra a decisão
  `reclassificar` ligada à nova avaliação. O evento `relevancia.avaliada` sai pela persistência.
- `confirmar_descarte`: decisão `confirmar_descarte` sobre a sinalização pendente da avaliação vigente, com
  auditoria. A sinalização sai do topo e não volta enquanto a data não mudar.

`ctx` é o `ContextoAcesso` da web (010) ou um `AtorCli` (CLI com `--ator`, antes da tela). Com `ContextoAcesso`, a
permissão `RECLASSIFICAR` é conferida aqui também, além do `exige` da rota (falha fechada).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date
from typing import Any
from uuid import UUID

import psycopg

from painel.nucleo import auditoria
from painel.relevancia import avaliacao, persistencia
from painel.relevancia import config as rconfig
from painel.relevancia.tipos import NIVEIS, Motivo

log = logging.getLogger(__name__)
ENTIDADE = "relevancia.avaliacao"


class DecisaoInvalida(ValueError):
    """Decisão recusada (justificativa vazia, relevância desconhecida, item sem avaliação, sem sinalização...)."""


class AcessoNegado(PermissionError):
    pass


@dataclass(frozen=True)
class AtorCli:
    """Pessoa identificada na CLI (`--ator`), antes da tela (plano 004 §13)."""

    ator: str
    origem: str = "cli"


def _exigir_permissao(ctx: Any) -> None:
    pode = getattr(ctx, "pode", None)
    if pode is None:
        return  # AtorCli: o controle é o acesso ao servidor (mesmo modelo da 002 e da 003)
    from painel.acesso.perfis import Permissao

    if not pode(Permissao.RECLASSIFICAR):
        raise AcessoNegado("Seu perfil não pode reclassificar itens nem confirmar descartes.")


def _exigir_justificativa(justificativa: str | None) -> str:
    texto = (justificativa or "").strip()
    if not texto:
        raise DecisaoInvalida("Informe a justificativa da decisão (obrigatória).")
    return texto


def _auditar(con, ctx: Any, *, item_id: str, operacao: str, antes, depois, justificativa: str) -> None:
    extras = {k: getattr(ctx, k) for k in ("ator_id", "perfil", "ip", "sessao_id") if getattr(ctx, k, None) is not None}
    if "perfil" in extras:
        extras["perfil"] = str(extras["perfil"])
    auditoria.registrar(
        con,
        ator=ctx.ator,
        tipo_ator="pessoa",
        entidade=ENTIDADE,
        entidade_id=item_id,
        operacao=operacao,
        antes=antes,
        depois=depois,
        justificativa=justificativa,
        origem=getattr(ctx, "origem", "web"),
        item_id=item_id,
        **extras,
    )


def _resumo(v: dict[str, Any]) -> dict[str, Any]:
    return {
        "avaliacao_id": str(v["id"]),
        "numero": v["numero"],
        "relevancia_final": v["relevancia_final"],
        "motivo_principal": v["motivo_principal"],
        "origem": v["origem"],
        "data_referencia": v["data_referencia"].isoformat() if v["data_referencia"] else None,
    }


def _sinalizacao_pendente(con, avaliacao_id: str) -> dict[str, Any] | None:
    return con.execute(
        "SELECT * FROM relevancia.sinalizacao_pendente WHERE avaliacao_id = %s", (avaliacao_id,)
    ).fetchone()


def reclassificar(
    con: psycopg.Connection,
    ctx: Any,
    item_id: UUID | str,
    numero_base: int,
    relevancia: str,
    justificativa: str,
    *,
    hoje: date,
    cfg: rconfig.ConfigRelevancia | None = None,
) -> UUID:
    _exigir_permissao(ctx)
    texto = _exigir_justificativa(justificativa)
    if relevancia not in NIVEIS:
        raise DecisaoInvalida(f"Relevância inválida: use uma destas: {', '.join(reversed(NIVEIS))}.")
    cfg = cfg or rconfig.carregar()
    item_id = str(item_id)
    with con.transaction():
        v = persistencia.vigente(con, item_id)
        if v is None:
            raise DecisaoInvalida("O item ainda não tem avaliação de relevância para reclassificar.")
        e = avaliacao.carregar_entrada(
            con, None, item_id, diff_nt_id=v["diff_nt_id"], diff_tabela_id=v["diff_tabela_id"]
        )
        if e is None:
            raise DecisaoInvalida("O item não tem classificação vigente.")
        data = e.data_referencia(hoje)
        motivo = Motivo(
            "reclassificacao_humana",
            cfg.regra("reclassificacao_humana"),
            detalhe=f"{v['relevancia_final']} → {relevancia}",
            termo=None,
        )
        nova = persistencia.NovaAvaliacao(
            item_id=item_id,
            titulo=e.titulo,
            papel=e.papel,
            natureza=e.natureza,
            linha_de_base=e.linha_de_base,
            origem="humano",
            gatilho="reclassificacao",
            camada="humano",
            relevancia_camada=relevancia,
            relevancia_final=relevancia,
            motivos=[motivo],
            classificacao_id=str(v["classificacao_id"]),
            regras_versao=cfg.regras_versao,
            data_avaliacao=hoje,
            justificativa=texto,
            data=data,
            dias=data.dias_desde(hoje) if data else None,
            estrutural=v["estrutural"],
            extracao_id=v["extracao_id"],
            diff_nt_id=v["diff_nt_id"],
            diff_tabela_id=v["diff_tabela_id"],
            perfil_versao=v["perfil_versao"],
            ator=ctx.ator,
            numero_base=numero_base,
        )
        sinal = _sinalizacao_pendente(con, str(v["id"]))
        g = persistencia.gravar(con, nova)
        if sinal is not None:
            con.execute(
                """INSERT INTO relevancia.decisao_sinalizacao (item_id, avaliacao_id, data_referencia, decisao,
                     nova_avaliacao_id, ator, justificativa) VALUES (%s, %s, %s, 'reclassificar', %s, %s, %s)""",
                (item_id, str(v["id"]), sinal["data_referencia"], g.id, ctx.ator, texto),
            )
        depois = _resumo(persistencia.vigente(con, item_id))
        _auditar(con, ctx, item_id=item_id, operacao="nova_versao", antes=_resumo(v), depois=depois,
                 justificativa=texto)  # fmt: skip
    log.info("item reclassificado", extra={"item": item_id, "relevancia": relevancia, "numero": g.numero})
    return UUID(g.id)


def confirmar_descarte(
    con: psycopg.Connection, ctx: Any, item_id: UUID | str, avaliacao_id: UUID | str, justificativa: str
) -> UUID:
    _exigir_permissao(ctx)
    texto = _exigir_justificativa(justificativa)
    item_id, avaliacao_id = str(item_id), str(avaliacao_id)
    with con.transaction():
        con.execute("SELECT pg_advisory_xact_lock(%s, hashtext(%s))", (persistencia.TRAVA_ITEM, item_id))
        v = persistencia.vigente(con, item_id)
        if v is None or str(v["id"]) != avaliacao_id:
            raise persistencia.ConflitoDeVersao(
                "A avaliação deste item mudou depois que a tela foi aberta. Recarregue e refaça a decisão."
            )
        sinal = _sinalizacao_pendente(con, avaliacao_id)
        if sinal is None:
            raise DecisaoInvalida("Este item não tem sinalização de prazo pendente.")
        decisao = con.execute(
            """INSERT INTO relevancia.decisao_sinalizacao (item_id, avaliacao_id, data_referencia, decisao, ator,
                 justificativa) VALUES (%s, %s, %s, 'confirmar_descarte', %s, %s) RETURNING id::text""",
            (item_id, avaliacao_id, sinal["data_referencia"], ctx.ator, texto),
        ).fetchone()["id"]
        _auditar(
            con,
            ctx,
            item_id=item_id,
            operacao="confirmar_descarte",
            antes=_resumo(v) | {"sinalizacao": {"regra": sinal["regra"], "dias": sinal["dias"]}},
            depois={"decisao_id": decisao, "data_referencia": sinal["data_referencia"].isoformat()},
            justificativa=texto,
        )
    log.info("descarte confirmado", extra={"item": item_id})
    return UUID(decisao)
