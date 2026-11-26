"""Leitor do contrato CSV das tabelas de referência (spec 003 §5.3; plano 003 §5.3 e ADR-26).

Sem configuração (CA003-15): a codificação é UTF-8 estrito (com ou sem BOM) e, se falhar, Windows-1252;
o separador é o (`;` ou `,`) que reproduz o cabeçalho do contrato. Cabeçalho divergente, codificação
ilegível, arquivo grande demais ou nenhuma linha válida rejeitam a carga inteira (`motivo_rejeicao`).
Linha inválida é rejeitada sozinha e as demais seguem (D003-02). Esfera e regime vazios são aceitos e
viram pendência (§5.4). Mensagens de erro e o motivo de rejeição nunca repetem valores das células: do
cabeçalho, só se ecoa texto que é nome de coluna do contrato (auditoria de 26/11/2026). Campo com caractere
de controle (Unicode Cc, exceto as quebras de linha dentro de aspas) ou de formatação invisível (Cf, como
U+202E) rejeita a linha.
"""

from __future__ import annotations

import csv
import io
import unicodedata
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

from painel.referencia import cnpj as ncnpj

TABELAS: dict[str, tuple[str, ...]] = {
    "clientes_publicos": ("cnpj", "razao_social", "esfera", "uf", "municipio"),
    "fornecedores": ("cnpj", "razao_social", "regime", "percentual_compras"),
}
ESFERAS = ("UNIAO", "ESTADO", "DF", "MUNICIPIO")
REGIMES = ("SIMPLES", "SIMPLES_HIBRIDO", "REGULAR", "MEI", "DESCONHECIDO")
UFS = (
    "AC", "AL", "AM", "AP", "BA", "CE", "DF", "ES", "GO", "MA", "MG", "MS", "MT", "PA",
    "PB", "PE", "PI", "PR", "RJ", "RN", "RO", "RR", "RS", "SC", "SE", "SP", "TO",
)  # fmt: skip
NOMES_DE_COLUNA = frozenset(nome for colunas in TABELAS.values() for nome in colunas)
MAX_BYTES_PADRAO = 5 * 1024 * 1024
MAX_LINHAS_PADRAO = 50_000
_BOM = b"\xef\xbb\xbf"
_SEPARADORES = (";", ",")


@dataclass(frozen=True)
class ErroLinha:
    linha: int | None
    coluna: str | None
    codigo: str
    mensagem: str  # pt-BR; nunca repete o CNPJ nem outro valor da linha


@dataclass(frozen=True)
class Leitura:
    codificacao: str | None
    separador: str | None
    linhas_lidas: int
    registros: list[dict[str, Any]]
    erros: list[ErroLinha]
    motivo_rejeicao: str | None
    avisos: list[str] = field(default_factory=list)

    @property
    def rejeitada(self) -> bool:
        return self.motivo_rejeicao is not None

    @property
    def linhas_rejeitadas(self) -> int:
        return self.linhas_lidas if self.rejeitada else self.linhas_lidas - len(self.registros)


def _rejeitar(motivo: str, *, codificacao=None, separador=None, linhas_lidas=0, erros=None) -> Leitura:
    return Leitura(codificacao, separador, linhas_lidas, [], list(erros or []), motivo, [])


def _decodificar(conteudo: bytes) -> tuple[str, str] | None:
    if conteudo.startswith(_BOM):
        try:
            return conteudo[len(_BOM) :].decode("utf-8", errors="strict"), "utf-8-sig"
        except UnicodeDecodeError:
            return None  # BOM de UTF-8 com conteúdo que não é UTF-8: não adivinhamos
    try:
        return conteudo.decode("utf-8", errors="strict"), "utf-8"
    except UnicodeDecodeError:
        pass
    try:
        return conteudo.decode("cp1252", errors="strict"), "cp1252"
    except UnicodeDecodeError:
        return None


def _primeira_linha(texto: str) -> str:
    for linha in texto.splitlines():
        if linha.strip():
            return linha
    return ""


def _celulas(linha: str, separador: str) -> list[str]:
    return [c.strip() for c in next(csv.reader([linha], delimiter=separador), [])]


def _nome_conhecido(celula: str) -> bool:
    return celula.casefold() in NOMES_DE_COLUNA


def _exibivel(celula: str) -> str:
    """Texto do cabeçalho para a mensagem: só nome de coluna do contrato (de qualquer tabela, sem diferenciar
    maiúsculas) é ecoado. Qualquer outro texto pode ser dado (razão social, CNPJ, nome de pessoa) e não volta."""
    if _nome_conhecido(celula):
        return f"`{celula}`"
    return "um nome fora do contrato"


