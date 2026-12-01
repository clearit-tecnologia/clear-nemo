"""Andamento das ações: cada mudança de status é uma nova versão imutável (spec 006 §5.2, §5.4; ADR-62).

Transições (D006-08; reprogramar e voltar a `a_fazer` ficam para depois da demo):
- `a_fazer` → `em_andamento` (Iniciar; `escolha` = `lista`, `regra` ou `ia` quando vem da comparação lado a lado);
- `a_fazer`/`em_andamento` → `concluida`: justificativa + evidência (RN24); a do jurídico (RN16) só com arquivo;
- `a_fazer`/`em_andamento` → `cancelada`: justificativa. A RN16 pode ser cancelada por uma administradora
  (D006-14): fica com `destaque` na visão.
Concluída e cancelada são terminais. Concorrência otimista por `numero_base` (UNIQUE no banco).
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

import psycopg

from painel.nucleo import auditoria, eventos
from painel.nucleo.eventos import esquemas
from painel.referencia.acesso import TextoLivreRecusado, exigir_administradora, exigir_texto_livre_seguro
from painel.revisao import TERMINAIS, Autor, Conflito, ErroValidacao, NaoEncontrado, exigir_justificativa
from painel.revisao.decisao import ORIGEM_EVENTO

log = logging.getLogger(__name__)

MSG_MUDOU = "A ação mudou desde que a página foi aberta (outra pessoa a alterou). Recarregue e confira."
DESTINOS = {"iniciar": "em_andamento", "concluir": "concluida", "cancelar": "cancelada"}


def transicoes(status: str) -> list[str]:
    """Botões da tela para o status atual."""
    if status == "a_fazer":
        return ["iniciar", "concluir", "cancelar"]
    if status == "em_andamento":
        return ["concluir", "cancelar"]
    return []


def vigente(con: psycopg.Connection, acao_id: str) -> dict[str, Any]:
    r = con.execute("SELECT * FROM revisao.acao_vigente WHERE id = %s", (acao_id,)).fetchone()
    if r is None:
        raise NaoEncontrado("Ação não encontrada.")
    return r


def gravar_versao(
    con: psycopg.Connection,
    *,
    acao_id: str,
    status: str,
    justificativa: str | None,
    autor: Autor,
    agora: datetime,
    numero_base: int | None = None,
    escolha: str | None = None,
) -> int:
    """Nova versão de status (na transação de quem chamou). Devolve o número da versão criada."""
    a = vigente(con, acao_id)
    if numero_base is not None and a["numero"] != numero_base:
        raise Conflito(MSG_MUDOU)
    if a["status"] in TERMINAIS:
        raise Conflito("Ação encerrada (concluída ou cancelada) não pode ser alterada.")
    if escolha not in (None, "regra", "ia", "lista"):
        raise ErroValidacao("Escolha desconhecida.")
    texto = (justificativa or "").strip() or None
    if status == "em_andamento":
        if a["status"] != "a_fazer":
            raise ErroValidacao("A ação já está em andamento.")
        if texto and len(texto) > 1000:
            raise ErroValidacao("A justificativa tem no máximo 1000 caracteres.")
    elif status == "concluida":
        texto = exigir_justificativa(texto, rotulo="A justificativa da conclusão")
        if a["qtd_evidencias"] == 0:
            raise ErroValidacao("Anexe pelo menos uma evidência antes de concluir a ação.")
        if a["exige_anexo"] and a["qtd_arquivos"] == 0:
            raise ErroValidacao(
                "A ação do jurídico só é concluída com a manifestação anexada como arquivo (link não basta)."
            )
    elif status == "cancelada":
        texto = exigir_justificativa(texto, rotulo="A justificativa do cancelamento")
    else:
        raise ErroValidacao("Status desconhecido.")
    numero = a["numero"] + 1
    try:
        with con.transaction():
            con.execute(
                """INSERT INTO revisao.acao_versao (acao_id, numero, versao_anterior_id, descricao, executor_area,
                     executor_nome, acompanhante, prazo, esforco, status, motivo, justificativa, escolha, autor,
                     autor_id, criado_em)
                   SELECT acao_id, %s, id, descricao, executor_area, executor_nome, acompanhante, prazo, esforco,
                          %s, 'status', %s, %s, %s, %s, %s
                     FROM revisao.acao_versao WHERE id = %s""",
                (numero, status, texto, escolha, autor.ator, autor.ator_id, agora, a["versao_id"]),
            )
    except psycopg.errors.UniqueViolation:
        raise Conflito(MSG_MUDOU) from None
    except psycopg.errors.NoDataFound as erro:  # P0002 dos gatilhos: defesa em profundidade
        raise ErroValidacao(erro.diag.message_primary or "Operação recusada pelas regras do plano.") from None
    destaque = a["origem"] == "regra_rn16" and status == "cancelada"  # D006-14
    auditoria.registrar(
        con,
        ator=autor.ator,
        tipo_ator=autor.tipo,
        entidade="revisao.acao_versao",
        entidade_id=acao_id,
        operacao="nova_versao",
        antes={"numero": a["numero"], "status": a["status"]},
        depois={"numero": numero, "status": status, "escolha": escolha, "destaque": destaque},
        justificativa=texto or f"mudança de status para {status} ({escolha or 'lista'})",
        origem=autor.origem,
        ator_id=autor.ator_id,
        perfil=autor.perfil,
        ip=autor.ip,
        sessao_id=autor.sessao_id,
        item_id=a["item_id"],
    )
    eventos.publicar(
        con,
        esquemas.AcaoVersaoCriada(acao_id=acao_id, numero=numero, motivo="status", status=status),
        origem=ORIGEM_EVENTO,
        chave_agrupamento=f"acao:{acao_id}",
    )
    log.info("ação com nova versão", extra={"acao_id": acao_id, "numero": numero, "status": status})
    return numero


def mudar_status(
    con: psycopg.Connection,
    *,
    acao_id: str,
    status: str,
    justificativa: str | None,
    autor: Autor,
    agora: datetime,
    administradoras: frozenset[str],
    numero_base: int | None = None,
    escolha: str | None = None,
) -> int:
    try:
        exigir_texto_livre_seguro(ator=autor.ator, justificativa=(justificativa or "")[:1000] or None)
    except TextoLivreRecusado as erro:
        raise ErroValidacao(str(erro)) from None
    exigir_administradora(con, autor.ator, f"alterar a ação {acao_id}", lista=administradoras)
    with con.transaction():
        return gravar_versao(
            con,
            acao_id=acao_id,
            status=status,
            justificativa=justificativa,
            autor=autor,
            agora=agora,
            numero_base=numero_base,
            escolha=escolha,
        )
