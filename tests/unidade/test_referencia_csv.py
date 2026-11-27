"""Leitor do contrato CSV (003-T05; CA003-09, 10 e 11 no nível do leitor) e fixtures (003-T04)."""

from decimal import Decimal
from pathlib import Path

import pytest

from painel.referencia import cnpj, csv_contrato
from tests.apoio import gerar_cnpj

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "referencia"
CAB_C = "cnpj,razao_social,esfera,uf,municipio"
CAB_F = "cnpj,razao_social,regime,percentual_compras"
C1, C2, C3 = gerar_cnpj.gerar(3, semente=4242)


def fixture(nome: str) -> bytes:
    return (FIXTURES / nome).read_bytes()


def ler_c(texto: str, **kw) -> csv_contrato.Leitura:
    return csv_contrato.ler("clientes_publicos", texto.encode("utf-8"), **kw)


def ler_f(texto: str, **kw) -> csv_contrato.Leitura:
    return csv_contrato.ler("fornecedores", texto.encode("utf-8"), **kw)


def test_fixtures_versionadas_sao_as_do_gerador():
    gerado = gerar_cnpj.gerar_fixtures()
    assert sorted(gerado) == sorted(p.name for p in FIXTURES.glob("*.csv"))
    for nome, conteudo in gerado.items():
        assert fixture(nome) == conteudo, f"{nome} desatualizada; rode `uv run python -m tests.apoio.gerar_cnpj`"


def test_fixture_validos_20_linhas_todas_as_esferas():
    leitura = csv_contrato.ler("clientes_publicos", fixture("clientes_publicos.validos.csv"))
    assert (leitura.linhas_lidas, len(leitura.registros), leitura.erros, leitura.motivo_rejeicao) == (20, 20, [], None)
    assert {r["esfera"] for r in leitura.registros} == set(csv_contrato.ESFERAS)
    assert any(not r["cnpj"].isdigit() for r in leitura.registros)  # alfanuméricos
    assert all(cnpj.valido(r["cnpj"]) and r["cnpj"] == r["cnpj"].upper() for r in leitura.registros)
    assert any("," in r["razao_social"] for r in leitura.registros)  # campo com aspas


def test_fixture_fornecedores_todos_os_regimes():
    leitura = csv_contrato.ler("fornecedores", fixture("fornecedores.csv"))
    assert len(leitura.registros) == 12 and not leitura.erros
    assert {r["regime"] for r in leitura.registros} == set(csv_contrato.REGIMES)
    assert sum(r["regime"] == "DESCONHECIDO" for r in leitura.registros) == 3
    assert csv_contrato.pendencias_de("fornecedores", leitura.registros) == 3
    pcts = [r["percentual_compras"] for r in leitura.registros]
    assert Decimal("12.5") in pcts and Decimal("4.75") in pcts and None in pcts


def test_fixture_pendencias_2_sem_esfera():
    leitura = csv_contrato.ler("clientes_publicos", fixture("clientes_publicos.pendencias.csv"))
    assert csv_contrato.pendencias_de("clientes_publicos", leitura.registros) == 2
    assert [r["linha"] for r in leitura.registros if r["esfera"] is None] == [4, 11]


@pytest.mark.parametrize(
    ("codificar", "separador", "codificacao"),
    [
        (lambda t: t.encode("utf-8"), ",", "utf-8"),
        (lambda t: b"\xef\xbb\xbf" + t.encode("utf-8"), ",", "utf-8-sig"),
        (lambda t: t.encode("cp1252"), ";", "cp1252"),
        (lambda t: b"\xef\xbb\xbf" + t.encode("utf-8"), ";", "utf-8-sig"),
        (lambda t: t.encode("cp1252"), ",", "cp1252"),
    ],
)
def test_deteccao_de_codificacao_e_separador(codificar, separador, codificacao):
    linhas = [CAB_C, f"{C1},Prefeitura Fictícia de São Teste,MUNICIPIO,AM,Município Fictício Ãéç"]
    texto = "\r\n".join(x.replace(",", separador) for x in linhas) + "\r\n"
    leitura = csv_contrato.ler("clientes_publicos", codificar(texto))
    assert (leitura.codificacao, leitura.separador) == (codificacao, separador)
    assert leitura.registros[0]["razao_social"] == "Prefeitura Fictícia de São Teste"
    assert leitura.registros[0]["municipio"] == "Município Fictício Ãéç"


def test_fixture_cp1252_ponto_e_virgula():
    leitura = csv_contrato.ler("clientes_publicos", fixture("clientes_publicos.cp1252_ponto_virgula.csv"))
    assert (leitura.codificacao, leitura.separador, len(leitura.registros)) == ("cp1252", ";", 12)
    assert leitura.registros[1]["razao_social"].startswith("Secretaria Fictícia de Saúde")


