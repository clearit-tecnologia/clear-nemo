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

Correção em lote pela área fiscal (o ERP continua sendo a fonte; a correção sobrevive a novas exportações):

    # 1. gera a planilha de revisão (DESCONHECIDO e MEI marcados como NÃO), com sugestão para S.A.
    uv run python scripts/converter_fornecedores.py LISTAGEM.xlsx --a-revisar entrada/fornecedores_a_revisar.csv
    # 2. a área fiscal preenche a coluna regime_correto no Excel e salva (CSV)
    # 3. converte de novo aplicando as correções (elas têm prioridade sobre o ERP)
    uv run python scripts/converter_fornecedores.py LISTAGEM.xlsx --correcoes regimes_corrigidos.csv

O relatório imprime **só contagens e números de linha**, nunca CNPJ, CPF ou nome (Princípio 4). O CSV de
saída é gravado com permissão 0600; apague-o de `entrada/` depois da carga.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from painel.referencia import cnpj, erp
from painel.referencia.csv_contrato import REGIMES

COLUNAS = ("cnpj", "razao_social", "regime", "percentual_compras")
SIM = {"SIM", "S"}
COLUNAS_REVISAO = ("cnpj", "razao_social", "regime_atual", "motivo", "sugestao", "regime_correto")


def converter(
    planilha: Path, saida: Path, *, correcoes: dict[str, str] | None = None, a_revisar: Path | None = None
) -> erp.Relatorio:
    rel = erp.Relatorio()
    correcoes = correcoes or {}
    vistos: set[str] = set()
    registros: list[dict[str, str]] = []
    revisao: list[dict[str, str]] = []
    for numero, c in erp.ler_listagem(planilha, ("CGCCFO", "NOME", "PAIS", "OPT SIMPLES")):
        rel.contar("linhas lidas")
        if erp.chave(c.get("PAIS")) != "BRASIL":
            rel.contar("fora do Brasil (ignoradas)")
            continue
        documento = erp.documento_valido(c.get("CGCCFO"), numero, vistos, rel)
        if documento is None:
            continue
        nome = erp.sem_documento_pessoal(erp.texto(c.get("NOME")) or erp.texto(c.get("NOMEFANTASIA")))
        optante = erp.chave(c.get("OPT SIMPLES")) in SIM
        motivo = ""
        if erp.parece_mei(documento, erp.texto(c.get("NOME"))):
            regime = "MEI"
            if not optante:
                rel.contar("MEI marcado como NÃO optante no ERP (corrigir no ERP)")
                motivo = "MEI marcado como NÃO optante no ERP"
        elif optante:
            regime = "SIMPLES"
        else:
            regime = "DESCONHECIDO"
            motivo = "ERP diz NÃO optante; regime não confirmado"
        if documento in correcoes:
            regime = correcoes[documento]
            rel.contar("corrigidos pela área fiscal")
        elif motivo:
            revisao.append({
                "cnpj": cnpj.formatar(documento),
                "razao_social": nome,
                "regime_atual": regime,
                "motivo": motivo,
                "sugestao": "REGULAR (S.A. não pode ser do Simples)"
                if regime == "DESCONHECIDO" and erp.parece_sociedade_anonima(nome) else "",
                "regime_correto": "",
            })  # fmt: skip
        registros.append({
            "cnpj": documento,
            "razao_social": nome,
            "regime": regime,
            "percentual_compras": "",
        })  # fmt: skip
        rel.contar(f"regime {regime}")
    sem_fornecedor = len(set(correcoes) - vistos)
    if sem_fornecedor:
        rel.contar("correções de CNPJ que não está na listagem (ignoradas)", sem_fornecedor)
    erp.gravar_csv(saida, COLUNAS, registros)
    rel.contar("fornecedores gravados", len(registros))
    if a_revisar is not None:
        erp.gravar_revisao(a_revisar, COLUNAS_REVISAO, revisao)
        rel.contar(f"para a área fiscal revisar em {a_revisar}", len(revisao))
    return rel


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("planilha", type=Path)
    p.add_argument("--saida", type=Path, default=Path("entrada/fornecedores.csv"))
    p.add_argument("--a-revisar", dest="a_revisar", type=Path, help="planilha para a área fiscal preencher")
    p.add_argument("--correcoes", type=Path, help="CSV com cnpj e regime_correto (prioridade sobre o ERP)")
    args = p.parse_args(argv)
    try:
        correcoes = erp.ler_correcoes(args.correcoes, "regime_correto", REGIMES) if args.correcoes else None
        rel = converter(args.planilha, args.saida, correcoes=correcoes, a_revisar=args.a_revisar)
    except (erp.ListagemInvalida, erp.CorrecoesInvalidas) as e:
        raise SystemExit(str(e)) from None
    rel.imprimir(args.saida)
    return 0


if __name__ == "__main__":
    sys.exit(main())
