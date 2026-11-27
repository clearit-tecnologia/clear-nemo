"""scripts/converter_fornecedores.py: LISTAGEM DE FORNECEDORES (xlsx do ERP) → CSV fornecedores (dados fictícios)."""

import csv
import importlib.util
from pathlib import Path

import pytest
from openpyxl import Workbook

from painel.referencia import cnpj, csv_contrato, erp

RAIZ = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("converter_fornecedores", RAIZ / "scripts" / "converter_fornecedores.py")
conv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(conv)

_FIXTURE = RAIZ / "tests" / "fixtures" / "referencia" / "fornecedores.csv"
CNPJS = [
    c for c in (r["cnpj"] for r in csv.DictReader(_FIXTURE.open(encoding="utf-8"))) if cnpj.normalizar(c).isdigit()
]
CPF_FICTICIO = "12345678909"


def _base(documento: str) -> str:
    d = cnpj.normalizar(documento)
    return f"{d[:2]}.{d[2:5]}.{d[5:8]}"


def _planilha(tmp_path: Path, linhas: list[tuple]) -> Path:
    wb = Workbook()
    ws = wb.active
    ws.append(("LISTAGEM DE FORNECEDORES",))
    ws.append(())
    ws.append(("CGCCFO", "NOMEFANTASIA", "NOME", "UF", "ESTADO", "PAÍS", "OPT SIMPLES ?"))
    for linha in linhas:
        ws.append(linha)
    caminho = tmp_path / "fornecedores.xlsx"
    wb.save(caminho)
    return caminho


def test_regimes_mei_e_desconhecido(tmp_path, capsys):
    c = CNPJS
    entrada = _planilha(
        tmp_path,
        [
            ("00.000.000/0000-00", "EXTERIOR", "EMPRESA EXTERIOR FICTICIA", "PS", "PARIS", "FRANÇA", "NÃO"),
            (c[0], "", "EMPRESA SIMPLES FICTICIA LTDA", "SP", "Sao Paulo", "Brasil", "SIM"),
            (c[1], "", "EMPRESA GRANDE FICTICIA SA", "SP", "Sao Paulo", "Brasil", "NÃO"),
            (c[2], "", f"{_base(c[2])} PESSOA FICTICIA", "AM", "AMAZONAS", "Brasil", "NÃO"),
            (c[3], "", f"OUTRA PESSOA FICTICIA {CPF_FICTICIO}", "SP", "Sao Paulo", "Brasil", "SIM"),
            (c[1], "", "REPETIDA", "SP", "Sao Paulo", "Brasil", "NÃO"),
        ],
    )
    saida = tmp_path / "entrada" / "fornecedores.csv"
    assert conv.main([str(entrada), "--saida", str(saida)]) == 0

    registros = list(csv.DictReader(saida.open(encoding="utf-8")))
    assert [r["regime"] for r in registros] == ["SIMPLES", "DESCONHECIDO", "MEI", "MEI"]
    assert registros[2]["razao_social"] == "PESSOA FICTICIA"
    assert registros[3]["razao_social"] == "OUTRA PESSOA FICTICIA"
    assert all(CPF_FICTICIO not in r["razao_social"] for r in registros)
    assert saida.stat().st_mode & 0o777 == 0o600

    relatorio = capsys.readouterr().out
    assert "MEI marcado como NÃO optante" in relatorio
    assert "linhas da planilha: 9" in relatorio
    for proibido in [*CNPJS[:4], CPF_FICTICIO, "FICTICIA"]:
        assert proibido not in relatorio

    leitura = csv_contrato.ler("fornecedores", saida.read_bytes())
    assert not leitura.rejeitada and not leitura.erros
    assert len(leitura.registros) == 4
    assert csv_contrato.pendencias_de("fornecedores", leitura.registros) == 1  # o DESCONHECIDO


@pytest.mark.parametrize(
    ("razao", "esperado"),
    [("12.345.678 FULANO", True), ("FULANO 12345678909", True), ("EMPRESA 2024 LTDA", False), ("99.999.999 X", False)],
)
def test_parece_mei(razao, esperado):
    assert erp.parece_mei("12345678000100", razao) is esperado


def test_sem_documento_pessoal_preserva_nome_comum():
    assert erp.sem_documento_pessoal("EMPRESA 99 LTDA") == "EMPRESA 99 LTDA"
    assert erp.sem_documento_pessoal("12.345.678 FULANO 12345678909") == "FULANO"
