"""Leitura dos alertas para a tela `/alertas` (contrato: `web/templates/alertas/*.html`) e o estado de leitura.

Só a lista `fiscal` aparece no painel (P10): os alertas da equipe ClearAI nunca são lidos por estas funções.
Leitura por pessoa (`ator_id` da sessão); ausência de linha em `alertas.leitura` = não lido.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

import psycopg

from painel.nucleo import tempo

LISTA_PAINEL = "fiscal"
POR_PAGINA = 20
ESTADOS = ("nao_lidos", "lidos", "todos")
TIPOS_RESUMO = ("resumo_diario", "resumo_semanal")

TIPOS_ROTULO: dict[str, str] = {
    "relevancia_alta": "Relevância alta",
    "continuacao_diagnostico": "Pré-diagnóstico",
    "resumo_diario": "Resumo diário",
    "resumo_semanal": "Resumo semanal",
    "infraestrutura": "Infraestrutura",
    "situacao_ativacao": "Situação na ativação",
    "resumo_linha_de_base": "Resumo da linha de base",
    "falha_coleta": "Falha de coleta",
    "normalizacao": "Fonte normalizada",
    "seguranca": "Segurança",
    "falha_processamento": "Falha de processamento",
    "lembrete_acao": "Lembrete de ação",
    "escalonamento_acao": "Ação atrasada",
}
CANAL_ROTULO = {
    "arquivo": "E-mail (arquivo .eml)",
    "email_graph": "E-mail",
    "teams_workflows": "Teams",
    "caixa_entrada": "Caixa de entrada",
}
RESULTADO_ROTULO = {
    "agendada": "agendado",
    "sucesso": "gerado",
    "aceito": "aceito",
    "falha_temporaria": "nova tentativa agendada",
    "falha_definitiva": "falha no envio",
    "recusado_lista": "sem destinatário ativo",
    "bloqueado_privacidade": "bloqueado pela privacidade",
}
FALHAS = frozenset({"falha_definitiva", "recusado_lista", "bloqueado_privacidade"})
LINK_ROTULO = {
    "relevancia_alta": "Abrir o item",
    "continuacao_diagnostico": "Abrir a revisão",
    "lembrete_acao": "Abrir a ação",
    "escalonamento_acao": "Abrir a ação",
    "falha_processamento": "Abrir o item",
}


@dataclass(frozen=True)
class ResultadoLista:
    alertas: list[dict[str, Any]]
    nao_lidos: int
    total: int
    tem_proxima: bool
    resumos: list[dict[str, Any]] = field(default_factory=list)


_SELECT = """
SELECT a.id, a.tipo_alerta, a.categoria, a.lista, a.para_ator, a.prioridade, a.alerta_pai_id, a.item_id, a.link,
       a.titulo, a.resumo, a.marcas, a.conteudo, a.corpo_html, a.previa, a.criado_em,
       coalesce(l.lido, false) AS lido, d.nome AS para_nome, p.id AS pai_id, p.titulo AS pai_titulo
  FROM alertas.alerta a
  LEFT JOIN alertas.leitura l ON l.alerta_id = a.id AND l.ator_id = %(ator)s
  LEFT JOIN alertas.alerta p ON p.id = a.alerta_pai_id
  LEFT JOIN LATERAL (SELECT nome FROM alertas.destinatario
                      WHERE ator_id = a.para_ator AND lista = a.lista ORDER BY id LIMIT 1) d ON true
"""

# Aviso pessoal (`para_ator`: lembrete, escalonamento) só aparece para a própria pessoa (caixa de entrada, T17).
_VISIVEL = "(a.para_ator IS NULL OR a.para_ator = %(ator)s)"

_FILTRO = (
    """
 WHERE a.lista = %(lista)s AND a.tipo_alerta <> ALL(%(resumos)s) AND """
    + _VISIVEL
    + """
   AND (%(tipo)s::text IS NULL OR a.tipo_alerta = %(tipo)s)
   AND (%(estado)s = 'todos' OR (%(estado)s = 'lidos') = coalesce(l.lido, false))
