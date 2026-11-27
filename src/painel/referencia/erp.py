"""Leitura das listagens exportadas do ERP (xlsx) para os conversores de `scripts/` (spec 003, §5.4).

As listagens ("LISTAGEM DE CLIENTES", "LISTAGEM DE FORNECEDORES") têm linhas de título antes do
cabeçalho; o cabeçalho é a linha que contém `CGCCFO`. Nada aqui imprime CNPJ ou nome: os conversores
relatam só contagens e números de linha da planilha (Princípio 4).
"""

from __future__ import annotations

import csv
import os
import re
import unicodedata
from collections import Counter
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from painel.referencia import cnpj

UFS = frozenset("AC AL AP AM BA CE DF ES GO MA MT MS MG PA PB PR PE PI RJ RN RS RO RR SC SP SE TO".split())

# MEI: o CNPJ vem com a razão social "00.000.000 NOME" (base do CNPJ na frente) ou "NOME 00000000000" (CPF no fim).
_PREFIXO_BASE = re.compile(r"^\s*(\d{2}\.?\d{3}\.?\d{3})\s+")
_CPF_SOLTO = re.compile(r"\d{11}")


class ListagemInvalida(ValueError):
    """Planilha sem o cabeçalho esperado."""


def chave(valor: object) -> str:
    """Maiúsculas, sem acento, sem `?`/`:` e com espaços normalizados (para casar cabeçalhos e categorias)."""
    texto = "" if valor is None else str(valor)
    texto = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return " ".join(texto.replace("?", " ").replace(":", " ").split()).upper()


def texto(valor: object) -> str:
    return "" if valor is None else " ".join(str(valor).split())


def ler_listagem(planilha: Path, obrigatorias: Sequence[str]) -> Iterator[tuple[int, dict[str, object]]]:
    """Linhas não vazias depois do cabeçalho, como (número da linha na planilha, {coluna normalizada: valor})."""
    from openpyxl import load_workbook  # dependência só das ferramentas (grupo dev)

    livro = load_workbook(planilha, read_only=True, data_only=True)
    try:
        linhas = enumerate(livro.worksheets[0].iter_rows(values_only=True), start=1)
        cabecalho: list[str] | None = None
        for _, linha in linhas:
            chaves = [chave(c) for c in linha]
            if "CGCCFO" in chaves:
                cabecalho = chaves
                break
        if cabecalho is None:
            raise ListagemInvalida("cabeçalho não encontrado: nenhuma linha com a coluna CGCCFO")
        faltando = [c for c in obrigatorias if c not in cabecalho]
        if faltando:
            raise ListagemInvalida(f"colunas ausentes no cabeçalho: {', '.join(faltando)}")
        for numero, linha in linhas:
            if any(c not in (None, "") for c in linha):
                yield numero, {c: v for c, v in zip(cabecalho, linha, strict=False) if c}
    finally:
        livro.close()


def parece_mei(documento: str, razao_social: str) -> bool:
    """Razão social no formato de MEI: base do próprio CNPJ na frente ou 11 dígitos (CPF) no texto."""
    m = _PREFIXO_BASE.match(razao_social)
    if m and re.sub(r"\D", "", m.group(1)) == documento[:8]:
        return True
    return bool(_CPF_SOLTO.search(razao_social))


def sem_documento_pessoal(razao_social: str) -> str:
    """Tira da razão social a base do CNPJ na frente e qualquer sequência de 11 dígitos (CPF do MEI)."""
    limpo = _PREFIXO_BASE.sub("", razao_social)
    limpo = _CPF_SOLTO.sub(" ", limpo)
    return " ".join(limpo.split()) or razao_social


@dataclass
class Relatorio:
    """Só contagens e números de linha da planilha; nunca CNPJ ou nome."""

    contagens: Counter = field(default_factory=Counter)
    linhas: dict[str, list[int]] = field(default_factory=dict)

    def contar(self, rotulo: str, n: int = 1) -> None:
        self.contagens[rotulo] += n

    def linha(self, rotulo: str, numero: int) -> None:
        self.linhas.setdefault(rotulo, []).append(numero)

    def imprimir(self, saida: Path) -> None:
        for rotulo, n in self.contagens.items():
            print(f"{n:>6}  {rotulo}")
        for rotulo, numeros in self.linhas.items():
            lista = ", ".join(map(str, numeros[:30])) + (" ..." if len(numeros) > 30 else "")
            print(f"{len(numeros):>6}  {rotulo}; linhas da planilha: {lista}")
        print(f"Arquivo: {saida} (só contagens acima; confira antes de carregar)")


