"""Leituras da 003 para as telas web (spec 010 fase A; 003-T11 a T13). Só consultas: nada aqui grava.

- Perfil e Mapa: histórico no formato do componente `Versao` (padrão "correção = nova versão").
- Referências: o histórico de cargas não traz linhas; `pendencias_agregadas` só traz contagens (sem CNPJ nem
  razão social). `vigentes` traz CNPJ e razão social: só para rotas com `VER_REFERENCIA_INDIVIDUAL` (D003-14).
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime
from typing import Any

import psycopg
from psycopg.rows import dict_row

from painel.referencia import cnpj as ncnpj
from painel.referencia import pendencias as npendencias
from painel.referencia.fontes import FonteReferencia
from painel.web.componentes import Versao

TABELAS = ("clientes_publicos", "fornecedores")
_ORIGEM_VERSAO = {"semente": "sistema", "humano": "humano"}  # rótulos do componente de histórico


def _cnpj(valor: str) -> str:
    try:
        return ncnpj.formatar(valor)
    except ValueError:  # fonte externa fora do formato: mostra como veio
        return valor


def versoes_perfil(con: psycopg.Connection) -> list[Versao]:
    """Versões do Perfil Fiscal, da mais nova para a mais antiga."""
    linhas = con.execute(
        "SELECT numero, criado_em, autor, origem, justificativa FROM referencia.perfil_versao ORDER BY numero DESC"
    ).fetchall()
    return [
        Versao(
            numero=r["numero"],
            criado_em=r["criado_em"],
            autor=r["autor"],
            origem=_ORIGEM_VERSAO.get(r["origem"], r["origem"]),
            justificativa=r["justificativa"],
            vigente=i == 0,
        )
        for i, r in enumerate(linhas)
    ]


def vigente_perfil(con: psycopg.Connection) -> dict[str, Any] | None:
    """Metadados da versão vigente (número, autor, data e justificativa), sem o conteúdo."""
    return con.execute("SELECT numero, autor, criado_em, justificativa FROM referencia.perfil_vigente").fetchone()


def historico_beneficio(con: psycopg.Connection, codigo: str) -> list[Versao]:
    """Versões do benefício, da mais nova para a mais antiga. Código desconhecido → lista vazia."""
    linhas = con.execute(
        """SELECT v.numero, v.criado_em, v.autor, v.origem, v.justificativa, v.status
           FROM referencia.beneficio_versao v JOIN referencia.beneficio b ON b.id = v.beneficio_id
           WHERE b.codigo = %s ORDER BY v.numero DESC""",
        (codigo,),
    ).fetchall()
    return [
        Versao(
            numero=r["numero"],
            criado_em=r["criado_em"],
            autor=r["autor"],
            origem=_ORIGEM_VERSAO.get(r["origem"], r["origem"]),
            justificativa=f"[{r['status']}] {r['justificativa']}",
            vigente=i == 0,
        )
        for i, r in enumerate(linhas)
    ]


def sugestoes_pendentes(con: psycopg.Connection) -> list[dict[str, Any]]:
    """Sugestões da IA ainda sem decisão (`referencia.sugestao_pendente`), com o título do item citado.

    `item_href` é `/itens/<id>` só quando o item tem avaliação em `relevancia.vigente` (a tela do item dá 404
    sem ela); senão None, e o template mostra o título sem link.
    """
    return con.execute(
        """SELECT s.id, s.beneficio_codigo, s.status_sugerido, s.trecho, s.item_id, s.criado_em,
                  i.titulo AS item_titulo,
                  CASE WHEN EXISTS (SELECT 1 FROM relevancia.vigente v WHERE v.item_id = s.item_id)
                       THEN '/itens/' || s.item_id::text END AS item_href
           FROM referencia.sugestao_pendente s LEFT JOIN coleta.item i ON i.id = s.item_id
           ORDER BY s.criado_em, s.id"""
    ).fetchall()


def itens_oficiais_recentes(con: psycopg.Connection, limite: int = 30) -> list[dict[str, Any]]:
    """Itens de fonte oficial para a evidência de mudança de status (Princípio 1), os mais recentes primeiro."""
    return con.execute(
        """SELECT id, titulo, publicado_em FROM coleta.item WHERE papel = 'oficial'
           ORDER BY coalesce(publicado_em, criado_em) DESC, id LIMIT %s""",
        (limite,),
    ).fetchall()


def carga(con: psycopg.Connection, carga_id: int) -> dict[str, Any] | None:
    """Uma carga com a decisão (sem linhas). Inexistente → None."""
    with con.cursor(row_factory=dict_row) as cur:
        return cur.execute(
            """SELECT c.id, c.tabela, c.numero, c.origem, c.nome_arquivo, c.resultado, c.motivo_rejeicao,
                      c.linhas_lidas, c.aceitas, c.rejeitadas, c.pendencias, c.comparacao, c.autor, c.criado_em,
                      a.decisao, a.remover_ausentes, a.confirmou_queda, a.autor AS decidida_por,
                      a.justificativa AS justificativa_decisao, a.criado_em AS decidida_em
               FROM referencia.carga c LEFT JOIN referencia.carga_aprovacao a ON a.carga_id = c.id
               WHERE c.id = %s""",
            (carga_id,),
        ).fetchone()


def situacao_tabelas(con: psycopg.Connection) -> dict[str, datetime | None]:
    """Data da carga aprovada mais recente de cada tabela (None: nenhuma aprovada)."""
    linhas = con.execute(
        "SELECT tabela, max(aprovada_em) AS aprovada_em FROM referencia.carga_aprovada GROUP BY tabela"
    ).fetchall()
    datas = {r["tabela"]: r["aprovada_em"] for r in linhas}
    return {t: datas.get(t) for t in TABELAS}


def pendencias_agregadas(con: psycopg.Connection, fonte: FonteReferencia) -> list[dict[str, Any]]:
    """Contagem por tipo de pendência, com a descrição de como resolver. Sem CNPJ e sem razão social."""
    lista = npendencias.pendencias(con, fonte)
    contagem = Counter(p.tipo for p in lista)
    descricoes = {p.tipo: p.descricao for p in lista}
    return [
        {
            "tipo": tipo,
            "descricao": descricoes.get(tipo) or npendencias.Pendencia(tipo, "", "").descricao,
            "quantidade": contagem.get(tipo, 0),
        }
        for tipo in npendencias.TIPOS
    ]


def vigentes(
    con: psycopg.Connection,
    fonte: FonteReferencia,
    tabela: str,
    so_pendentes: bool = False,
    limite: int = 500,
) -> list[dict[str, Any]]:
    """Registros vigentes da tabela pela porta `FonteReferencia` (CNPJ formatado). Dado individualizado: só
    para administradoras. `so_pendentes`: só os que geram pendência (sem esfera; regime ausente/DESCONHECIDO)."""
    if tabela not in TABELAS:
        raise ValueError(f"Tabela desconhecida: {tabela!r}")
    saida: list[dict[str, Any]] = []
    if tabela == "clientes_publicos":
        for c in fonte.clientes_publicos(con):
            if so_pendentes and c.esfera is not None:
                continue
            saida.append({"cnpj": _cnpj(c.cnpj), "razao_social": c.razao_social, "esfera": c.esfera, "uf": c.uf})
            if len(saida) >= limite:
                break
    else:
        for f in fonte.fornecedores(con):
            if so_pendentes and f.regime not in (None, "DESCONHECIDO"):
                continue
            saida.append({"cnpj": _cnpj(f.cnpj), "razao_social": f.razao_social, "regime": f.regime})
            if len(saida) >= limite:
                break
    return saida
