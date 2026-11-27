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
- CNPJ inválido ou repetido e UF inválida ficam de fora; o relatório mostra só o número da linha.

Correção em lote pela área fiscal (`--correcoes`, prioridade sobre o ERP, reaplicada a cada exportação):
CSV com as colunas `cnpj` e `esfera_correta` (UNIAO, ESTADO, DF, MUNICIPIO ou NAO_PUBLICO), salvo pelo
Excel com `;` ou `,`. Vale também para quem o ERP marcou N/D (passa a entrar com a esfera informada);
NAO_PUBLICO tira da carga quem o ERP marcou como órgão público por engano.

    uv run python scripts/converter_clientes.py LISTAGEM.xlsx --correcoes esferas_corrigidas.csv

O relatório imprime **só contagens e números de linha**, nunca CNPJ ou nome (Princípio 4). O CSV de saída
é gravado com permissão 0600; apague-o de `entrada/` depois da carga.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from painel.referencia import erp

COLUNAS = ("cnpj", "razao_social", "esfera", "uf", "municipio")
ESFERAS = {"FEDERAL": "UNIAO", "ESTADUAL": "ESTADO", "DISTRITAL": "DF", "MUNICIPAL": "MUNICIPIO"}
NAO_PUBLICO = {"", "N/D", "ND", "NAO", "N", "-"}
CORRECOES = ("UNIAO", "ESTADO", "DF", "MUNICIPIO", "NAO_PUBLICO")


def converter(planilha: Path, saida: Path, *, correcoes: dict[str, str] | None = None) -> erp.Relatorio:
    rel = erp.Relatorio()
    correcoes = correcoes or {}
    na_listagem: set[str] = set()
    vistos: set[str] = set()
    registros: list[dict[str, str]] = []
    for numero, c in erp.ler_listagem(planilha, ("CGCCFO", "NOME", "UF", "PAIS", "ORGAOPUBLICO")):
        rel.contar("linhas lidas")
        if erp.chave(c.get("PAIS")) != "BRASIL":
            rel.contar("fora do Brasil (ignoradas)")
            continue
        bruto = erp.cnpj_da_planilha(c.get("CGCCFO"))
        correcao = correcoes.get(bruto)
        if correcao is not None:
            na_listagem.add(bruto)
        orgao = erp.chave(c.get("ORGAOPUBLICO"))
        if correcao == "NAO_PUBLICO":
            rel.contar("excluídos pela área fiscal (NAO_PUBLICO)")
            continue
        if correcao is None and orgao in NAO_PUBLICO:
            rel.contar("não são órgão público (ignoradas)")
            continue
        uf = erp.chave(c.get("UF"))
        if correcao is not None:
            esfera = correcao
            rel.contar("esfera corrigida pela área fiscal")
        else:
            esfera = ESFERAS.get(orgao, "")
            if not esfera:
                rel.contar(f"ORGAOPUBLICO com valor não reconhecido: {orgao!r} (entra sem esfera)")
            elif esfera == "ESTADO" and uf == "DF":
                esfera = "DF"
        documento = erp.documento_valido(c.get("CGCCFO"), numero, vistos, rel)
        if documento is None:
            continue
        if uf not in erp.UFS:
            rel.linha("UF inválida (fora do arquivo)", numero)
            continue
        nome = erp.texto(c.get("NOME")) or erp.texto(c.get("NOMEFANTASIA"))
        registros.append({"cnpj": documento, "razao_social": nome, "esfera": esfera, "uf": uf, "municipio": ""})
        rel.contar(f"esfera {esfera or 'vazia'}")
    sem_cliente = len(set(correcoes) - na_listagem)
    if sem_cliente:
        rel.contar("correções de CNPJ que não está na listagem do Brasil (ignoradas)", sem_cliente)
    erp.gravar_csv(saida, COLUNAS, registros)
    rel.contar("órgãos públicos gravados", len(registros))
    return rel


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("planilha", type=Path)
    p.add_argument("--saida", type=Path, default=Path("entrada/clientes.csv"))
    p.add_argument("--correcoes", type=Path, help="CSV com cnpj e esfera_correta (prioridade sobre o ERP)")
    args = p.parse_args(argv)
    try:
        correcoes = erp.ler_correcoes(args.correcoes, "esfera_correta", CORRECOES) if args.correcoes else None
        rel = converter(args.planilha, args.saida, correcoes=correcoes)
    except (erp.ListagemInvalida, erp.CorrecoesInvalidas) as e:
        raise SystemExit(str(e)) from None
    rel.imprimir(args.saida)
    return 0


if __name__ == "__main__":
    sys.exit(main())
