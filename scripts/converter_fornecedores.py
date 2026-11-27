"""Converte a "LISTAGEM DE FORNECEDORES" do ERP (xlsx) no CSV `fornecedores` do painel (spec 003, §5.4).

Uso (na VM, a planilha nunca entra no repositório):

    uv run python scripts/converter_fornecedores.py LISTAGEM_FORNECEDORES.xlsx --saida entrada/fornecedores.csv

Regras (decisão do usuário em 27/11/2026: a coluna `OPT SIMPLES ?` do ERP não é confiável):
- Lê a primeira aba; o cabeçalho é a linha que contém `CGCCFO`. Só entram fornecedores com PAÍS = Brasil.
- Razão social no formato de MEI (base do próprio CNPJ na frente ou CPF no texto) → `MEI`.
- Senão, `OPT SIMPLES ?` = SIM → `SIMPLES`; NÃO ou vazio → `DESCONHECIDO` (vira pendência para a área
  fiscal confirmar). `REGULAR` e `SIMPLES_HIBRIDO` não saem daqui: só por correção da área fiscal.
- razao_social = NOME (NOMEFANTASIA se vazio), **sem** a base do CNPJ e sem CPF (minimização, LGPD).
- `percentual_compras` sai vazio (o ERP não exporta).
- CNPJ inválido ou repetido fica de fora; o relatório mostra só o número da linha da planilha.

O relatório imprime **só contagens e números de linha**, nunca CNPJ, CPF ou nome (Princípio 4). O CSV de
saída é gravado com permissão 0600; apague-o de `entrada/` depois da carga.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from painel.referencia import erp

COLUNAS = ("cnpj", "razao_social", "regime", "percentual_compras")
SIM = {"SIM", "S"}


def converter(planilha: Path, saida: Path) -> erp.Relatorio:
    rel = erp.Relatorio()
    vistos: set[str] = set()
    registros: list[dict[str, str]] = []
    for numero, c in erp.ler_listagem(planilha, ("CGCCFO", "NOME", "PAIS", "OPT SIMPLES")):
        rel.contar("linhas lidas")
        if erp.chave(c.get("PAIS")) != "BRASIL":
            rel.contar("fora do Brasil (ignoradas)")
            continue
        documento = erp.documento_valido(c.get("CGCCFO"), numero, vistos, rel)
        if documento is None:
            continue
        nome = erp.texto(c.get("NOME")) or erp.texto(c.get("NOMEFANTASIA"))
        optante = erp.chave(c.get("OPT SIMPLES")) in SIM
        if erp.parece_mei(documento, nome):
            regime = "MEI"
            if not optante:
                rel.contar("MEI marcado como NÃO optante no ERP (corrigir no ERP)")
        elif optante:
            regime = "SIMPLES"
        else:
            regime = "DESCONHECIDO"
        registros.append({
            "cnpj": documento,
            "razao_social": erp.sem_documento_pessoal(nome),
            "regime": regime,
            "percentual_compras": "",
        })  # fmt: skip
        rel.contar(f"regime {regime}")
    erp.gravar_csv(saida, COLUNAS, registros)
    rel.contar("fornecedores gravados", len(registros))
    return rel


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("planilha", type=Path)
    p.add_argument("--saida", type=Path, default=Path("entrada/fornecedores.csv"))
    args = p.parse_args(argv)
    try:
        rel = converter(args.planilha, args.saida)
    except erp.ListagemInvalida as e:
        raise SystemExit(str(e)) from None
    rel.imprimir(args.saida)
    return 0


if __name__ == "__main__":
    sys.exit(main())