def _detectar_separador(cabecalho: str, esperado: tuple[str, ...]) -> tuple[str | None, str | None]:
    """(separador, None) se algum separador reproduz o contrato; senão (None, motivo da divergência)."""
    for sep in _SEPARADORES:
        if tuple(_celulas(cabecalho, sep)) == esperado:
            return sep, None
    # nenhum bate: usa o mais plausível (mais colunas) só para explicar a divergência
    provavel = max(_SEPARADORES, key=lambda s: (len(_celulas(cabecalho, s)), s == ";"))
    encontrado = _celulas(cabecalho, provavel)
    if not any(_nome_conhecido(c) for c in encontrado):
        return None, "a primeira linha não é o cabeçalho do contrato (o arquivo está sem cabeçalho?)"
    for i, nome in enumerate(esperado):
        if i >= len(encontrado):
            return None, f"coluna {i + 1}: esperado `{nome}`, encontrado nada (o cabeçalho tem {len(encontrado)} colunas)"
        if encontrado[i] != nome:
            return None, f"coluna {i + 1}: esperado `{nome}`, encontrado {_exibivel(encontrado[i])}"
    extra = _exibivel(encontrado[len(esperado)])
    return None, f"coluna {len(esperado) + 1}: não faz parte do contrato (encontrado {extra})"


def _tem_caractere_de_controle(valor: str) -> bool:
    """Cc (exceto \\r e \\n, quebras que o módulo csv já trata dentro de aspas) ou Cf (U+202E, U+200B, BOM...)."""
    return any(
        (cat := unicodedata.category(c)) == "Cf" or (cat == "Cc" and c not in "\r\n") for c in valor
    )


def _validar_linha(tabela: str, celulas: dict[str, str], linha: int) -> tuple[dict[str, Any] | None, list[ErroLinha]]:
    erros: list[ErroLinha] = []
    reg: dict[str, Any] = {"linha": linha}

    def erro(coluna: str, codigo: str, mensagem: str) -> None:
        erros.append(ErroLinha(linha, coluna, codigo, mensagem))

    bruto = celulas["cnpj"]
    if not bruto:
        erro("cnpj", "campo_obrigatorio", "CNPJ não informado")
    else:
        valor = ncnpj.normalizar(bruto)
        if ncnpj.valido(valor):
            reg["cnpj"] = valor
        else:  # nem tamanho nem dígito: qualquer detalhe a mais descreve o valor
            erro("cnpj", "cnpj_invalido", f"CNPJ inválido na linha {linha}")

    if not celulas["razao_social"]:
        erro("razao_social", "campo_obrigatorio", "razão social não informada")
    reg["razao_social"] = celulas["razao_social"]

    if tabela == "clientes_publicos":
        esfera = celulas["esfera"].upper()
        if esfera and esfera not in ESFERAS:
            erro("esfera", "valor_fora_do_dominio", "esfera fora do domínio; valores permitidos: " + ", ".join(ESFERAS))
        reg["esfera"] = esfera or None  # vazio = pendência (§5.4)
        uf = celulas["uf"].upper()
        if not uf:
            erro("uf", "campo_obrigatorio", "UF não informada")
        elif uf not in UFS:
            erro("uf", "uf_invalida", "UF inválida; use a sigla de uma das 27 unidades da federação")
        reg["uf"] = uf
        if not celulas["municipio"]:
            erro("municipio", "campo_obrigatorio", "município não informado")
        reg["municipio"] = celulas["municipio"]
    else:
        regime = celulas["regime"].upper()
        if regime and regime not in REGIMES:
            erro("regime", "valor_fora_do_dominio", "regime fora do domínio; valores permitidos: " + ", ".join(REGIMES))
        reg["regime"] = regime or None  # vazio = pendência (§5.4)
        reg["percentual_compras"] = None
        texto = celulas["percentual_compras"].replace("%", "").strip()
        if texto:
            try:
                pct = Decimal(texto.replace(",", "."))
            except InvalidOperation:
                pct = None
            if pct is None or not pct.is_finite():
                erro("percentual_compras", "percentual_invalido", "percentual_compras não é um número (use 12,5 ou 12.5)")
            elif not Decimal(0) <= pct <= Decimal(100):
                erro("percentual_compras", "percentual_invalido", "percentual_compras fora do intervalo de 0 a 100")
            elif pct.as_tuple().exponent < -2:  # type: ignore[operator]
                erro("percentual_compras", "percentual_invalido", "percentual_compras com mais de 2 casas decimais")
            else:
                reg["percentual_compras"] = pct
    return (None if erros else reg), erros


def _formatar_pct(valor: Decimal) -> str:
    return f"{valor:.2f}".replace(".", ",")


