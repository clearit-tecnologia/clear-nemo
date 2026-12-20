"""Gravação e leitura do histórico do chatbot (D007-03: guardado por 5 anos, imutável).

Pergunta, resposta e trechos recuperados entram numa única transação. Só o texto JÁ MASCARADO é gravado (D007-08);
da pessoa, só o identificador estável (`ator_id`), o nome exibido e o perfil. Leitura: cada pessoa vê só as próprias
perguntas (`escopo="proprio"`); o global (`escopo="global"`) é das administradoras (`VER_AUDITORIA`), conferido na web.
A coluna `resposta.sinais` só guarda o histórico da demo de 01/12 (D007-02): daqui em diante, sempre `[]`.

Lote 2: o id da pergunta pode vir pronto (gerado na admissão da fila); cancelamento (fase e quem cancelou), posição
inicial na fila e tempos de referência (D007-10) vão para colunas da `resposta` (migração 0032). `carregar_resposta`
relê uma resposta gravada, só para a dona (`GET /api/chat/perguntas/{id}`).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from painel.nucleo import tempo


@dataclass(frozen=True)
class Autor:
    origem: str  # 'web' | 'semente'
    ator_id: str
    ator_nome: str
    perfil: str
    sessao_id: UUID | None = None


@dataclass(frozen=True)
class Recuperado:
    posicao: int
    trecho_id: int
    cobertura: float
    similaridade: float | None
    rank_texto: int | None
    rank_vetor: int | None
    rrf: float
    citado: bool


@dataclass
class Registro:
    autor: Autor
    texto: str
    mascaras: dict[str, int]
    resultado: str
    pedido_calculo: bool
    mensagens_fixas: list[str]
    frases: list[dict[str, Any]]
    link_svrs: str | None
    motivo_substituicao: str | None
    ia_chamada_id: int | None
    geracao_id: int | None
    adaptador: str | None
    modelo: str | None
    prompt_versao: int | None
    schema_versao: int | None
    config_sha256: str
    total_ms: int
    criado_em: datetime
    recuperados: list[Recuperado] = field(default_factory=list)
    # lote 2 (0032)
    pergunta_id: UUID | None = None
    cancelada_fase: str | None = None
    cancelada_por: str | None = None
    fila_posicao_inicial: int | None = None
    recebida_ms: int | None = None
    espera_fila_ms: int | None = None
    documentos_ms: int | None = None
    primeira_frase_ms: int | None = None
    geracao_ms: int | None = None
    modelo_revisao: str | None = None


def gravar(con: psycopg.Connection, r: Registro) -> UUID:
    with con.transaction():
        pergunta_id = con.execute(
            """INSERT INTO chatbot.pergunta (id, origem, sessao_id, ator_id, ator_nome, perfil, texto, mascaras,
                 criado_em)
               VALUES (coalesce(%s, gen_random_uuid()), %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
            (r.pergunta_id, r.autor.origem, r.autor.sessao_id, r.autor.ator_id, r.autor.ator_nome, r.autor.perfil,
             r.texto, Jsonb(r.mascaras), r.criado_em),
        ).fetchone()["id"]  # fmt: skip
        con.execute(
            """INSERT INTO chatbot.resposta (pergunta_id, resultado, pedido_calculo, mensagens_fixas, frases, sinais,
                 link_svrs, motivo_substituicao, ia_chamada_id, geracao_id, adaptador, modelo, prompt_versao,
                 schema_versao, config_sha256, total_ms, criado_em, cancelada_fase, cancelada_por,
                 fila_posicao_inicial, recebida_ms, espera_fila_ms, documentos_ms, primeira_frase_ms, geracao_ms,
                 modelo_revisao)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                       %s, %s, %s)""",
            (pergunta_id, r.resultado, r.pedido_calculo, Jsonb(r.mensagens_fixas), Jsonb(r.frases), Jsonb([]),
             r.link_svrs, r.motivo_substituicao, r.ia_chamada_id, r.geracao_id, r.adaptador, r.modelo,
             r.prompt_versao, r.schema_versao, r.config_sha256, r.total_ms, r.criado_em, r.cancelada_fase,
             r.cancelada_por, r.fila_posicao_inicial, r.recebida_ms, r.espera_fila_ms, r.documentos_ms,
             r.primeira_frase_ms, r.geracao_ms, r.modelo_revisao),
        )  # fmt: skip
        for x in r.recuperados:
            con.execute(
                """INSERT INTO chatbot.recuperado (pergunta_id, posicao, trecho_id, cobertura, similaridade,
                     rank_vetor, rank_texto, rrf, acima_limiar, numero_no_prompt, citado)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, true, %s, %s)""",
                (pergunta_id, x.posicao, x.trecho_id, x.cobertura, x.similaridade, x.rank_vetor, x.rank_texto,
                 x.rrf, x.posicao, x.citado),
            )  # fmt: skip
    return pergunta_id


