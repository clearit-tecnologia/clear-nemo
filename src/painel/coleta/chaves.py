"""Chave canônica de ato normativo (spec 001 §6.4, plano T11).

Regras determinísticas e conservadoras: na dúvida, **não** gera chave (o item fica com a chave
`sha256:<hash>` do original e não é deduplicado). Nunca deduplicar por semelhança de título.

Formato: `<tipo>[-<órgão>]:<número>/<ano>`; nota técnica: `nt-<portal>:<aaaa.nnn>[:v<versão>]`.
"""

from __future__ import annotations

import re
import unicodedata

_MESES = "janeiro|fevereiro|mar[çc]o|abril|maio|junho|julho|agosto|setembro|outubro|novembro|dezembro"

# tipo → (slug, exige órgão)
_TIPOS: list[tuple[str, str, bool]] = [
    (r"ato\s+t[ée]cnico\s+conjunto", "ato-tecnico-conjunto", True),
    (r"ato\s+declarat[óo]rio\s+executivo", "ato-declaratorio-executivo", True),
    (r"ato\s+conjunto", "ato-conjunto", True),
    (r"instru[çc][ãa]o\s+normativa", "instrucao-normativa", True),
    (r"parecer\s+normativo", "parecer-normativo", True),
    (r"solu[çc][ãa]o\s+de\s+consulta", "solucao-de-consulta", True),
    (r"resolu[çc][ãa]o", "resolucao", True),
    (r"comunicado", "comunicado", True),
    (r"portaria", "portaria", True),
    (r"lei\s+complementar", "lei-complementar", False),
    (r"emenda\s+constitucional", "emenda-constitucional", False),
    (r"decreto-lei", "decreto-lei", False),  # antes de "decreto" e "lei"
    (r"decreto", "decreto", False),
    (r"(?<!-)lei", "lei", False),  # "Decreto-Lei nº 288" não é a Lei nº 288
]

# Órgão em maiúsculas: "RFB/CGIBS", "RFB CGIBS" (CGIBS publica sem a barra), "RFB/SUFIS/CGIBS/DIRETORIA-EXECUTIVA";
# preposições e o "E" não são órgão ("RESOLUÇÃO DO CGIBS" continua sem chave).
_SIGLA = r"(?!(?:D[AEO]S?|E)\b)[A-Z]{2,}[A-Z0-9]*(?:-[A-Z]{2,}[A-Z0-9]*)*"
_ORGAO = rf"(?P<orgao>{_SIGLA}(?:(?:\s*/\s*|\s+){_SIGLA})*)"
# "nº", "n°", "no", "n.º", "número" e "N 12" (sem o símbolo, como em "RESOLUÇÃO CGIBS N 12, DE ...")
_NUMERO = r"(?i:n[º°o]\.?|n\.?\s*º|n[úu]mero|n\.?(?=\s*\d))\s*(?P<numero>\d{1,3}(?:\.\d{3})*|\d+)"
_ANO = (
    r"(?:\s*/\s*(?P<ano1>(?:19|20)\d{2})\b"
    rf"|,?\s*(?i:de)\s+\d{{1,2}}[º°]?\s+(?i:de)\s+(?i:{_MESES})\s+(?i:de)\s+(?P<ano2>(?:19|20)\d{{2}})"
    r"|,?\s*(?i:de)\s+\d{1,2}/\d{1,2}/(?P<ano3>(?:19|20)\d{2}))"
)
_NEGATIVOS = re.compile(r"(?i:projeto\s+de\s*$|proposta\s+de\s*$|minuta\s+de\s*$|\bPL[PN]?\s*$)")

_PADROES = [
    (re.compile(rf"(?<![\w])(?i:{tipo})\s+(?:{_ORGAO}\s+)?{_NUMERO}{_ANO}"), slug, exige)
    for tipo, slug, exige in _TIPOS
]

_ABREV_LC = re.compile(r"(?<![\w])LC\s*(?:n[º°o]\.?\s*)?(?P<numero>\d{1,3})\s*/\s*(?P<ano>(?:19|20)\d{2})\b")

_NT = re.compile(
    r"(?<![\w])(?i:nota\s+t[ée]cnica|NT)\s*(?i:n[º°o]\.?\s*)?(?P<ano>20\d{2})\s*[.\-/]\s*(?P<seq>\d{3})"
    r"(?:\s*[-–—,.]?\s*(?i:vers[ãa]o|v\.?)\s*(?P<versao>\d+(?:\.\d+)*))?"  # "2025.002.v.1.00" (portal NF-e)
)


def _sem_acento_maiusculo(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn").upper()


def _slug_orgao(orgao: str) -> str:
    return re.sub(r"\s*/\s*|\s+", "-", _sem_acento_maiusculo(orgao)).lower()


def chave_ato(texto: str) -> str | None:
    """Primeiro ato normativo identificável no texto, com tipo, órgão (quando exigido), número e ano."""
    melhor: tuple[int, str] | None = None
    for padrao, slug, exige_orgao in _PADROES:
        for m in padrao.finditer(texto):
            antes = texto[max(0, m.start() - 20) : m.start()]
            if _NEGATIVOS.search(antes):
                continue
            orgao = m.group("orgao")
            if exige_orgao and not orgao:
                continue
            if not exige_orgao and orgao:
                continue  # "Lei CGIBS nº" não existe; evita casar texto estranho
            numero = m.group("numero").replace(".", "")
            ano = m.group("ano1") or m.group("ano2") or m.group("ano3")
            chave = f"{slug}-{_slug_orgao(orgao)}:{int(numero)}/{ano}" if orgao else f"{slug}:{int(numero)}/{ano}"
            if melhor is None or m.start() < melhor[0]:
                melhor = (m.start(), chave)
            break
    for m in _ABREV_LC.finditer(texto):
        antes = texto[max(0, m.start() - 20) : m.start()]
        if _NEGATIVOS.search(antes):
            continue
        chave = f"lei-complementar:{int(m.group('numero'))}/{m.group('ano')}"
        if melhor is None or m.start() < melhor[0]:
            melhor = (m.start(), chave)
        break
    return melhor[1] if melhor else None


def chave_nota_tecnica(texto: str, portal: str, *, com_versao: bool = True) -> str | None:
    m = _NT.search(texto)
    if not m:
        return None
    base = f"nt-{portal}:{m.group('ano')}.{m.group('seq')}"
    if com_versao and m.group("versao"):
        return f"{base}:v{m.group('versao')}"
    return base


def partes_nota_tecnica(texto: str) -> tuple[str, str | None] | None:
    """(número "aaaa.nnn", versão ou None) de uma NT citada no texto; reusa a mesma regex da chave."""
    m = _NT.search(texto)
    if not m:
        return None
    return f"{m.group('ano')}.{m.group('seq')}", m.group("versao")


def chave_por_hash(sha256: str) -> str:
    return f"sha256:{sha256}"


# Regras nomeadas usadas em `parametros.regra_chave` do catálogo.
REGRAS = {
    "ato": chave_ato,
    "resolucao_cgibs": chave_ato,
    "lei_complementar": chave_ato,
    "nota_tecnica_nfe": lambda t: chave_nota_tecnica(t, "nfe"),
    "nota_tecnica_nfse": lambda t: chave_nota_tecnica(t, "nfse"),
}


def aplicar_regra(regra: str | None, texto: str) -> str | None:
    if not regra:
        return None
    funcao = REGRAS.get(regra)
    if funcao is None:
        raise ValueError(f"regra de chave desconhecida: {regra}")
    return funcao(texto)
