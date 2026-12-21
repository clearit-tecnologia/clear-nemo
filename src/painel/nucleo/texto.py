"""Texto e datas em pt-BR para a validação de domínio da classificação (plano 002 §7.2, ADR-22).

- `normalizar_para_comparacao` e `contem_trecho`: o trecho citado (pelo LLM ou pelo fiscal) precisa
  existir no texto extraído, tolerando só diferenças de forma (caixa, espaços, quebras de linha,
  hífen de quebra de linha, aspas e travessões).
- `numeros_ausentes`: todo número de um texto gerado precisa estar na base (título e trechos citados).
- `datas_absolutas` e `data_no_trecho`: a data só vale se aparece literalmente no trecho (CA002-07).
- `datas_relativas`: padrões FECHADOS calculados por código a partir da data de publicação
  (D002-07, Princípio 2). Qualquer outra expressão não é reconhecida e vai para a revisão humana.

Módulo puro: sem banco e sem I/O. As posições `inicio`/`fim` referem-se ao texto recebido; o chamador
deve passar o texto já em NFC (como sai da extração).
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

VERSAO = "texto-1"

# --- normalização para comparação -------------------------------------------------------------

_ASPAS_DUPLAS = str.maketrans(dict.fromkeys("“”„‟«»″", '"'))
_ASPAS_SIMPLES = str.maketrans(dict.fromkeys("‘’‚‛‹›′´`", "'"))
_TRACOS = str.maketrans(dict.fromkeys("‐‑‒–—―−", "-"))
# "°" (grau) aparece no lugar de "º" (ordinal) em PDFs e OCR: "1° de janeiro" == "1º de janeiro".
_ORDINAL = str.maketrans({"°": "º"})
_HIFEN_QUEBRA = re.compile(r"(\w)-[ \t]*\r?\n\s*(\w)")
_ESPACOS = re.compile(r"\s+")


def normalizar_para_comparacao(texto: str) -> str:
    """Forma canônica só para comparar trechos; nunca para exibir ou gravar."""
    t = unicodedata.normalize("NFC", texto)
    t = t.replace("­", "")  # hífen condicional (soft hyphen)
    t = t.translate(_TRACOS)
    t = _HIFEN_QUEBRA.sub(r"\1\2", t)  # "adequa-\nção" -> "adequação"
    t = t.translate(_ASPAS_DUPLAS).translate(_ASPAS_SIMPLES).translate(_ORDINAL)
    t = _ESPACOS.sub(" ", t).strip()
    return t.casefold()


def contem_trecho(texto: str, trecho: str, *, minimo_caracteres: int = 8) -> bool:
    """Trecho literal no texto, após normalizar os dois. Trecho curto demais não prova nada -> False."""
    alvo = normalizar_para_comparacao(trecho)
    if len(alvo) < minimo_caracteres:
        return False
    return alvo in normalizar_para_comparacao(texto)


# Número inteiro, não pedaço: "5" não passa só porque "2025" está na base (mesma regra do chatbot, plano 007 §7.4).
_NUMERO = re.compile(r"\d+(?:[.,]\d+)*")


def numeros_ausentes(texto: str, base: str) -> list[str]:
    """Números de `texto` (datas, anos, percentuais, valores, artigos) que não aparecem inteiros em `base`."""
    presentes = set(_NUMERO.findall(normalizar_para_comparacao(base)))
    return [n for n in _NUMERO.findall(normalizar_para_comparacao(texto)) if n not in presentes]


def pagina_do_trecho(paginas: Sequence[str], trecho: str) -> int | None:
    """Primeira página (1-based) que contém o trecho; None se nenhuma contém (ou trecho curto demais)."""
    for numero, pagina in enumerate(paginas, start=1):
        if contem_trecho(pagina, trecho):
            return numero
    return None


# --- datas ------------------------------------------------------------------------------------


@dataclass(frozen=True)
class DataEncontrada:
    data: date
    literal: str
    inicio: int
    fim: int
    tipo: Literal["absoluta", "relativa"]
    padrao: str
    expressao_relativa: str | None


_MESES = {
    "janeiro": 1,
    "fevereiro": 2,
    "março": 3,
    "marco": 3,
    "abril": 4,
    "maio": 5,
    "junho": 6,
    "julho": 7,
    "agosto": 8,
    "setembro": 9,
    "outubro": 10,
    "novembro": 11,
    "dezembro": 12,
}

_RE_NUMERICA = re.compile(r"(?<![\d/.])(\d{1,2})([/.])(\d{1,2})\2(\d{4})(?![\d/.]\d)")
_RE_EXTENSO = re.compile(
    r"(?<!\d)(\d{1,2})\s*[º°]?\s+de\s+(" + "|".join(_MESES) + r")\s+de\s+(\d{4})(?!\d)",
    re.IGNORECASE,
)


def _data_ou_none(ano: int, mes: int, dia: int) -> date | None:
    try:
        return date(ano, mes, dia)
    except ValueError:  # 31/02, 00/13 etc.: não é data, é ignorada
        return None


def datas_absolutas(texto: str) -> list[DataEncontrada]:
    """Datas escritas no texto (dd/mm/aaaa, dd.mm.aaaa, "1º de janeiro de 2027"), na ordem de aparição."""
    achadas: list[DataEncontrada] = []
    for m in _RE_NUMERICA.finditer(texto):
        d = _data_ou_none(int(m.group(4)), int(m.group(3)), int(m.group(1)))
        if d is not None:
            padrao = "dd/mm/aaaa" if m.group(2) == "/" else "dd.mm.aaaa"
            achadas.append(DataEncontrada(d, m.group(0), m.start(), m.end(), "absoluta", padrao, None))
    for m in _RE_EXTENSO.finditer(texto):
        mes = _MESES[m.group(2).casefold()]
        d = _data_ou_none(int(m.group(3)), mes, int(m.group(1)))
        if d is not None:
            achadas.append(DataEncontrada(d, m.group(0), m.start(), m.end(), "absoluta", "extenso", None))
    return sorted(achadas, key=lambda x: x.inicio)


def data_no_trecho(d: date, trecho: str) -> bool:
    """CA002-07: a data precisa aparecer literalmente no trecho, em algum formato reconhecido."""
    return any(x.data == d for x in datas_absolutas(trecho))


# Padrões relativos FECHADOS (D002-07). Ficam de fora, de propósito, e vão para a revisão humana
# (datas_relativas não os reconhece): número por extenso ("noventa dias"), regras de contagem de
# prazo da LC 95/1998 (art. 8º, § 1º), dias úteis, e referências a outro ato ("após a publicação do
# regulamento"). Por isso todos os padrões exigem "sua publicação".
_PUBLICACAO = r"sua\s+publica[çc][ãa]o"
# "90 (noventa) dias": o número continua em algarismos; o extenso entre parênteses só é aceito, não lido.
_N_DIAS = r"(\d{1,4})(?:\s*\([^()\d]{1,40}\))?\s+dias"

_ORDINAIS = {
    "primeiro": 1,
    "segundo": 2,
    "terceiro": 3,
    "quarto": 4,
    "quinto": 5,
    "sexto": 6,
    "sétimo": 7,
    "setimo": 7,
    "oitavo": 8,
    "nono": 9,
    "décimo primeiro": 11,
    "decimo primeiro": 11,
    "décimo segundo": 12,
    "decimo segundo": 12,
    "décimo": 10,
    "decimo": 10,
}
_ORDINAL_EXTENSO = "|".join(o.replace(" ", r"\s+") for o in sorted(_ORDINAIS, key=len, reverse=True))

_RE_NA_DATA = re.compile(rf"\b(?:na|a\s+partir\s+da)\s+data\s+de\s+{_PUBLICACAO}", re.IGNORECASE)
_RE_DIAS_APOS = re.compile(rf"\b{_N_DIAS}\s+ap[óo]s\s+a\s+(?:data\s+de\s+)?{_PUBLICACAO}(?:\s+oficial)?", re.IGNORECASE)
_RE_DECORRIDOS = re.compile(rf"\bdecorridos\s+{_N_DIAS}\s+de\s+{_PUBLICACAO}(?:\s+oficial)?", re.IGNORECASE)
_RE_MES_SUBSEQUENTE = re.compile(
    rf"\bprimeiro\s+dia\s+do\s+(?:({_ORDINAL_EXTENSO})|(\d{{1,2}})\s*[º°])\s+m[êe]s\s+subsequente\s+ao\s+de\s+{_PUBLICACAO}",
    re.IGNORECASE,
)


def _primeiro_dia_do_mes(base: date, meses_depois: int) -> date:
    indice = base.year * 12 + (base.month - 1) + meses_depois
    return date(indice // 12, indice % 12 + 1, 1)


def datas_relativas(texto: str, *, publicado_em: date | None) -> list[DataEncontrada]:
    """Datas de padrões relativos fechados, calculadas a partir de `publicado_em` (sem publicação -> [])."""
    if publicado_em is None:
        return []
    achadas: list[DataEncontrada] = []

    def registrar(m: re.Match[str], d: date, padrao: str) -> None:
        achadas.append(DataEncontrada(d, m.group(0), m.start(), m.end(), "relativa", padrao, m.group(0)))

    for m in _RE_NA_DATA.finditer(texto):
        registrar(m, publicado_em, "na_data_da_publicacao")
    for rx in (_RE_DIAS_APOS, _RE_DECORRIDOS):
        for m in rx.finditer(texto):
            registrar(m, publicado_em + timedelta(days=int(m.group(1))), "dias_apos_publicacao")
    for m in _RE_MES_SUBSEQUENTE.finditer(texto):
        if m.group(1):
            n = _ORDINAIS[_ESPACOS.sub(" ", m.group(1)).casefold()]
        else:
            n = int(m.group(2))
            if not 1 <= n <= 12:
                continue  # fora do padrão fechado: revisão humana
        registrar(m, _primeiro_dia_do_mes(publicado_em, n), "primeiro_dia_mes_subsequente")

    # Sem sobreposição: na mesma região, fica a expressão que começa antes (e, empatando, a mais longa).
    achadas.sort(key=lambda x: (x.inicio, -x.fim))
    resultado: list[DataEncontrada] = []
    for a in achadas:
        if not resultado or a.inicio >= resultado[-1].fim:
            resultado.append(a)
    return resultado
