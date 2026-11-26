"""Gerador determinístico de CNPJs fictícios válidos e das fixtures de referência (plano 003 §7, T03/T04).

Uso: `uv run python -m tests.apoio.gerar_cnpj` regrava `tests/fixtures/referencia/*.csv`. O teste
`test_referencia_fixtures` confere que os arquivos versionados são exatamente o que este gerador produz.

Todos os dados são fictícios: CNPJs sorteados com semente fixa (numéricos e alfanuméricos, DV válido),
razões sociais "… Fictício(a) de Teste" e municípios inventados.
"""

from __future__ import annotations

import csv
import io
import random
import string
import sys
from pathlib import Path

from painel.referencia import cnpj

DESTINO = Path(__file__).resolve().parent.parent / "fixtures" / "referencia"
_ALFANUM = string.digits + string.ascii_uppercase


def cnpj_numerico(rng: random.Random) -> str:
    base = "".join(rng.choice(string.digits) for _ in range(8)) + f"{rng.randint(1, 9):04d}"
    return base + cnpj.digitos_verificadores(base)


def cnpj_alfanumerico(rng: random.Random) -> str:
    base = "".join(rng.choice(_ALFANUM) for _ in range(8)) + "".join(rng.choice(_ALFANUM) for _ in range(4))
    if base.isdigit():  # garante ao menos uma letra
        base = "A" + base[1:]
    return base + cnpj.digitos_verificadores(base)


def gerar(quantidade: int, *, semente: int, alfanumerico_a_cada: int = 3) -> list[str]:
    """CNPJs distintos e válidos; a cada `alfanumerico_a_cada` um é alfanumérico."""
    rng = random.Random(semente)  # noqa: S311 - dado fictício de teste, não segredo
    saida: list[str] = []
    while len(saida) < quantidade:
        alfa = alfanumerico_a_cada > 0 and len(saida) % alfanumerico_a_cada == alfanumerico_a_cada - 1
        valor = cnpj_alfanumerico(rng) if alfa else cnpj_numerico(rng)
        if valor not in saida and cnpj.valido(valor):
            saida.append(valor)
    return saida


def dv_errado(valor: str) -> str:
    ultimo = (int(valor[-1]) + 1) % 10
    return valor[:-1] + str(ultimo)


def _csv(cabecalho: tuple[str, ...], linhas: list[tuple], *, separador: str = ",", fim: str = "\n") -> str:
    buf = io.StringIO()
    escritor = csv.writer(buf, delimiter=separador, lineterminator=fim)
    escritor.writerow(cabecalho)
    escritor.writerows(linhas)
    return buf.getvalue()


CAB_CLIENTES = ("cnpj", "razao_social", "esfera", "uf", "municipio")
CAB_FORNECEDORES = ("cnpj", "razao_social", "regime", "percentual_compras")

# 20 clientes: 6 União, 6 Estado, 6 Município, 2 DF (DF fica "menos de 3" no resumo)
_ESFERAS_CLIENTES = ["UNIAO", "ESTADO", "MUNICIPIO"] * 6 + ["DF", "DF"]
_UF_POR_ESFERA = {
    "UNIAO": ["DF", "AM", "DF", "RR", "AM", "SP"],
    "ESTADO": ["AM", "RR", "AC", "RO", "PA", "SP"],
    "MUNICIPIO": ["AM", "AM", "RR", "SP", "SP", "AC"],
    "DF": ["DF", "DF"],
}
_NOME_ESFERA = {
    "UNIAO": "Órgão Federal Fictício de Teste",
    "ESTADO": "Secretaria Estadual Fictícia de Teste",
    "MUNICIPIO": "Prefeitura Fictícia de Teste",
    "DF": "Administração Distrital Fictícia de Teste",
}
_MUNICIPIOS = [
    "Vila Fictícia Alfa", "Vila Fictícia Beta", "Vila Fictícia Gama", "Vila Fictícia Delta", "Vila Fictícia Épsilon",
    "Vila Fictícia Zeta", "Vila Fictícia Eta", "Vila Fictícia Teta", "Vila Fictícia Iota", "Vila Fictícia Capa",
    "Vila Fictícia Lambda", "Vila Fictícia Mi", "Vila Fictícia Ni", "Vila Fictícia Csi", "Vila Fictícia Ômicron",
    "Vila Fictícia Pi", "Vila Fictícia Rô", "Vila Fictícia Sigma", "Vila Fictícia Tau", "Vila Fictícia Ípsilon",
]  # fmt: skip