def test_ca003_09_dv_errado_rejeita_so_a_linha():
    conteudo = fixture("clientes_publicos.dv_errado.csv")
    leitura = csv_contrato.ler("clientes_publicos", conteudo)
    assert leitura.motivo_rejeicao is None and len(leitura.registros) == 4 and leitura.linhas_rejeitadas == 1
    [erro] = leitura.erros
    assert (erro.linha, erro.coluna, erro.codigo) == (3, "cnpj", "cnpj_invalido")
    errado = conteudo.decode().splitlines()[2].split(",")[0]
    assert errado not in erro.mensagem and errado[:8] not in erro.mensagem


def test_ca003_10_cabecalho_errado_rejeita_tudo():
    leitura = csv_contrato.ler("clientes_publicos", fixture("clientes_publicos.cabecalho_errado.csv"))
    assert leitura.rejeitada and leitura.registros == []
    assert "coluna 3: esperado `esfera`, encontrado um nome fora do contrato" in leitura.motivo_rejeicao
    assert "esfera_admin" not in leitura.motivo_rejeicao  # texto desconhecido não é ecoado
    assert leitura.erros[0].codigo == "colunas_divergentes"


@pytest.mark.parametrize(
    ("cabecalho", "trecho"),
    [
        ("cnpj;razao_social;esfera;uf", "coluna 5: esperado `municipio`, encontrado nada"),
        (CAB_C + ",extra", "coluna 6: não faz parte do contrato"),
        ("CNPJ,razao_social,esfera,uf,municipio", "coluna 1: esperado `cnpj`, encontrado `CNPJ`"),
    ],
)
def test_cabecalho_divergente_explica_a_coluna(cabecalho, trecho):
    leitura = ler_c(f"{cabecalho}\n{C1},Órgão Fictício de Teste,UNIAO,DF,Vila Fictícia\n")
    assert leitura.rejeitada and trecho in leitura.motivo_rejeicao


def test_arquivo_sem_cabecalho_nao_repete_o_cnpj():
    leitura = ler_c(f"{C1},Órgão Fictício de Teste,UNIAO,DF,Vila Fictícia\n")
    assert leitura.rejeitada and "a primeira linha não é o cabeçalho do contrato" in leitura.motivo_rejeicao
    for proibido in (C1, cnpj.formatar(C1), "Órgão Fictício"):
        assert proibido not in leitura.motivo_rejeicao
        assert all(proibido not in e.mensagem for e in leitura.erros)


def test_ca003_11_regime_fora_do_dominio_lista_os_permitidos():
    leitura = csv_contrato.ler("fornecedores", fixture("fornecedores.lucro_presumido.csv"))
    [erro] = leitura.erros
    assert (erro.linha, erro.coluna, erro.codigo) == (3, "regime", "valor_fora_do_dominio")
    assert "valores permitidos: SIMPLES, SIMPLES_HIBRIDO, REGULAR, MEI, DESCONHECIDO" in erro.mensagem
    assert len(leitura.registros) == 3


def test_esfera_fora_do_dominio_e_vazios_aceitos():
    leitura = ler_c(
        f"{CAB_C}\n{C1},Órgão Fictício de Teste,FEDERAL,DF,Vila Fictícia\n{C2},Prefeitura Fictícia de Teste,,AM,Vila\n"
    )
    [erro] = leitura.erros
    assert erro.codigo == "valor_fora_do_dominio" and "UNIAO, ESTADO, DF, MUNICIPIO" in erro.mensagem
    assert [r["esfera"] for r in leitura.registros] == [None]
    f = ler_f(f"{CAB_F}\n{C1},Fornecedor Fictício de Teste,,\n{C2},Fornecedor Fictício de Teste 2,mei,3\n")
    assert [(r["regime"], r["percentual_compras"]) for r in f.registros] == [(None, None), ("MEI", Decimal(3))]
    assert csv_contrato.pendencias_de("fornecedores", f.registros) == 1


@pytest.mark.parametrize(
    ("uf", "codigo"), [("XX", "uf_invalida"), ("", "campo_obrigatorio"), ("Amazonas", "uf_invalida")]
)
def test_uf(uf, codigo):
    leitura = ler_c(f"{CAB_C}\n{C1},Órgão Fictício de Teste,UNIAO,{uf},Vila Fictícia\n{C2},Outro Fictício,UNIAO,am,V\n")
    assert [e.codigo for e in leitura.erros] == [codigo]
    assert leitura.registros[0]["uf"] == "AM"


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [("12,5", Decimal("12.5")), ("12.5", Decimal("12.5")), ("0", Decimal(0)), ("100", Decimal(100)),
     (" 7,25 ", Decimal("7.25")), ("", None)],
)  # fmt: skip
def test_percentual_valido(valor, esperado):
    leitura = csv_contrato.ler("fornecedores", f'{CAB_F}\n{C1},Fornecedor Fictício,REGULAR,"{valor}"\n'.encode())
    assert leitura.registros[0]["percentual_compras"] == esperado