HASH_CURTO = 12


def href_versao(documento_item_id: Any, documento_versao_id: int | None) -> str | None:
    """Original arquivado da versão (`/itens/{item}/versoes/{versao}/original`, spec 008). O item é o dono do
    documento: o capítulo de uma NT aponta para o documento do item-pai."""
    if documento_item_id is None or documento_versao_id is None:
        return None
    return f"/itens/{documento_item_id}/versoes/{documento_versao_id}/original"


def href_texto(item_id: Any, extracao_id: int | None) -> str | None:
    """Texto arquivado do trecho (`/itens/{item}/texto?extracao={id}`, spec 008 CA008-08): o item é o do trecho
    (capítulo da LC 214 → item-capítulo), aceito pela posse do visualizador. Diagnóstico não tem extração."""
    if item_id is None or extracao_id is None:
        return None
    return f"/itens/{item_id}/texto?extracao={extracao_id}"


def rotulo_diagnostico(aprovado_por: str | None, aprovado_em: Any) -> str:
    """Rótulo "Diagnóstico aprovado por <usuária> em <data>" (spec 007 §5.2), distinto da norma."""
    quando = f" em {tempo.para_local(aprovado_em):%d/%m/%Y}" if aprovado_em else ""
    return f"Diagnóstico aprovado por {aprovado_por or 'administradora'}{quando}"


@dataclass(frozen=True)
class PaginaHistorico:
    linhas: list[dict[str, Any]]
    pagina: int
    tem_proxima: bool
    escopo: str  # 'proprio' | 'global'


def _fonte(f: dict[str, Any]) -> dict[str, Any]:
    diagnostico = f["origem"] == "diagnostico"
    return {
        "n": f["n"],
        "origem": f["origem"],
        "titulo": f["titulo"],
        "fonte_nome": f["fonte_nome"] or ("Diagnóstico aprovado" if diagnostico else "Fonte oficial"),
        "item_href": f["item_href"],
        "versao_numero": f["versao_numero"],
        "versao_hash": f["versao_sha256"][:HASH_CURTO] if f["versao_sha256"] else None,
        "versao_href": href_versao(f["documento_item_id"], f["documento_versao_id"]),
        "texto_href": href_texto(f["item_id"], f["extracao_id"]) if not diagnostico else None,
        "capturado_em": f["capturado_em"],
        "pagina": f["pagina"],
        "citado": f["citado"],
        "rotulo": rotulo_diagnostico(f["aprovado_por"], f["aprovado_em"]) if diagnostico else None,
    }


Escopo = Literal["proprio", "global"]


