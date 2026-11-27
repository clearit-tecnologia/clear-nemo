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


def _listagem_para_revisao(tmp_path: Path) -> Path:
    c = CNPJS
    return _planilha(
        tmp_path,
        [
            (c[0], "", "EMPRESA SIMPLES FICTICIA LTDA", "SP", "Sao Paulo", "Brasil", "SIM"),
            (c[1], "", "EMPRESA GRANDE FICTICIA S.A.", "SP", "Sao Paulo", "Brasil", "NÃO"),
            (c[2], "", f"{_base(c[2])} PESSOA FICTICIA", "AM", "AMAZONAS", "Brasil", "NÃO"),
            (c[3], "", "EMPRESA MEDIA FICTICIA LTDA", "SP", "Sao Paulo", "Brasil", "NÃO"),
        ],
    )


def test_planilha_de_revisao_para_a_area_fiscal(tmp_path):
    entrada = _listagem_para_revisao(tmp_path)
    revisar = tmp_path / "entrada" / "a_revisar.csv"
    assert conv.main([str(entrada), "--saida", str(tmp_path / "f.csv"), "--a-revisar", str(revisar)]) == 0

    bruto = revisar.read_bytes()
    assert bruto.startswith(b"\xef\xbb\xbf")  # BOM: o Excel abre com acentos certos
    linhas = list(csv.DictReader(bruto.decode("utf-8-sig").splitlines(), delimiter=";"))
    assert [(r["regime_atual"], r["regime_correto"]) for r in linhas] == [
        ("DESCONHECIDO", ""),
        ("MEI", ""),
        ("DESCONHECIDO", ""),
    ]
    assert linhas[0]["sugestao"].startswith("REGULAR") and linhas[2]["sugestao"] == ""
    assert all("/" in r["cnpj"] for r in linhas)  # com máscara: o Excel não come os zeros
    assert revisar.stat().st_mode & 0o777 == 0o600


def test_correcoes_salvas_pelo_excel_tem_prioridade(tmp_path, capsys):
    entrada = _listagem_para_revisao(tmp_path)
    c = [cnpj.normalizar(x) for x in CNPJS]
    assert c[3].startswith("0")  # o caso em que o Excel tira o zero à esquerda
    # como o Excel salva: `;`, Windows-1252, CNPJ como número (sem zeros à esquerda), linhas sem correção
    texto = (
        "cnpj;razao_social;regime_atual;motivo;sugestao;regime_correto\n"
        f"{cnpj.formatar(c[1])};EMPRESA GRANDE FICTICIA S.A.;DESCONHECIDO;;;REGULAR\n"
        f"{int(c[3])};EMPRESA MÉDIA FICTÍCIA;DESCONHECIDO;;;simples\n"
        f"{cnpj.formatar(c[2])};PESSOA;MEI;;;\n"
    )
    correcoes = tmp_path / "regimes_corrigidos.csv"
    correcoes.write_bytes(texto.encode("cp1252"))
    saida = tmp_path / "f.csv"
    assert conv.main([str(entrada), "--saida", str(saida), "--correcoes", str(correcoes)]) == 0

    regimes = {r["cnpj"]: r["regime"] for r in csv.DictReader(saida.open(encoding="utf-8"))}
    assert regimes == {c[0]: "SIMPLES", c[1]: "REGULAR", c[2]: "MEI", c[3]: "SIMPLES"}
    assert "2  corrigidos pela área fiscal" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("linha", "mensagem"),
    [
        ("{cnpj};X;;;;LUCRO_REAL", "fora do domínio na linha 2"),
        ("11111111111112;X;;;;REGULAR", "CNPJ inválido na linha 2"),
    ],
)
def test_correcao_invalida_aborta_sem_repetir_o_valor(tmp_path, linha, mensagem):
    correcoes = tmp_path / "c.csv"
    correcoes.write_text("cnpj;razao_social;a;b;c;regime_correto\n" + linha.format(cnpj=CNPJS[0]) + "\n")
    with pytest.raises(SystemExit) as erro:
        conv.main([str(_listagem_para_revisao(tmp_path)), "--saida", str(tmp_path / "f.csv"),
                   "--correcoes", str(correcoes)])  # fmt: skip
    assert mensagem in str(erro.value)
    assert "LUCRO_REAL" not in str(erro.value) and "11111111111112" not in str(erro.value)