@pytest.mark.parametrize("valor", ["120", "-1", "abc", "1.234,5", "12,345", "NaN", "100,01"])
def test_percentual_invalido(valor):
    leitura = csv_contrato.ler(
        "fornecedores", f'{CAB_F}\n{C1},Fornecedor Fictício,REGULAR,"{valor}"\n{C2},Outro,MEI,1\n'.encode()
    )
    assert [e.codigo for e in leitura.erros] == ["percentual_invalido"]
    assert len(leitura.registros) == 1


def test_cnpj_duplicado_segunda_ocorrencia_rejeitada():
    leitura = ler_c(
        f"{CAB_C}\n{C1},Órgão Fictício de Teste,UNIAO,DF,Vila\n{C2},Outro Fictício,ESTADO,AM,Vila\n"
        f"{cnpj.formatar(C1)},Repetido Fictício,MUNICIPIO,AM,Vila\n"
    )
    [erro] = leitura.erros
    assert (erro.linha, erro.codigo) == (4, "cnpj_duplicado") and "linha 2" in erro.mensagem
    assert [r["cnpj"] for r in leitura.registros] == [C1, C2]


def test_campos_obrigatorios_e_numero_de_colunas():
    leitura = ler_c(f"{CAB_C}\n,Sem CNPJ Fictício,UNIAO,DF,V\n{C1},,UNIAO,DF,\n{C2},Curta,UNIAO,DF\n{C3},Ok,DF,DF,V\n")
    codigos = [(e.linha, e.coluna, e.codigo) for e in leitura.erros]
    assert codigos == [
        (2, "cnpj", "campo_obrigatorio"),
        (3, "razao_social", "campo_obrigatorio"),
        (4, None, "colunas_divergentes"),
    ]
    assert leitura.linhas_rejeitadas == 3 and len(leitura.registros) == 1


def test_municipio_vazio_e_aceito_sem_pendencia():
    leitura = ler_c(f"{CAB_C}\n{C1},Órgão Fictício,UNIAO,DF,\n")
    assert not leitura.erros
    assert leitura.registros[0]["municipio"] is None


def test_cnpj_curto_nao_completa_zeros():
    curto = C1[1:] if C1.startswith("0") else "1222333000181"
    leitura = ler_c(f"{CAB_C}\n{curto},Órgão Fictício,UNIAO,DF,V\n{C2},Ok,DF,DF,V\n")
    assert leitura.erros[0].codigo == "cnpj_invalido" and leitura.erros[0].mensagem == "CNPJ inválido na linha 2"


def test_mensagens_nunca_repetem_valores_da_linha():
    errado = gerar_cnpj.dv_errado(C1)
    leitura = ler_c(
        f"{CAB_C}\n{errado},Razão Fictícia Secreta,{C2},XX,Vila Secreta\n{C3},Ok,UNIAO,DF,V\n{C3},Dup,UNIAO,DF,V\n"
    )
    assert len(leitura.erros) == 4
    for e in leitura.erros:
        for proibido in (errado, C2, C3, cnpj.formatar(C3), "Secreta"):
            assert proibido not in e.mensagem


def test_soma_de_percentual_acima_de_100_e_aviso():
    leitura = ler_f(f'{CAB_F}\n{C1},F1 Fictício,SIMPLES,"60,5"\n{C2},F2 Fictício,REGULAR,40\n')
    assert leitura.motivo_rejeicao is None and len(leitura.registros) == 2
    assert leitura.avisos == ["a soma de percentual_compras das linhas aceitas é 100,50%, acima de 100%"]
    assert ler_f(f"{CAB_F}\n{C1},F1,SIMPLES,60\n{C2},F2,REGULAR,40\n").avisos == []


@pytest.mark.parametrize(
    ("conteudo", "trecho"),
    [
        (b"", "arquivo vazio"),
        (b"\xef\xbb\xbf\r\n\r\n", "arquivo vazio"),
        (CAB_C.encode() + b"\n", "só tem o cabeçalho"),
        (CAB_C.encode() + b"\n,,,,\n\n", "só tem o cabeçalho"),
        (b"\x81\x8d\x8f\x90\x9d", "codificação ilegível"),
        (b"\xef\xbb\xbf" + CAB_C.encode() + b"\n\xe9\n", "codificação ilegível"),
    ],
)
def test_rejeicoes_da_carga_inteira(conteudo, trecho):
    leitura = csv_contrato.ler("clientes_publicos", conteudo)
    assert leitura.rejeitada and trecho in leitura.motivo_rejeicao and leitura.registros == []