def ler(
    tabela: str, conteudo: bytes, *, max_linhas: int = MAX_LINHAS_PADRAO, max_bytes: int = MAX_BYTES_PADRAO
) -> Leitura:
    """Lê e valida um CSV do contrato. Nunca levanta exceção por conteúdo ruim: devolve a rejeição."""
    if tabela not in TABELAS:
        raise ValueError(f"Tabela desconhecida: {tabela!r}. Use uma de: {', '.join(TABELAS)}")
    esperado = TABELAS[tabela]
    if len(conteudo) > max_bytes:
        return _rejeitar(f"arquivo com {len(conteudo)} bytes; o limite é {max_bytes} bytes")
    if not conteudo.strip(b" \t\r\n" + _BOM):
        return _rejeitar("arquivo vazio")
    decodificado = _decodificar(conteudo)
    if decodificado is None:
        return _rejeitar("codificação ilegível: o arquivo não é UTF-8 nem Windows-1252")
    texto, codificacao = decodificado
    if "\x00" in texto:
        return _rejeitar("o arquivo contém caracteres nulos; não parece um CSV de texto", codificacao=codificacao)

    separador, divergencia = _detectar_separador(_primeira_linha(texto), esperado)
    if separador is None:
        motivo = f"cabeçalho fora do contrato de {tabela}.csv: {divergencia}. Esperado: {', '.join(esperado)}"
        return _rejeitar(
            motivo, codificacao=codificacao, erros=[ErroLinha(1, None, "colunas_divergentes", motivo)]
        )

    leitor = csv.reader(io.StringIO(texto, newline=""), delimiter=separador)
    registros: list[dict[str, Any]] = []
    erros: list[ErroLinha] = []
    vistos: dict[str, int] = {}
    linhas_lidas = 0
    cabecalho_lido = False
    try:
        for celulas in leitor:
            if not any(c.strip() for c in celulas):
                continue  # linha em branco (comum no fim de exportações)
            if not cabecalho_lido:
                cabecalho_lido = True
                continue
            linha = leitor.line_num
            linhas_lidas += 1
            if linhas_lidas > max_linhas:
                return _rejeitar(
                    f"o arquivo passa do limite de {max_linhas} linhas de dados",
                    codificacao=codificacao, separador=separador, linhas_lidas=linhas_lidas,
                )  # fmt: skip
            if len(celulas) != len(esperado):
                erros.append(
                    ErroLinha(linha, None, "colunas_divergentes",
                              f"a linha tem {len(celulas)} colunas; o contrato tem {len(esperado)}")
                )  # fmt: skip
                continue
            valores = dict(zip(esperado, (c.strip() for c in celulas), strict=True))
            controle = [
                ErroLinha(linha, coluna, "caractere_controle",
                          f"{coluna} contém caractere de controle ou de formatação invisível; remova-o")
                for coluna, valor in valores.items()
                if _tem_caractere_de_controle(valor)
            ]  # fmt: skip
            if controle:
                erros.extend(controle)
                continue
            reg, erros_linha = _validar_linha(tabela, valores, linha)
            cnpj_lido = ncnpj.normalizar(valores["cnpj"])
            if ncnpj.valido(cnpj_lido):
                if cnpj_lido in vistos:
                    erros_linha.append(
                        ErroLinha(linha, "cnpj", "cnpj_duplicado", f"CNPJ repetido; já aparece na linha {vistos[cnpj_lido]}")
                    )
                    reg = None
                else:
                    vistos[cnpj_lido] = linha
            erros.extend(erros_linha)
            if reg is not None:
                registros.append(reg)
    except csv.Error as erro:
        return _rejeitar(
            f"CSV malformado perto da linha {leitor.line_num}: {erro}",
            codificacao=codificacao, separador=separador, linhas_lidas=linhas_lidas, erros=erros,
        )  # fmt: skip

    avisos: list[str] = []
    if tabela == "fornecedores":
        soma = sum((r["percentual_compras"] or Decimal(0) for r in registros), Decimal(0))
        if soma > 100:
            avisos.append(f"a soma de percentual_compras das linhas aceitas é {_formatar_pct(soma)}%, acima de 100%")

    motivo = None
    if linhas_lidas == 0:
        motivo = "o arquivo só tem o cabeçalho, sem linhas de dados"
    elif not registros:
        motivo = f"nenhuma linha válida entre as {linhas_lidas} lidas"
    return Leitura(codificacao, separador, linhas_lidas, [] if motivo else registros, erros, motivo, avisos)


def pendencias_de(tabela: str, registros: list[dict[str, Any]]) -> int:
    """Quantas linhas viram pendência (RF13): cliente sem esfera; fornecedor sem regime ou DESCONHECIDO."""
    if tabela == "clientes_publicos":
        return sum(1 for r in registros if r["esfera"] is None)
    return sum(1 for r in registros if r["regime"] in (None, "DESCONHECIDO"))
