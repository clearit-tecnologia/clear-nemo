"""Extração de HTML, XML do INLABS, texto de capítulo e CSV (spec 002 §5.1, tarefa 002-T09).

Mesmo contrato do PDF (`ResultadoExtracao`). XML lido sem entidades nem rede (`coleta.xmlseguro`).
"""

from __future__ import annotations

import csv
import io

from bs4 import BeautifulSoup

from painel.classificacao.extracao.tipos import Pagina, ResultadoExtracao
from painel.coleta import normalizacao, xmlseguro
from painel.coleta.contrato import FalhaColeta

VERSAO = "painel-doc 1"
SELETORES_DOCUMENTO = ("main", "#content", "article", "#conteudo", "body")  # página de ato (não de listagem)


def _ok(metodo, texto: str, tabelas=()) -> ResultadoExtracao:
    return ResultadoExtracao(metodo, VERSAO, (Pagina(1, texto, tabelas),))


def _falha(metodo, tipo, detalhe: str) -> ResultadoExtracao:
    return ResultadoExtracao(metodo, VERSAO, (), tipo, detalhe)


def extrair_html(conteudo: bytes, *, minimo_caracteres: int = 40) -> ResultadoExtracao:
    soup = normalizacao.limpar_html(normalizacao.html_para_soup(conteudo))
    for seletor in SELETORES_DOCUMENTO:
        alvo = soup.select_one(seletor)
        if alvo is not None:
            texto = "\n".join(" ".join(linha.split()) for linha in alvo.get_text("\n").splitlines() if linha.strip())
            if len(texto) >= minimo_caracteres:
                return _ok("html", texto)
    return _falha("html", "texto_curto", f"HTML com menos de {minimo_caracteres} caracteres de texto")


def extrair_xml_inlabs(conteudo: bytes, *, minimo_caracteres: int = 40) -> ResultadoExtracao:
    try:
        raiz = xmlseguro.ler(conteudo, "matéria do DOU")
    except FalhaColeta:
        return _falha("xml_inlabs", "arquivo_corrompido", "XML do INLABS inválido")
    partes = []
    for nome in ("Identifica", "Ementa", "Texto"):
        for el in raiz.iter():
            if xmlseguro.local(el.tag) == nome:
                bruto = "".join(el.itertext())
                if nome == "Texto":  # o corpo vem como HTML escapado dentro do XML
                    bruto = BeautifulSoup(bruto, "lxml").get_text("\n")
                partes.append("\n".join(" ".join(x.split()) for x in bruto.splitlines() if x.strip()))
    texto = "\n".join(p for p in partes if p)
    if len(texto) < minimo_caracteres:
        return _falha("xml_inlabs", "texto_curto", "matéria do DOU sem texto suficiente")
    return _ok("xml_inlabs", texto)


def extrair_texto(conteudo: bytes, *, minimo_caracteres: int = 20) -> ResultadoExtracao:
    try:
        texto = conteudo.decode("utf-8")
    except UnicodeDecodeError:
        return _falha("texto", "arquivo_corrompido", "texto não está em UTF-8")
    if len(texto.strip()) < minimo_caracteres:
        return _falha("texto", "texto_curto", "texto curto demais")
    return _ok("texto", texto)


def extrair_csv(conteudo: bytes, *, separador: str = ";", codificacao: str = "utf-8-sig") -> ResultadoExtracao:
    try:
        texto = conteudo.decode(codificacao)
    except (UnicodeDecodeError, LookupError):
        return _falha("tabela_csv", "arquivo_corrompido", f"CSV não está em {codificacao}")
    linhas = tuple(
        tuple(c.strip() or None for c in linha) for linha in csv.reader(io.StringIO(texto), delimiter=separador)
    )
    if len(linhas) < 2:
        return _falha("tabela_csv", "texto_curto", "CSV sem linhas de dados")
    return _ok("tabela_csv", texto, (linhas,))