def cnpj_da_planilha(valor: object) -> str:
    """CNPJ normalizado como vem na planilha (sem validar), para casar com o arquivo de correções."""
    return cnpj.normalizar(texto(valor))


def documento_valido(valor: object, numero: int, vistos: set[str], rel: Relatorio) -> str | None:
    """CNPJ normalizado, ou None (inválido ou repetido, registrado no relatório pela linha)."""
    documento = cnpj.normalizar(texto(valor))
    if not cnpj.valido(documento):
        rel.linha("CNPJ inválido (fora do arquivo)", numero)
        return None
    if documento in vistos:
        rel.linha("CNPJ repetido (fora do arquivo)", numero)
        return None
    vistos.add(documento)
    return documento


def gravar_csv(saida: Path, colunas: Sequence[str], registros: Sequence[Mapping[str, str]]) -> None:
    """CSV UTF-8 com cabeçalho do contrato, permissão 0600 (só o dono lê)."""
    saida.parent.mkdir(parents=True, exist_ok=True)
    descritor = os.open(saida, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descritor, "w", encoding="utf-8", newline="") as arq:
        escritor = csv.DictWriter(arq, fieldnames=list(colunas))
        escritor.writeheader()
        escritor.writerows(registros)


# --- Correções da área fiscal (planilha de revisão → arquivo de correções) ---------------------------------

_SOCIEDADE_ANONIMA = re.compile(r"\bS\s*[./]\s*A\b\.?|\bSA\s*$")


class CorrecoesInvalidas(ValueError):
    """Arquivo de correções com coluna ausente, CNPJ inválido ou valor fora do domínio (sem repetir o valor)."""


def parece_sociedade_anonima(razao_social: str) -> bool:
    """S.A. não pode optar pelo Simples (LC 123/2006, art. 3º, §4º, X): sugestão de REGULAR na revisão."""
    return bool(_SOCIEDADE_ANONIMA.search(razao_social.upper()))


def gravar_revisao(saida: Path, colunas: Sequence[str], registros: Sequence[Mapping[str, str]]) -> None:
    """Planilha para a área fiscal abrir no Excel: UTF-8 com BOM, `;`, CNPJ com máscara (não perde zeros), 0600."""
    saida.parent.mkdir(parents=True, exist_ok=True)
    descritor = os.open(saida, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descritor, "w", encoding="utf-8-sig", newline="") as arq:
        escritor = csv.DictWriter(arq, fieldnames=list(colunas), delimiter=";")
        escritor.writeheader()
        escritor.writerows(registros)


def ler_correcoes(arquivo: Path, coluna_valor: str, dominio: Sequence[str]) -> dict[str, str]:
    """{CNPJ normalizado: valor} das linhas com `coluna_valor` preenchida.

    Aceita o arquivo salvo pelo Excel (`;` ou `,`, UTF-8 com ou sem BOM ou Windows-1252). CNPJ só com
    dígitos e menos de 14 posições (Excel tira os zeros à esquerda) é completado e validado pelo DV.
    """
    bruto = arquivo.read_bytes()
    try:
        conteudo = bruto.decode("utf-8-sig")
    except UnicodeDecodeError:
        conteudo = bruto.decode("cp1252")
    primeira = conteudo.splitlines()[0] if conteudo else ""
    separador = ";" if primeira.count(";") >= primeira.count(",") else ","
    leitor = csv.DictReader(conteudo.splitlines(), delimiter=separador)
    cabecalho = {chave(c): c for c in (leitor.fieldnames or [])}
    alvo = chave(coluna_valor)
    if "CNPJ" not in cabecalho or alvo not in cabecalho:
        raise CorrecoesInvalidas(f"o arquivo de correções precisa das colunas cnpj e {coluna_valor}")
    correcoes: dict[str, str] = {}
    for numero, linha in enumerate(leitor, start=2):
        valor = chave(linha.get(cabecalho[alvo])).replace(" ", "_")
        if not valor:
            continue
        documento = cnpj.normalizar(texto(linha.get(cabecalho["CNPJ"])))
        if documento.isdigit() and len(documento) < 14:
            documento = documento.zfill(14)
        if not cnpj.valido(documento):
            raise CorrecoesInvalidas(f"CNPJ inválido na linha {numero} do arquivo de correções")
        if valor not in dominio:
            raise CorrecoesInvalidas(
                f"{coluna_valor} fora do domínio na linha {numero}; valores permitidos: {', '.join(dominio)}"
            )
        if correcoes.get(documento, valor) != valor:
            raise CorrecoesInvalidas(f"CNPJ com duas correções diferentes (linha {numero})")
        correcoes[documento] = valor
    return correcoes
