"""Sugestão da IA (D004-13, decisão de 30/11/2026): **recomendação**, nunca regra.

O modelo indica se o item parece pedir atenção prioritária, com justificativa e trechos literais. O resultado fica
em `relevancia.sugestao_ia` e **nunca** altera a relevância nem a ordem do feed (Princípios 2 e 3): quem decide é a
pessoa. Saída inválida ou com trecho fora do texto é registrada como `falha` (nunca "consertada", P2) e a tela
mostra a sugestão como indisponível.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from uuid import UUID

import psycopg

from painel.nucleo import texto as ntexto
from painel.nucleo.fila import FalhaTemporaria
from painel.relevancia.ia_modelos import SaidaSugestao
from painel.relevancia.tipos import PerfilRelevancia

log = logging.getLogger(__name__)
TAREFA = "relevancia_sugestao"


@dataclass(frozen=True)
class SugestaoGerada:
    resultado: str  # ok | falha
    adaptador: str
    atencao: str | None = None
    justificativa: str | None = None
    trechos: tuple[str, ...] = ()
    ia_chamada_id: int | None = None
    prompt_versao: int | None = None
    schema_versao: int | None = None
    modelo: str | None = None
    causa: str | None = None  # só em falha (saida_invalida, timeout, indisponivel...)


def gerar(
    servico,
    *,
    titulo: str,
    texto: str,
    perfil: PerfilRelevancia,
    relevancia: str,
    motivos: str,
    data_referencia: str,
    tentativa: int = 1,
) -> SugestaoGerada:
    """Chama o LLM fora de transação. Falha do modelo vira `SugestaoGerada(resultado='falha')`, com log WARNING."""
    adaptador = getattr(servico.adaptador, "nome", "desconhecido")
    try:
        saida = servico.executar(
            TAREFA,
            texto_norma={"titulo": titulo, "texto": texto or "(sem texto)"},
            contexto={
                "perfil": perfil.texto_para_ia or "(sem texto do perfil)",
                "relevancia": relevancia,
                "motivos": motivos or "nenhum",
                "data_referencia": data_referencia or "sem data",
            },
            Modelo=SaidaSugestao,
            tentativa=tentativa,
        )
    except FalhaTemporaria as falha:
        log.warning("Sugestão da IA indisponível", extra={"causa": falha.causa, "tarefa": TAREFA})
        return SugestaoGerada(
            "falha", adaptador, ia_chamada_id=getattr(falha, "ia_chamada_id", None), causa=falha.causa
        )
    prova = saida.texto_enviado.get("titulo", "") + "\n" + saida.texto_enviado.get("texto", "")
    d = saida.dados
    comum = {
        "adaptador": saida.adaptador,
        "ia_chamada_id": saida.ia_chamada_id,
        "prompt_versao": saida.prompt_versao,
        "schema_versao": saida.schema_versao,
        "modelo": saida.modelo,
    }
    if not all(ntexto.contem_trecho(prova, t) for t in d.trechos):
        log.warning("Sugestão da IA com trecho fora do texto; registrada como falha", extra={"tarefa": TAREFA})
        return SugestaoGerada("falha", causa="trecho_nao_encontrado", **comum)
    return SugestaoGerada("ok", atencao=d.atencao, justificativa=d.justificativa.strip(), trechos=tuple(d.trechos),
                          **comum)  # fmt: skip


def gravar(con: psycopg.Connection, item_id: str, avaliacao_id: str | UUID, s: SugestaoGerada) -> str:
    linha = con.execute(
        """INSERT INTO relevancia.sugestao_ia (item_id, avaliacao_id, resultado, atencao, justificativa, trechos,
             ia_chamada_id, prompt_versao, schema_versao, modelo, adaptador)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id::text""",
        (
            item_id,
            str(avaliacao_id),
            s.resultado,
            s.atencao,
            s.justificativa,
            list(s.trechos),
            s.ia_chamada_id,
            s.prompt_versao,
            s.schema_versao,
            s.modelo,
            s.adaptador,
        ),
    ).fetchone()
    return linha["id"]
