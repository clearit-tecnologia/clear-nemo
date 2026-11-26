"""CNPJ numérico e alfanumérico (plano 003, ADR-27).

Formato: 12 posições `[0-9A-Z]` (raiz + ordem) e 2 dígitos verificadores numéricos. O DV é o módulo 11
tradicional com o valor de cada caractere = código ASCII − 48; para dígitos, dá o cálculo de sempre
(`'A'` vale 17, `'Z'` vale 42). Todos os caracteres iguais é inválido, como no numérico.

Módulo único usado pela carga das tabelas de referência e pela `GuardaPrivacidade` do plano 002.
Nenhuma função daqui devolve ou registra o valor em mensagem de erro.
"""

from __future__ import annotations

import re

_SEPARADORES = re.compile(r"[./-]")
_FORMATO = re.compile(r"[0-9A-Z]{12}[0-9]{2}")
_BASE = re.compile(r"[0-9A-Z]{12}")
_PESOS = ((5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2), (6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2))


def normalizar(valor: str) -> str:
    """Tira a máscara (`.`, `/`, `-`) e os espaços das pontas e passa para maiúsculas. Não valida."""
    return _SEPARADORES.sub("", valor.strip()).upper()


def digitos_verificadores(base: str) -> str:
    """Os 2 DV de uma base de 12 posições `[0-9A-Z]` (já normalizada)."""
    if not _BASE.fullmatch(base):
        raise ValueError("a base do CNPJ precisa ter 12 posições com dígitos ou letras maiúsculas")
    digitos = ""
    for pesos in _PESOS:
        valores = base + digitos
        resto = sum((ord(c) - 48) * p for c, p in zip(valores, pesos, strict=True)) % 11
        digitos += "0" if resto < 2 else str(11 - resto)
    return digitos


def valido(valor: str) -> bool:
    bruto = normalizar(valor)
    if not _FORMATO.fullmatch(bruto) or len(set(bruto)) == 1:
        return False
    return digitos_verificadores(bruto[:12]) == bruto[12:]


def formatar(valor: str) -> str:
    """Máscara `00.000.000/0000-00` (também para o alfanumérico)."""
    b = normalizar(valor)
    if not _FORMATO.fullmatch(b):
        raise ValueError("CNPJ fora do formato de 14 posições")
    return f"{b[:2]}.{b[2:5]}.{b[5:8]}/{b[8:12]}-{b[12:]}"