def test_nenhuma_linha_valida_rejeita():
    leitura = ler_c(f"{CAB_C}\n{gerar_cnpj.dv_errado(C1)},X,UNIAO,DF,V\n")
    assert leitura.rejeitada and "nenhuma linha válida" in leitura.motivo_rejeicao
    assert leitura.linhas_rejeitadas == 1 and leitura.erros[0].codigo == "cnpj_invalido"


def test_limites_de_linhas_e_de_tamanho():
    linhas = "".join(f"{c},F,UNIAO,DF,V\n" for c in gerar_cnpj.gerar(4, semente=1))
    assert "limite de 3 linhas" in ler_c(f"{CAB_C}\n{linhas}", max_linhas=3).motivo_rejeicao
    assert ler_c(f"{CAB_C}\n{linhas}", max_linhas=4).motivo_rejeicao is None
    assert "o limite é 10 bytes" in ler_c(f"{CAB_C}\n{linhas}", max_bytes=10).motivo_rejeicao


def test_tabela_desconhecida():
    with pytest.raises(ValueError, match="Tabela desconhecida"):
        csv_contrato.ler("clientes", b"x")


# ---- auditoria de segurança/LGPD de 26/11/2026 ------------------------------------------------------


@pytest.mark.parametrize(
    "primeira",
    [
        "Prefeitura Fictícia de Teste,Município Fictício,UNIAO,DF,Vila",  # sem dígitos: antes era ecoado
        "cnpj,Fulana Fictícia da Silva,esfera,uf,municipio",
        "cnpj,razao_social,esfera,uf,municipio,Beltrano Fictício",
        "José Fictício;Rua Fictícia 1;UNIAO;DF;Vila",
    ],
)
def test_cabecalho_errado_nao_ecoa_texto_que_nao_e_nome_de_coluna(primeira):
    leitura = ler_c(f"{primeira}\n{C1},Órgão Fictício,UNIAO,DF,V\n")
    assert leitura.rejeitada
    textos = [leitura.motivo_rejeicao, *(e.mensagem for e in leitura.erros)]
    for proibido in ("Prefeitura", "Município Fictício", "Fulana", "Beltrano", "José", "Rua Fictícia"):
        assert all(proibido not in t for t in textos), proibido


def test_cabecalho_com_nome_de_coluna_conhecido_e_ecoado():
    leitura = ler_c(f"cnpj,razao_social,regime,uf,municipio\n{C1},Órgão Fictício,UNIAO,DF,V\n")
    assert "coluna 3: esperado `esfera`, encontrado `regime`" in leitura.motivo_rejeicao


@pytest.mark.parametrize("bruto", ["12.345.678/0001-0X", "123", gerar_cnpj.dv_errado(C1), "AB.CDE.FGH/IJKL-MN"])
def test_cnpj_invalido_diz_so_cnpj_invalido_e_a_linha(bruto):
    leitura = ler_c(f"{CAB_C}\n{C2},Ok,UNIAO,DF,V\n{bruto},Órgão Fictício,UNIAO,DF,V\n")
    [erro] = leitura.erros
    assert (erro.linha, erro.coluna, erro.codigo) == (3, "cnpj", "cnpj_invalido")
    assert erro.mensagem == "CNPJ inválido na linha 3"


@pytest.mark.parametrize(
    "intruso",
    ["\u202e", "\u200b", "\u2066", "\ufeff", "\x07", "\x1b", "\x7f", "\x85", "\t"],
)
def test_campo_com_caractere_de_controle_rejeita_so_a_linha(intruso):
    leitura = ler_c(f'{CAB_C}\n{C1},"Órgão{intruso}Fictício",UNIAO,DF,V\n{C2},Ok,UNIAO,DF,"Vila{intruso}X"\n'
                    f"{C3},Ok,UNIAO,DF,V\n")  # fmt: skip
    assert [(e.linha, e.coluna, e.codigo) for e in leitura.erros] == [
        (2, "razao_social", "caractere_controle"), (3, "municipio", "caractere_controle"),
    ]  # fmt: skip
    assert [r["cnpj"] for r in leitura.registros] == [C3]
    assert all("Órgão" not in e.mensagem and intruso not in e.mensagem for e in leitura.erros)


def test_quebra_de_linha_dentro_de_aspas_continua_aceita():
    leitura = ler_c(f'{CAB_C}\n{C1},"Órgão Fictício\nde Teste",UNIAO,DF,V\n{C2},"Outro\r\nFictício",UNIAO,DF,V\n')
    assert leitura.erros == [] and len(leitura.registros) == 2
