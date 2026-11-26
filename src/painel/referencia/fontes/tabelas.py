"""Fonte `tabelas`: lê as visões vigentes (mesclagem das cargas aprovadas; adendo de 26/11/2026)."""

from __future__ import annotations

from collections.abc import Iterator
from typing import ClassVar

import psycopg
from psycopg.rows import dict_row

from painel.referencia.fontes import ClientePublico, Fornecedor, SituacaoFonte


class FonteTabelas:
    nome: ClassVar[str] = "tabelas"

    def clientes_publicos(self, con: psycopg.Connection) -> Iterator[ClientePublico]:
        with con.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT cnpj, razao_social, esfera, uf, municipio FROM referencia.cliente_publico_vigente ORDER BY cnpj"
            )
            for r in cur:
                yield ClientePublico(r["cnpj"].strip(), r["razao_social"], r["esfera"], r["uf"].strip(), r["municipio"])

    def fornecedores(self, con: psycopg.Connection) -> Iterator[Fornecedor]:
        with con.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT cnpj, razao_social, regime, percentual_compras FROM referencia.fornecedor_vigente ORDER BY cnpj"
            )
            for r in cur:
                yield Fornecedor(r["cnpj"].strip(), r["razao_social"], r["regime"], r["percentual_compras"])

    def situacao(self, con: psycopg.Connection) -> SituacaoFonte:
        with con.cursor(row_factory=dict_row) as cur:
            linhas = cur.execute(
                "SELECT tabela, max(numero) AS numero, max(aprovada_em) AS aprovada_em "
                "FROM referencia.carga_aprovada GROUP BY tabela ORDER BY tabela"
            ).fetchall()
        if not linhas:
            return SituacaoFonte(self.nome, None, None)
        versao = ";".join(f"{r['tabela']}:{r['numero']}" for r in linhas)
        return SituacaoFonte(self.nome, max(r["aprovada_em"] for r in linhas), versao)
