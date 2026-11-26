"""Lado do subprocesso da extração de PDF (ADR-21). Uso interno de `pdf.extrair_pdf`.

Roda em processo `spawn`, com `RLIMIT_AS` aplicado antes de importar o pdfplumber. Fala com o
pai por um `Pipe` de mão única:

- `("ocr", k)`: vai começar o OCR de k páginas (o pai estende o prazo em k × timeout por página);
- `("resultado", dict)`: chaves `metodo`, `paginas`, `tipo_falha`, `detalhe`, `versao_ocr`.

Nenhuma mensagem de erro carrega texto do PDF: só contagens, números de página e nomes de classe.
"""

from __future__ import annotations

import json
import os
import resource
from multiprocessing.connection import Connection
from pathlib import Path
from typing import TYPE_CHECKING, Any

from painel.classificacao.extracao.tipos import Pagina, TipoFalhaExtracao

if TYPE_CHECKING:
    from painel.classificacao.extracao.pdf import LimitesPdf


_RESERVA_BYTES = 4 * 1024 * 1024


class _LimiteAbaixoDoInicial(RuntimeError):
    """O limite de memória é menor que o que o subprocesso já ocupa antes de abrir o PDF."""


def executar(caminho: str, limites: LimitesPdf, com_tabelas: bool, conexao: Connection) -> None:
    """Ponto de entrada do subprocesso."""
    # Grupo de processos próprio: o pai encerra também um Tesseract em andamento.
    os.setpgrp()
    _limpar_ambiente()
    reserva: bytearray | None = None
    try:
        # Bibliotecas carregadas antes do limite: o RLIMIT_AS passa a valer para o trabalho sobre o PDF
        # (e a classificação de erros não depende de importar nada sob falta de memória). A reserva é
        # liberada no erro para sobrar memória para montar e enviar a resposta ao pai.
        _preimportar()
        reserva = bytearray(_RESERVA_BYTES)
        _limitar_memoria(limites.memoria_mb)
        resultado = _extrair(Path(caminho), limites, com_tabelas, conexao)
    except _LimiteAbaixoDoInicial as e:
        resultado = _falha("limite_excedido", str(e))
    except MemoryError:
        reserva = None
        resultado = _falha("limite_excedido", f"extração passou do limite de memória de {limites.memoria_mb} MB")
    except Exception as e:  # noqa: BLE001 — toda falha vira resultado classificado, enviado ao pai
        reserva = None
        try:
            resultado = _falha(*_classificar(e))
        except Exception as e2:  # noqa: BLE001 — sem memória até para classificar: ainda assim responde ao pai
            resultado = _falha("erro_interno", f"falha ao classificar erro da extração ({type(e2).__name__})")
    del reserva
    try:
        conexao.send_bytes(_serializar("resultado", resultado))
    finally:
        conexao.close()


# Auditoria de segurança (26/11): um exploit no parser de PDF não pode levar credenciais do processo pai.
_AMBIENTE_PERMITIDO = {"PATH", "LANG", "LC_ALL", "LC_CTYPE", "HOME", "TMPDIR", "TESSDATA_PREFIX", "OMP_THREAD_LIMIT"}


def _limpar_ambiente() -> None:
    for nome in list(os.environ):
        if nome not in _AMBIENTE_PERMITIDO:
            del os.environ[nome]


def _serializar(tipo: str, valor: Any) -> bytes:
    """Mensagem ao pai em JSON (nunca pickle: o pai não desserializa objetos vindos do filho)."""
    if isinstance(valor, dict):
        valor = dict(valor) | {
            "paginas": [
                {"n": p.n, "texto": p.texto, "tabelas": [list(map(list, t)) for t in p.tabelas]}
                for p in valor.get("paginas", ())
            ]
        }
    return json.dumps({"tipo": tipo, "valor": valor}, ensure_ascii=False).encode()


def _preimportar() -> None:
    """Só carrega os módulos (efeito colateral do import); os nomes não são usados aqui."""
    import pdfminer.pdfdocument  # noqa: F401
    import pdfplumber.utils.exceptions  # noqa: F401
    import pypdfium2  # noqa: F401
    from PIL import Image, PngImagePlugin  # noqa: F401

    import painel.classificacao.extracao.ocr  # noqa: F401


