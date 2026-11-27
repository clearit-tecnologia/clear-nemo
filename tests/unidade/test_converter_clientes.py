"""scripts/converter_clientes.py: LISTAGEM DE CLIENTES (xlsx do ERP) → CSV clientes_publicos (dados fictícios)."""

import csv
import importlib.util
from pathlib import Path

import pytest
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


def test_correcoes_da_area_fiscal_tem_prioridade_sobre_o_erp(tmp_path, capsys):
    from painel.referencia import cnpj

    c = [cnpj.normalizar(x) for x in CNPJS]
    entrada = _planilha(
        tmp_path,
        [
            (c[0], "", "ESTADO FICTICIO MARCADO N/D", "MT", "Mato Grosso", "Brasil", "NÃO", "N/D"),
            (c[1], "", "TRIBUNAL ELEITORAL FICTICIO", "MS", "Mato Grosso do Sul", "Brasil", "NÃO", "ESTADUAL"),
            (c[2], "", "EMPRESA PRIVADA MARCADA PUBLICA", "SP", "São Paulo", "Brasil", "NÃO", "MUNICIPAL"),
            (c[3], "", "ORGAO SEM CORRECAO", "AM", "Amazonas", "Brasil", "NÃO", "ESTADUAL"),
            (c[4], "", "EMPRESA PRIVADA", "SP", "São Paulo", "Brasil", "NÃO", "N/D"),
        ],
    )
    # como o Excel salva: `;`, Windows-1252, texto livre na esfera, CNPJ como número (sem zeros à esquerda)
    texto = (
        "cnpj;razao_social;esfera_correta\n"
        f"{cnpj.formatar(c[0])};Estado;Estado\n"
        f"{int(c[1])};TRE;União\n"
        f"{cnpj.formatar(c[2])};Empresa;não público\n"
        f"{cnpj.formatar(c[3])};Sem correção;\n"
        f"{cnpj.formatar(c[5])};Fora da listagem;MUNICIPIO\n"
    )
    correcoes = tmp_path / "esferas_corrigidas.csv"
    correcoes.write_bytes(texto.encode("cp1252"))
    saida = tmp_path / "clientes.csv"
    assert conv.main([str(entrada), "--saida", str(saida), "--correcoes", str(correcoes)]) == 0

    esferas = {r["cnpj"]: r["esfera"] for r in csv.DictReader(saida.open(encoding="utf-8"))}
    assert esferas == {c[0]: "ESTADO", c[1]: "UNIAO", c[3]: "ESTADO"}
    relatorio = capsys.readouterr().out
    assert "2  esfera corrigida pela área fiscal" in relatorio
    assert "1  excluídos pela área fiscal (NAO_PUBLICO)" in relatorio
    assert "1  correções de CNPJ que não está na listagem" in relatorio


def test_correcao_de_esfera_fora_do_dominio_aborta(tmp_path):
    correcoes = tmp_path / "c.csv"
    correcoes.write_text(f"cnpj;esfera_correta\n{CNPJS[0]};ESTADUAL\n")
    entrada = _planilha(tmp_path, [])
    with pytest.raises(SystemExit) as erro:
        conv.main([str(entrada), "--saida", str(tmp_path / "s.csv"), "--correcoes", str(correcoes)])
    assert "esfera_correta fora do domínio na linha 2" in str(erro.value)
    assert "ESTADUAL" not in str(erro.value)