def _clientes_validos() -> list[tuple]:
    cnpjs = gerar(20, semente=3001)
    usados = {e: 0 for e in _UF_POR_ESFERA}
    linhas = []
    for i, (valor, esfera) in enumerate(zip(cnpjs, _ESFERAS_CLIENTES, strict=True)):
        uf = _UF_POR_ESFERA[esfera][usados[esfera]]
        usados[esfera] += 1
        razao = f"{_NOME_ESFERA[esfera]} {i + 1:02d}"
        if i == 6:
            razao = f"Consórcio Fictício de Teste, Unidade {i + 1:02d}"  # vírgula dentro de campo com aspas
        exibido = cnpj.formatar(valor) if i % 4 == 1 else valor  # alguns com máscara
        if i == 5:
            exibido = exibido.lower()  # alfanumérico em minúsculas também é aceito
        linhas.append((exibido, razao, esfera, uf, _MUNICIPIOS[i]))
    return linhas


def _clientes_pendencias() -> list[tuple]:
    """Os mesmos 20 clientes, com 2 sem esfera (linhas 4 e 11): a carga dos válidos resolve."""
    linhas = _clientes_validos()
    for i in (2, 9):
        c, r, _, uf, m = linhas[i]
        linhas[i] = (c, r, "", uf, m)
    return linhas


def _fornecedores() -> list[tuple]:
    cnpjs = gerar(12, semente=3002)
    regimes = ["SIMPLES", "SIMPLES", "SIMPLES", "SIMPLES_HIBRIDO", "SIMPLES_HIBRIDO", "REGULAR", "REGULAR",
               "MEI", "MEI", "DESCONHECIDO", "DESCONHECIDO", "DESCONHECIDO"]  # fmt: skip
    percentuais = ["12,5", "10", "8.25", "6", "4,75", "20", "15", "1", "0,5", "3", "2", ""]
    return [
        (c, f"Fornecedor Fictício de Teste {i + 1:02d}", reg, pct)
        for i, (c, reg, pct) in enumerate(zip(cnpjs, regimes, percentuais, strict=True))
    ]


def _clientes_reais() -> list[tuple]:
    """'Arquivo real' sintético (CA003-15): outros CNPJs, `;`, Windows-1252 e acentos."""
    cnpjs = gerar(12, semente=3003, alfanumerico_a_cada=4)
    esferas = ["UNIAO", "ESTADO", "MUNICIPIO", "DF"] * 3
    ufs = ["AM", "AM", "AM", "DF", "RR", "RO", "AC", "DF", "AM", "PA", "RR", "DF"]
    nomes = {
        "UNIAO": "Autarquia Federal Fictícia de Teste",
        "ESTADO": "Secretaria Fictícia de Saúde de Teste",
        "MUNICIPIO": "Câmara Municipal Fictícia de Teste",
        "DF": "Fundação Distrital Fictícia de Teste",
    }
    return [
        (c, f"{nomes[e]} {i + 1:02d}", e, uf, f"São Fictício do Igarapé {i + 1:02d}")
        for i, (c, e, uf) in enumerate(zip(cnpjs, esferas, ufs, strict=True))
    ]


def gerar_fixtures() -> dict[str, bytes]:
    validos = _clientes_validos()
    dv = [list(x) for x in validos[:5]]
    dv[1][0] = dv_errado(cnpj.normalizar(dv[1][0]))  # linha 3 do arquivo
    fornecedores = _fornecedores()
    presumido = [list(x) for x in fornecedores[:4]]
    presumido[1][2] = "LUCRO_PRESUMIDO"  # linha 3 do arquivo
    cab_errado = ("cnpj", "razao_social", "esfera_admin", "uf", "municipio")
    return {
        "clientes_publicos.validos.csv": _csv(CAB_CLIENTES, validos).encode("utf-8"),
        "clientes_publicos.pendencias.csv": _csv(CAB_CLIENTES, _clientes_pendencias()).encode("utf-8"),
        "clientes_publicos.cp1252_ponto_virgula.csv": _csv(
            CAB_CLIENTES, _clientes_reais(), separador=";", fim="\r\n"
        ).encode("cp1252"),
        "clientes_publicos.cabecalho_errado.csv": _csv(cab_errado, validos[:3]).encode("utf-8"),
        "clientes_publicos.dv_errado.csv": _csv(CAB_CLIENTES, [tuple(x) for x in dv]).encode("utf-8"),
        "fornecedores.csv": _csv(CAB_FORNECEDORES, fornecedores).encode("utf-8"),
        "fornecedores.lucro_presumido.csv": _csv(CAB_FORNECEDORES, [tuple(x) for x in presumido]).encode("utf-8"),
    }


def main() -> int:
    DESTINO.mkdir(parents=True, exist_ok=True)
    for nome, conteudo in gerar_fixtures().items():
        (DESTINO / nome).write_bytes(conteudo)
        print(f"gravado {DESTINO / nome} ({len(conteudo)} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