def _memoria_virtual() -> int | None:
    """VmSize do próprio processo, em bytes (None se /proc não estiver disponível)."""
    try:
        with open("/proc/self/status", encoding="ascii") as f:
            for linha in f:
                if linha.startswith("VmSize:"):
                    return int(linha.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        return None
    return None


def _limitar_memoria(memoria_mb: int) -> None:
    _, maximo = resource.getrlimit(resource.RLIMIT_AS)
    limite = memoria_mb * 1024 * 1024
    if maximo != resource.RLIM_INFINITY:
        limite = min(limite, maximo)
    atual = _memoria_virtual()
    if atual is not None and limite <= atual:
        # Abaixo disso nem a resposta ao pai caberia; falha determinística em vez de morte sem resultado.
        raise _LimiteAbaixoDoInicial(
            f"limite de memória de {memoria_mb} MB é menor que o uso inicial do extrator ({atual // 2**20} MB)"
        )
    resource.setrlimit(resource.RLIMIT_AS, (limite, maximo))


def _falha(tipo: TipoFalhaExtracao, detalhe: str, metodo: str = "pdf_texto") -> dict[str, Any]:
    return {"metodo": metodo, "paginas": (), "tipo_falha": tipo, "detalhe": detalhe, "versao_ocr": None}


def _sucesso(
    metodo: str, paginas: list[Pagina], detalhe: str | None = None, versao_ocr: str | None = None
) -> dict[str, Any]:
    return {
        "metodo": metodo,
        "paginas": tuple(paginas),
        "tipo_falha": None,
        "detalhe": detalhe,
        "versao_ocr": versao_ocr,
    }


def _cadeia(e: BaseException) -> list[BaseException]:
    """A exceção, as causas e as exceções embrulhadas em args (o pdfplumber faz `Erro(e)`)."""
    vistas: list[BaseException] = []
    pilha = [e]
    while pilha:
        atual = pilha.pop()
        if any(atual is v for v in vistas):
            continue
        vistas.append(atual)
        pilha.extend(x for x in (atual.__cause__, atual.__context__, *atual.args) if isinstance(x, BaseException))
    return vistas


def _classificar(e: Exception) -> tuple[TipoFalhaExtracao, str]:
    from pdfminer.pdfdocument import PDFEncryptionError
    from pdfminer.psexceptions import PSException
    from pdfplumber.utils.exceptions import MalformedPDFException
    from pypdfium2 import PdfiumError

    from painel.classificacao.extracao.ocr import FalhaOcr, TempoOcrExcedido

    cadeia = _cadeia(e)
    if any(isinstance(x, PDFEncryptionError) for x in cadeia):
        return "pdf_protegido", "PDF protegido por senha ou com cifra não suportada"
    if any(isinstance(x, MemoryError) for x in cadeia):
        return "limite_excedido", "extração passou do limite de memória"
    if isinstance(e, TempoOcrExcedido):
        return "limite_excedido", str(e)
    if isinstance(e, FalhaOcr):
        return "erro_interno", str(e)
    if any(isinstance(x, (PSException, MalformedPDFException, PdfiumError)) for x in cadeia):
        nomes = ", ".join(sorted({type(x).__name__ for x in cadeia}))
        return "arquivo_corrompido", f"PDF não pôde ser lido ({nomes})"
    return "erro_interno", f"erro inesperado na extração de PDF ({type(e).__name__})"


def _caracteres(texto: str) -> int:
    return sum(1 for c in texto if not c.isspace())


def _tabelas(pagina: Any) -> tuple[tuple[tuple[str | None, ...], ...], ...]:
    return tuple(tuple(tuple(linha) for linha in tabela) for tabela in pagina.extract_tables())


def _extrair(caminho: Path, limites: LimitesPdf, com_tabelas: bool, conexao: Connection) -> dict[str, Any]:
    import pdfplumber

    paginas: list[Pagina] = []
    with pdfplumber.open(caminho) as pdf:
        total = len(pdf.pages)
        if total > limites.max_paginas:
            return _falha("limite_excedido", f"PDF com {total} páginas passa do limite de {limites.max_paginas}")
        if total == 0:
            return _falha("texto_nao_extraivel", "PDF sem páginas")
        for n, pagina in enumerate(pdf.pages, start=1):
            texto = pagina.extract_text() or ""
            paginas.append(Pagina(n, texto, _tabelas(pagina) if com_tabelas else ()))
            pagina.close()

    vazias = [p.n for p in paginas if _caracteres(p.texto) < limites.min_caracteres_pagina]
    if len(vazias) / total < limites.fracao_paginas_vazias:
        return _sucesso("pdf_texto", paginas)
    if not limites.ocr_ligado:
        return _falha("texto_nao_extraivel", f"{len(vazias)} de {total} páginas sem camada de texto; OCR desligado")
    if len(vazias) > limites.ocr_max_paginas:
        return _falha(
            "limite_excedido",
            f"{len(vazias)} páginas precisariam de OCR; limite de {limites.ocr_max_paginas}",
            metodo="pdf_ocr",
        )
    return _com_ocr(caminho, paginas, vazias, limites, conexao)


def _com_ocr(
    caminho: Path, paginas: list[Pagina], vazias: list[int], limites: LimitesPdf, conexao: Connection
) -> dict[str, Any]:
    from painel.classificacao.extracao.ocr import ocr_paginas, versao_tesseract

    conexao.send_bytes(_serializar("ocr", len(vazias)))
    versao = versao_tesseract(limites)
    lidos = dict(ocr_paginas(caminho, vazias, limites))
    # Só as páginas sem texto passam por OCR; as que tinham camada de texto ficam como estavam.
    paginas = [Pagina(p.n, lidos[p.n], p.tabelas) if p.n in lidos else p for p in paginas]
    total = len(paginas)
    ainda_vazias = sum(1 for p in paginas if _caracteres(p.texto) < limites.min_caracteres_pagina)
    detalhe = f"OCR em {len(vazias)} de {total} páginas"
    if ainda_vazias / total >= limites.fracao_paginas_vazias:
        return {
            **_falha("texto_nao_extraivel", f"{detalhe}; {ainda_vazias} páginas seguem sem texto legível", "pdf_ocr"),
            "versao_ocr": versao,
        }
    return _sucesso("pdf_ocr", paginas, detalhe, versao)
