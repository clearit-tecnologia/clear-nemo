"""Guarda de privacidade do prompt (P4; plano 002 §3, adendos 003 e 004-M2).

Dois tratamentos, conforme a origem da variável:

- **texto de norma** (ato público): CNPJ e CPF são trocados por `[CNPJ]` e `[CPF]` antes do envio
  (`mascarar_norma`). Um ADE no DOU com CNPJ não pode travar o item para sempre (P5);
- **contexto da ClearIT** (perfil, mapa, resumo agregado): CNPJ ou CPF é recusado
  (`exigir_limpo` → `PrivacidadeViolada`). Vale para todos os adaptadores.

Padrões reconhecidos: CNPJ numérico e alfanumérico (12 posições `[0-9A-Z]` + 2 DV), com ou sem
máscara, e CPF com ou sem máscara. Com máscara completa (`00.000.000/0000-00`, `000.000.000-00`)
o padrão basta; sem máscara, exige dígitos verificadores válidos, para não confundir com outros
números longos (protocolos, códigos de barras).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from painel.nucleo.ia.tipos import PrivacidadeViolada

_ANTES = r"(?<![\w./-])"
_DEPOIS = r"(?![\w]|[./-]\w)"
_CNPJ = re.compile(
    _ANTES
    + r"(?P<v>[0-9A-Z]{2}(?P<s1>\.?)[0-9A-Z]{3}(?P<s2>\.?)[0-9A-Z]{3}(?P<s3>/?)[0-9A-Z]{4}(?P<s4>-?)\d{2})"
    + _DEPOIS
)
_CPF = re.compile(_ANTES + r"(?P<v>\d{3}(?P<s1>\.?)\d{3}(?P<s2>\.?)\d{3}(?P<s3>-?)\d{2})" + _DEPOIS)
_SEPARADORES = re.compile(r"[./-]")

# Varredura tolerante (auditoria de 26/11): separadores com espaço, prefixo colado ("nº11.222..."),
# letra minúscula no CNPJ alfanumérico. Só mascara se os dígitos verificadores conferirem.
_SEP = r"[ \t./-]{0,3}"
_CNPJ_LIVRE = re.compile(
    r"(?<![0-9A-Za-z])(?=(?P<v>[0-9A-Za-z](?:" + _SEP + r"[0-9A-Za-z]){11}(?:" + _SEP + r"\d){2})(?![0-9]))"
)
_CPF_LIVRE = re.compile(r"(?<![0-9A-Za-z])(?=(?P<v>\d(?:" + _SEP + r"\d){10})(?![0-9]))")
_NAO_ALNUM = re.compile(r"[^0-9A-Za-z]")

MASCARA_CNPJ = "[CNPJ]"
MASCARA_CPF = "[CPF]"


def _dv_cnpj(base: str) -> str:
    """Dígitos verificadores do CNPJ (numérico ou alfanumérico: valor = código ASCII − 48)."""
    digitos = ""
    for pesos in ((5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2), (6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)):
        valores = base + digitos
        resto = sum((ord(c) - 48) * p for c, p in zip(valores, pesos, strict=True)) % 11
        digitos += "0" if resto < 2 else str(11 - resto)
    return digitos


def cnpj_valido(valor: str) -> bool:
    bruto = _SEPARADORES.sub("", valor).upper()
    if not re.fullmatch(r"[0-9A-Z]{12}\d{2}", bruto) or len(set(bruto)) == 1:
        return False
    return _dv_cnpj(bruto[:12]) == bruto[12:]


def cpf_valido(valor: str) -> bool:
    bruto = _SEPARADORES.sub("", valor)
    if not re.fullmatch(r"\d{11}", bruto) or len(set(bruto)) == 1:
        return False
    numeros = [int(c) for c in bruto]
    for n in (9, 10):
        soma = sum(numeros[i] * (n + 1 - i) for i in range(n))
        dv = soma * 10 % 11 % 10
        if dv != numeros[n]:
            return False
    return True


def _e_cnpj(m: re.Match[str]) -> bool:
    mascara_completa = m["s1"] == "." and m["s2"] == "." and m["s3"] == "/" and m["s4"] == "-"
    if mascara_completa:
        return True
    return cnpj_valido(m["v"])


def _e_cpf(m: re.Match[str]) -> bool:
    if m["s1"] == "." and m["s2"] == "." and m["s3"] == "-":
        return True
    return cpf_valido(m["v"])


def _mascarar_livre(texto: str, padrao: re.Pattern[str], valido, mascara: str) -> tuple[str, int]:
    trechos: list[tuple[int, int]] = []
    fim_ultimo = -1
    for m in padrao.finditer(texto):
        inicio, fim = m.start("v"), m.end("v")
        if inicio >= fim_ultimo and valido(m["v"]):
            trechos.append((inicio, fim))
            fim_ultimo = fim
    for inicio, fim in reversed(trechos):
        texto = texto[:inicio] + mascara + texto[fim:]
    return texto, len(trechos)


@dataclass(frozen=True)
class TextoMascarado:
    texto: str
    cnpj: int
    cpf: int


class GuardaPrivacidade:
    def mascarar_norma(self, texto: str) -> TextoMascarado:
        contagem = {"cnpj": 0, "cpf": 0}

        def trocar_cnpj(m: re.Match[str]) -> str:
            if _e_cnpj(m):
                contagem["cnpj"] += 1
                return MASCARA_CNPJ
            return m[0]

        def trocar_cpf(m: re.Match[str]) -> str:
            if _e_cpf(m):
                contagem["cpf"] += 1
                return MASCARA_CPF
            return m[0]

        texto = _CNPJ.sub(trocar_cnpj, texto)
        texto = _CPF.sub(trocar_cpf, texto)

        # varredura com sobreposição (lookahead): uma tentativa falha não pode "engolir" o início do documento
        texto, n = _mascarar_livre(
            texto, _CNPJ_LIVRE, lambda v: cnpj_valido(_NAO_ALNUM.sub("", v).upper()), MASCARA_CNPJ
        )
        contagem["cnpj"] += n
        texto, n = _mascarar_livre(texto, _CPF_LIVRE, lambda v: cpf_valido(_NAO_ALNUM.sub("", v)), MASCARA_CPF)
        contagem["cpf"] += n
        return TextoMascarado(texto, contagem["cnpj"], contagem["cpf"])

    def encontrar(self, texto: str) -> list[str]:
        """Tipos de documento encontrados ('cnpj', 'cpf'), sem devolver o valor."""
        achados = []
        if any(_e_cnpj(m) for m in _CNPJ.finditer(texto)) or any(
            cnpj_valido(_NAO_ALNUM.sub("", m["v"]).upper()) for m in _CNPJ_LIVRE.finditer(texto)
        ):
            achados.append("cnpj")
        if any(_e_cpf(m) for m in _CPF.finditer(texto)) or any(
            cpf_valido(_NAO_ALNUM.sub("", m["v"])) for m in _CPF_LIVRE.finditer(texto)
        ):
            achados.append("cpf")
        return achados

    def exigir_limpo(self, nome: str, texto: str) -> None:
        """Recusa contexto da ClearIT com CNPJ/CPF. A mensagem nunca repete o valor encontrado."""
        achados = self.encontrar(texto)
        if achados:
            raise PrivacidadeViolada(
                f"o contexto {nome!r} contém {' e '.join(a.upper() for a in achados)}; "
                "o prompt foi recusado e nada foi enviado ao LLM"
            )