def historico(
    con: psycopg.Connection,
    pagina: int = 1,
    por_pagina: int = 50,
    *,
    escopo: Escopo,
    ator_id: str | None = None,
) -> PaginaHistorico:
    """Página do histórico: `proprio` (só as perguntas de `ator_id`, obrigatório) ou `global` (todas; auditoria, a
    permissão é conferida na web). Cada linha traz a resposta e as fontes (sem o texto do trecho), também as de versão
    antiga ou diagnóstico substituído (D007-07)."""
    if escopo == "proprio":
        if not (ator_id or "").strip():
            raise ValueError("histórico próprio exige o ator_id da pessoa")
        filtro, params = "WHERE ator_id = %s", [ator_id]
    elif escopo == "global":
        filtro, params = "", []
    else:
        raise ValueError(f"escopo de histórico inválido: {escopo!r}")
    pagina = max(1, pagina)
    linhas = con.execute(
        f"""SELECT id, criado_em, ator_nome, perfil, pergunta, resultado, n_citacoes, mensagens_fixas, frases,
                   link_svrs, modelo, prompt_versao, config_sha256
              FROM chatbot.historico {filtro}
             ORDER BY criado_em DESC, id LIMIT %s OFFSET %s""",
        [*params, por_pagina + 1, (pagina - 1) * por_pagina],
    ).fetchall()
    tem_proxima = len(linhas) > por_pagina
    linhas = [dict(x) for x in linhas[:por_pagina]]
    fontes: dict[UUID, list[dict[str, Any]]] = {x["id"]: [] for x in linhas}
    if fontes:
        for f in con.execute(
            "SELECT * FROM chatbot.historico_fonte WHERE pergunta_id = ANY(%s) ORDER BY pergunta_id, n",
            (list(fontes),),
        ).fetchall():
            fontes[f["pergunta_id"]].append(_fonte(f))
    for x in linhas:
        x["mensagens_fixas"] = x["mensagens_fixas"] or []
        x["frases"] = x["frases"] or []
        x["fontes"] = fontes[x["id"]]
    return PaginaHistorico(linhas, pagina, tem_proxima, escopo)


def carregar_resposta(con: psycopg.Connection, pergunta_id: UUID | str, ator_id: str) -> dict[str, Any] | None:
    """Resposta gravada de uma pergunta, só se for de `ator_id` (None se não existe ou é de outra pessoa). Formato de
    `RespostaChat.para_template` + `pergunta`, `mascaras` e `pergunta_id`; as
    citações trazem o texto do trecho, lido da tabela (vale também para versão antiga ou diagnóstico substituído)."""
    if not (ator_id or "").strip():
        return None
    linha = con.execute(
        """SELECT p.id, p.texto, p.mascaras, r.resultado, r.mensagens_fixas, r.frases, r.link_svrs, r.total_ms
             FROM chatbot.pergunta p JOIN chatbot.resposta r ON r.pergunta_id = p.id
            WHERE p.id = %s AND p.ator_id = %s""",
        (str(pergunta_id), ator_id),
    ).fetchone()
    if linha is None:
        return None
    citacoes = []
    for f in con.execute(
        """SELECT h.*, t.texto AS trecho FROM chatbot.historico_fonte h
             JOIN chatbot.recuperado x ON x.pergunta_id = h.pergunta_id AND x.posicao = h.n
             JOIN chatbot.trecho t ON t.id = x.trecho_id
            WHERE h.pergunta_id = %s ORDER BY h.n""",
        (linha["id"],),
    ).fetchall():
        c = _fonte(f)
        c.pop("citado")
        c["trecho"] = f["trecho"]
        c["vigente"] = True  # só a versão vigente é buscável no momento da pergunta (D007-21)
        citacoes.append(c)
    return {
        "pergunta_id": linha["id"],
        "pergunta": linha["texto"],
        "mascaras": linha["mascaras"] or {},
        "resultado": linha["resultado"],
        "mensagens_fixas": linha["mensagens_fixas"] or [],
        "link_svrs": linha["link_svrs"],
        "frases": linha["frases"] or [],
        "citacoes": citacoes,
        "total_ms": linha["total_ms"],
    }
