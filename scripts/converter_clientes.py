"""Converte a "LISTAGEM DE CLIENTES" do ERP (xlsx) no CSV `clientes_publicos` do painel (spec 003, §5.4).

Uso (na VM, a planilha nunca entra no repositório):

    uv run python scripts/converter_clientes.py LISTAGEM.xlsx --saida entrada/clientes.csv

Regras:
- Lê a primeira aba; o cabeçalho é a linha que contém `CGCCFO` (linhas de título acima são ignoradas).
- Só entram clientes com PAÍS = Brasil e ORGAOPUBLICO preenchido com uma esfera (N/D ou vazio = não é
  órgão público).
- ORGAOPUBLICO → esfera: FEDERAL → UNIAO, ESTADUAL → ESTADO (UF = DF → DF), DISTRITAL → DF, MUNICIPAL →
  MUNICIPIO. Valor fora disso entra com esfera vazia (vira pendência no painel) e é contado no relatório.
- razao_social = NOME (NOMEFANTASIA se NOME estiver vazio). A planilha não tem município: sai vazio.
- CNPJ inválido ou repetido fica de fora; o relatório mostra só o número da linha da planilha.

O relatório imprime **só contagens e números de linha**, nunca CNPJ ou nome (Princípio 4). O CSV de saída
é gravado com permissão 0600; apague-o de `entrada/` depois da carga.
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
import unicodedata
from collections import Counter
from pathlib import Path

from openpyxl import load_workbook

from painel.referencia import cnpj

COLUNAS = ("cnpj", "razao_social", "esfera", "uf", "municipio")
ESFERAS = {"FEDERAL": "UNIAO", "ESTADUAL": "ESTADO", "DISTRITAL": "DF", "MUNICIPAL": "MUNICIPIO"}
NAO_PUBLICO = {"", "N/D", "ND", "NAO", "N", "-"}
UFS = set("AC AL AP AM BA CE DF ES GO MA MT MS MG PA PB PR PE PI RJ RN RS RO RR SC SP SE TO".split())


def _chave(valor: object) -> str:
    """Maiúsculas, sem acento, sem espaços nas pontas e sem `?`/`:` (para casar cabeçalhos e categorias)."""
    texto = "" if valor is None else str(valor)
    texto = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return " ".join(texto.replace("?", " ").replace(":", " ").split()).upper()


def _texto(valor: object) -> str:
    return "" if valor is None else " ".join(str(valor).split())


def converter(planilha: Path, saida: Path) -> Counter:
    livro = load_workbook(planilha, read_only=True, data_only=True)
    linhas = livro.worksheets[0].iter_rows(values_only=True)
    cont: Counter = Counter()
    indice: dict[str, int] | None = None
    numero = 0
    for numero, linha in enumerate(linhas, start=1):  # noqa: B007 - número usado depois do laço
        chaves = [_chave(c) for c in linha]
        if "CGCCFO" in chaves:
            indice = {c: i for i, c in enumerate(chaves) if c}
            break
    if indice is None:
        raise SystemExit("cabeçalho não encontrado: nenhuma linha com a coluna CGCCFO")
    faltando = [c for c in ("CGCCFO", "NOME", "UF", "PAIS", "ORGAOPUBLICO") if c not in indice]
    if faltando:
        raise SystemExit(f"colunas ausentes no cabeçalho: {', '.join(faltando)}")

    def campo(linha: tuple, nome: str) -> object:
        i = indice.get(nome)
        return linha[i] if i is not None and i < len(linha) else None

    vistos: set[str] = set()
    registros: list[dict[str, str]] = []
    linhas_cnpj_invalido: list[int] = []
    linhas_repetidas: list[int] = []
    linhas_uf_invalida: list[int] = []
    inicio = numero + 1
    for numero, linha in enumerate(linhas, start=inicio):
        if not any(c not in (None, "") for c in linha):
            continue
        cont["linhas lidas"] += 1
        if _chave(campo(linha, "PAIS")) != "BRASIL":
            cont["fora do Brasil (ignoradas)"] += 1
            continue
        orgao = _chave(campo(linha, "ORGAOPUBLICO"))
        if orgao in NAO_PUBLICO:
            cont["não são órgão público (ignoradas)"] += 1
            continue
        uf = _chave(campo(linha, "UF"))
        esfera = ESFERAS.get(orgao, "")
        if not esfera:
            cont[f"ORGAOPUBLICO com valor não reconhecido: {orgao!r} (entra sem esfera)"] += 1
        elif esfera == "ESTADO" and uf == "DF":
            esfera = "DF"
        documento = cnpj.normalizar(_texto(campo(linha, "CGCCFO")))
        if not cnpj.valido(documento):
            linhas_cnpj_invalido.append(numero)
            continue
        if documento in vistos:
            linhas_repetidas.append(numero)
            continue
        if uf not in UFS:
            linhas_uf_invalida.append(numero)
            continue
        nome = _texto(campo(linha, "NOME")) or _texto(campo(linha, "NOMEFANTASIA"))
        vistos.add(documento)
        registros.append({"cnpj": documento, "razao_social": nome, "esfera": esfera, "uf": uf, "municipio": ""})
        cont[f"esfera {esfera or 'vazia'}"] += 1

    saida.parent.mkdir(parents=True, exist_ok=True)
    descritor = os.open(saida, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descritor, "w", encoding="utf-8", newline="") as arq:
        escritor = csv.DictWriter(arq, fieldnames=COLUNAS)
        escritor.writeheader()
        escritor.writerows(registros)
    cont["órgãos públicos gravados"] = len(registros)
    for rotulo, lista in (
        ("CNPJ inválido (fora do arquivo)", linhas_cnpj_invalido),
        ("CNPJ repetido (fora do arquivo)", linhas_repetidas),
        ("UF inválida (fora do arquivo)", linhas_uf_invalida),
    ):
        if lista:
            cont[
                f"{rotulo}; linhas da planilha: {', '.join(map(str, lista[:30]))}{' ...' if len(lista) > 30 else ''}"
            ] = len(lista)
    return cont


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("planilha", type=Path)
    p.add_argument("--saida", type=Path, default=Path("entrada/clientes.csv"))
    args = p.parse_args(argv)
    cont = converter(args.planilha, args.saida)
    for rotulo, n in cont.items():
        print(f"{n:>6}  {rotulo}")
    print(f"Arquivo: {args.saida} (só contagens acima; confira as esferas antes de carregar)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