"""
)


def _entregas(con: psycopg.Connection, ids: Sequence[str]) -> dict[str, list[dict[str, Any]]]:
    saida: dict[str, list[dict[str, Any]]] = {}
    if not ids:
        return saida
    for r in con.execute(
        "SELECT alerta_id, canal, resultado FROM alertas.situacao_entrega WHERE alerta_id = ANY(%s::uuid[]) "
        "ORDER BY canal",
        (list(ids),),
    ).fetchall():
        saida.setdefault(str(r["alerta_id"]), []).append(
            {
                "canal": r["canal"],
                "resultado": r["resultado"],
                "canal_rotulo": CANAL_ROTULO.get(r["canal"], r["canal"]),
                "resultado_rotulo": RESULTADO_ROTULO.get(r["resultado"], r["resultado"]),
            }
        )
    return saida


def _montar(r: dict[str, Any], entregas: list[dict[str, Any]]) -> dict[str, Any]:
    marcas = list(r["marcas"] or [])
    if any(e["resultado"] in FALHAS for e in entregas) and "falha_envio" not in marcas:
        marcas.append("falha_envio")
    itens = (r["conteudo"] or {}).get("itens") or []
    return {
        "id": str(r["id"]),
        "tipo": r["tipo_alerta"],
        "tipo_rotulo": TIPOS_ROTULO.get(r["tipo_alerta"], r["tipo_alerta"]),
        "categoria": {"conteudo": "Conteúdo", "operacional": "Operacional"}.get(r["categoria"], r["categoria"]),
        "prioridade": r["prioridade"],
        "marcas": marcas,
        "titulo": r["titulo"],
        "resumo": r["resumo"],
        "criado_em": r["criado_em"],
        "lido": r["lido"],
        "para_nome": r["para_nome"],
        "qtd_itens": len(itens),
        "continuacao_de": {"id": str(r["pai_id"]), "titulo": r["pai_titulo"]} if r["pai_id"] else None,
        "entregas": entregas,
        "link": r["link"],
        "link_rotulo": LINK_ROTULO.get(r["tipo_alerta"]),
        "previa": r["previa"],
    }


def listar(
    con: psycopg.Connection, ator_id: str, *, estado: str = "todos", tipo: str | None = None, pagina: int = 1
) -> ResultadoLista:
    estado = estado if estado in ESTADOS else "todos"
    tipo = tipo if tipo in TIPOS_ROTULO and tipo not in TIPOS_RESUMO else None
    params = {
        "ator": ator_id,
        "lista": LISTA_PAINEL,
        "resumos": list(TIPOS_RESUMO),
        "tipo": tipo,
        "estado": estado,
        "limite": POR_PAGINA + 1,
        "desloc": (max(pagina, 1) - 1) * POR_PAGINA,
    }
    linhas = con.execute(
        _SELECT + _FILTRO + " ORDER BY a.criado_em DESC, a.id LIMIT %(limite)s OFFSET %(desloc)s", params
    ).fetchall()
    tem_proxima = len(linhas) > POR_PAGINA
    linhas = linhas[:POR_PAGINA]
    entregas = _entregas(con, [str(r["id"]) for r in linhas])
    cont = con.execute(
        """SELECT count(*) FILTER (WHERE NOT coalesce(l.lido, false)) AS nao_lidos, count(*) AS total
             FROM alertas.alerta a
             LEFT JOIN alertas.leitura l ON l.alerta_id = a.id AND l.ator_id = %(ator)s
            WHERE a.lista = %(lista)s AND a.tipo_alerta <> ALL(%(resumos)s) AND """
        + _VISIVEL,
        params,
    ).fetchone()
    resumos = [
        {
            "id": str(r["id"]),
            "tipo_rotulo": TIPOS_ROTULO[r["tipo_alerta"]],
            "titulo": r["titulo"],
            "criado_em": r["criado_em"],
            "previa": r["previa"],
        }
        for r in con.execute(
            """SELECT id, tipo_alerta, titulo, criado_em, previa FROM alertas.alerta
                WHERE lista = %s AND tipo_alerta = ANY(%s) ORDER BY criado_em DESC, id LIMIT 6""",
            (LISTA_PAINEL, list(TIPOS_RESUMO)),
        ).fetchall()
    ]
    return ResultadoLista(
        alertas=[_montar(r, entregas.get(str(r["id"]), [])) for r in linhas],
        nao_lidos=cont["nao_lidos"],
        total=cont["total"],
        tem_proxima=tem_proxima,
        resumos=resumos,
    )


def nao_lidos_por_tipo(con: psycopg.Connection, ator_id: str) -> dict[str, int]:
    """Alertas não lidos pela pessoa, por tipo, com os mesmos critérios da contagem de `listar` (lista do painel,
    sem os resumos diário e semanal)."""
    linhas = con.execute(
        """SELECT a.tipo_alerta, count(*) AS n
             FROM alertas.alerta a
             LEFT JOIN alertas.leitura l ON l.alerta_id = a.id AND l.ator_id = %(ator)s
            WHERE a.lista = %(lista)s AND a.tipo_alerta <> ALL(%(resumos)s) AND NOT coalesce(l.lido, false)
              AND """
        + _VISIVEL
        + " GROUP BY a.tipo_alerta",
        {"ator": ator_id, "lista": LISTA_PAINEL, "resumos": list(TIPOS_RESUMO)},
    ).fetchall()
    return {r["tipo_alerta"]: r["n"] for r in linhas}


def detalhe(con: psycopg.Connection, alerta_id: str, ator_id: str) -> dict[str, Any] | None:
    """Alerta da lista fiscal com itens, continuações e corpo HTML; None se não existe ou é de outra lista."""
    r = con.execute(
        _SELECT + " WHERE a.id = %(id)s AND a.lista = %(lista)s AND " + _VISIVEL,
        {"ator": ator_id, "id": alerta_id, "lista": LISTA_PAINEL},
    ).fetchone()
    if r is None:
        return None
    alerta = _montar(r, _entregas(con, [alerta_id]).get(alerta_id, []))
    ids = (r["conteudo"] or {}).get("itens") or []
    itens = (
        [
            {
                "titulo": i["titulo"],
                "link": f"/itens/{i['id']}",
                "data_referencia": i["data_referencia"],
                "trilha": i["trilha"],
            }
            for i in con.execute(
                """SELECT i.id, i.titulo, i.trilha, v.data_referencia FROM coleta.item i
                 LEFT JOIN relevancia.vigente v ON v.item_id = i.id
                WHERE i.id = ANY(%s::uuid[]) ORDER BY v.data_referencia NULLS LAST, i.titulo""",
                (list(ids),),
            ).fetchall()
        ]
        if len(ids) > 1
        else []
    )
    continuacoes = [
        {"id": str(x["id"]), "titulo": x["titulo"], "criado_em": x["criado_em"]}
        for x in con.execute(
            "SELECT id, titulo, criado_em FROM alertas.alerta WHERE alerta_pai_id = %s AND lista = %s "
            "ORDER BY criado_em",
            (alerta_id, LISTA_PAINEL),
        ).fetchall()
    ]
    return {"alerta": alerta, "itens": itens, "continuacoes": continuacoes, "corpo_html": r["corpo_html"]}


def marcar(con: psycopg.Connection, alerta_id: str, ator_id: str, *, lido: bool) -> bool:
    """Marca como lido/não lido para a pessoa. False se o alerta não existe na lista do painel."""
    linha = con.execute(
        """INSERT INTO alertas.leitura (alerta_id, ator_id, lido)
           SELECT a.id, %(ator)s, %(lido)s FROM alertas.alerta a
            WHERE a.id = %(id)s AND a.lista = %(lista)s AND (a.para_ator IS NULL OR a.para_ator = %(ator)s)
           ON CONFLICT (alerta_id, ator_id) DO UPDATE SET lido = EXCLUDED.lido, atualizado_em = now()
           RETURNING alerta_id""",
        {"ator": ator_id, "lido": lido, "id": alerta_id, "lista": LISTA_PAINEL},
    ).fetchone()
    return linha is not None


def marcar_todos_lidos(con: psycopg.Connection, ator_id: str, *, tipo: str | None = None) -> int:
    """Marca como lidos os alertas não lidos da lista do painel (respeitando o filtro de tipo). Devolve quantos."""
    tipo = tipo if tipo in TIPOS_ROTULO else None
    return con.execute(
        """INSERT INTO alertas.leitura (alerta_id, ator_id, lido)
           SELECT a.id, %(ator)s, true FROM alertas.alerta a
            WHERE a.lista = %(lista)s AND (%(tipo)s::text IS NULL OR a.tipo_alerta = %(tipo)s)
              AND (a.para_ator IS NULL OR a.para_ator = %(ator)s)
              AND NOT EXISTS (SELECT 1 FROM alertas.leitura l WHERE l.alerta_id = a.id AND l.ator_id = %(ator)s
                                                                AND l.lido)
           ON CONFLICT (alerta_id, ator_id) DO UPDATE SET lido = true, atualizado_em = now()""",
        {"ator": ator_id, "lista": LISTA_PAINEL, "tipo": tipo},
    ).rowcount


def falhas_envio(con: psycopg.Connection) -> list[str]:
    return [
        f"Falha no envio pelo {CANAL_ROTULO[r['canal']]} em {tempo.formatar(r['falhou_em'])}"
        for r in con.execute("SELECT canal,falhou_em FROM alertas.falha_envio_aberta ORDER BY canal").fetchall()
    ]
