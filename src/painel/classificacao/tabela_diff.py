"""Diff determinístico da tabela de CST e cClassTrib (spec 002 §5.5, RF02, CA002-16). Sem LLM.

Chave = código (coluna `coluna_chave`, padrão `cClassTrib`, senão a primeira coluna). Resultado:
códigos incluídos, removidos e alterados, com o valor anterior e o novo de cada coluna alterada.
Formato real do arquivo ainda em aberto (D001-12): CSV é lido aqui; outros formatos falham alto.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass

VERSAO = "diff-tabela-1"


class TabelaIlegivel(ValueError):
    pass


@dataclass(frozen=True)
class Entrada:
    codigo: str
    operacao: str  # incluido | removido | alterado
    coluna: str | None = None
    valor_anterior: str | None = None
    valor_novo: str | None = None


def ler_csv(
    conteudo: bytes, *, separador: str = ";", codificacao: str = "utf-8-sig", coluna_chave: str | None = None
) -> tuple[str, dict[str, dict[str, str]]]:
    try:
        texto = conteudo.decode(codificacao)
    except (UnicodeDecodeError, LookupError) as erro:
        raise TabelaIlegivel(f"tabela não está em {codificacao}") from erro
    leitor = csv.DictReader(io.StringIO(texto), delimiter=separador)
    if not leitor.fieldnames:
        raise TabelaIlegivel("tabela sem cabeçalho")
    colunas = [c.strip() for c in leitor.fieldnames]
    chave = coluna_chave or next((c for c in colunas if c.lower() == "cclasstrib"), colunas[0])
    if chave not in colunas:
        raise TabelaIlegivel(f"coluna chave '{chave}' ausente")
    linhas: dict[str, dict[str, str]] = {}
    for bruto in leitor:
        linha = {(k or "").strip(): (v or "").strip() for k, v in bruto.items()}
        codigo = linha.get(chave, "")
        if not codigo:
            continue
        if codigo in linhas:
            raise TabelaIlegivel(f"código repetido na tabela: {codigo}")
        linhas[codigo] = linha
    return chave, linhas


def comparar(anterior: dict[str, dict[str, str]], nova: dict[str, dict[str, str]], chave: str) -> list[Entrada]:
    saida: list[Entrada] = []
    for codigo in sorted(nova.keys() - anterior.keys()):
        saida.append(Entrada(codigo, "incluido"))
    for codigo in sorted(anterior.keys() - nova.keys()):
        saida.append(Entrada(codigo, "removido"))
    for codigo in sorted(anterior.keys() & nova.keys()):
        a, n = anterior[codigo], nova[codigo]
        for coluna in sorted((a.keys() | n.keys()) - {chave}):
            if a.get(coluna) != n.get(coluna):
                saida.append(Entrada(codigo, "alterado", coluna, a.get(coluna), n.get(coluna)))
    return saida
