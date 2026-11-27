"""scripts/converter_clientes.py: LISTAGEM DE CLIENTES (xlsx do ERP) → CSV clientes_publicos (dados fictícios)."""

import csv
import importlib.util
from pathlib import Path

from openpyxl import Workbook

from painel.referencia import csv_contrato

RAIZ = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("converter_clientes", RAIZ / "scripts" / "converter_clientes.py")
conv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(conv)

_FIXTURE = RAIZ / "tests" / "fixtures" / "referencia" / "clientes_publicos.validos.csv"
CNPJS = [r["cnpj"] for r in csv.DictReader(_FIXTURE.open(encoding="utf-8"))][:6]


def _planilha(tmp_path: Path, linhas: list[tuple]) -> Path:
    wb = Workbook()
    ws = wb.active
    ws.append(("LISTAGEM DE CLIENTES",))
    ws.append(())
    ws.append(("CGCCFO", "NOMEFANTASIA", "NOME", "UF", "ESTADO", "PAÍS", "OPT SIMPLES ?", "ORGAOPUBLICO"))
    for linha in linhas:
        ws.append(linha)
    caminho = tmp_path / "listagem.xlsx"
    wb.save(caminho)
    return caminho


def test_converte_filtra_e_mapeia_esferas(tmp_path, capsys):
    c = CNPJS
    entrada = _planilha(
        tmp_path,
        [
            (
                "00.000.000/0000-04",
                "FORNECEDOR EXTERIOR",
                "FORNECEDOR EXTERIOR",
                "CA",
                "CALIFORNIA",
                "Estados Unidos da America",
                "NÃO",
                "N/D",
            ),
            (c[0], "ORGAO A", "ORGAO ESTADUAL FICTICIO A", "RO", "Rondônia", "Brasil", "NÃO", "ESTADUAL"),
            (c[1], "", "MUNICIPIO FICTICIO B", "AM", "Amazonas", "Brasil", "NÃO", "MUNICIPAL"),
            (c[2], "", "ORGAO FEDERAL FICTICIO C", "AM", "Amazonas", "Brasil", "NÃO", "FEDERAL"),
            (c[3], "", "ORGAO DISTRITAL FICTICIO D", "DF", "Distrito Federal", "Brasil", "NÃO", "ESTADUAL"),
            (c[4], "", "EMPRESA PRIVADA FICTICIA", "SP", "São Paulo", "Brasil", "SIM", "N/D"),
            (c[0], "", "REPETIDO", "RO", "Rondônia", "Brasil", "NÃO", "ESTADUAL"),
            ("11.111.111/1111-12", "", "CNPJ INVALIDO", "AM", "Amazonas", "Brasil", "NÃO", "MUNICIPAL"),
            (c[5], "", "ORGAO DE CATEGORIA NOVA", "PA", "Pará", "Brasil", "NÃO", "AUTARQUIA"),
        ],
    )
    saida = tmp_path / "entrada" / "clientes.csv"
    assert conv.main([str(entrada), "--saida", str(saida)]) == 0

    registros = list(csv.DictReader(saida.open(encoding="utf-8")))
    assert [(r["esfera"], r["uf"]) for r in registros] == [
        ("ESTADO", "RO"),
        ("MUNICIPIO", "AM"),
        ("UNIAO", "AM"),
        ("DF", "DF"),
        ("", "PA"),
    ]
    assert saida.stat().st_mode & 0o777 == 0o600

    relatorio = capsys.readouterr().out
    assert "linhas da planilha: 10" in relatorio and "linhas da planilha: 11" in relatorio
    for proibido in [*CNPJS, "FICTICIO", "PRIVADA", "INVALIDO"]:
        assert proibido not in relatorio

    leitura = csv_contrato.ler("clientes_publicos", saida.read_bytes())
    assert not leitura.rejeitada
    assert len(leitura.registros) == 5


def test_sem_cabecalho_cgccfo_aborta(tmp_path):
    wb = Workbook()
    wb.active.append(("CNPJ", "NOME"))
    caminho = tmp_path / "x.xlsx"
    wb.save(caminho)
    try:
        conv.main([str(caminho), "--saida", str(tmp_path / "s.csv")])
    except SystemExit as e:
        assert "CGCCFO" in str(e)
    else:
        raise AssertionError("deveria abortar")
