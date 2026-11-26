"""OCR de páginas de PDF: pypdfium2 renderiza, Tesseract (`por`) lê (D002-03, adendo de 25/11/2026).

O Tesseract é binário do SO (`tesseract-ocr` + `tesseract-ocr-por` na imagem Docker), chamado
por subprocesso com timeout por página e `OMP_THREAD_LIMIT=1` (uma página por vez, sem
disputar CPU com o laço `ia`; Princípio 6). Com OCR ligado e Tesseract ausente, o processo não
sobe: `verificar_ocr_disponivel` levanta `ConfiguracaoInvalida` (falhar alto, Princípio 5).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import TYPE_CHECKING

from painel.nucleo.config import ConfiguracaoInvalida

if TYPE_CHECKING:
    from painel.classificacao.extracao.pdf import LimitesPdf

IDIOMA = "por"
_TIMEOUT_CONSULTA_S = 15


class FalhaOcr(RuntimeError):
    """Tesseract falhou numa página (código de saída ou binário ausente)."""


class TempoOcrExcedido(RuntimeError):
    """Tesseract passou do tempo de uma página."""


def _ambiente() -> dict[str, str]:
    return {**os.environ, "OMP_THREAD_LIMIT": "1"}


def _executar(argumentos: list[str], timeout_s: float) -> subprocess.CompletedProcess[bytes]:
    # Lista de argumentos sem shell; o binário vem da configuração (LimitesPdf.tesseract).
    return subprocess.run(  # noqa: S603
        argumentos, capture_output=True, timeout=timeout_s, env=_ambiente(), check=False
    )


def verificar_ocr_disponivel(limites: LimitesPdf) -> None:
    """Confere, na subida do processo, que o Tesseract existe e tem o idioma `por`.

    OCR desligado: não verifica nada. Qualquer problema → `ConfiguracaoInvalida`.
    """
    if not limites.ocr_ligado:
        return
    binario = shutil.which(limites.tesseract)
    if binario is None:
        raise ConfiguracaoInvalida(
            f"OCR ligado, mas o Tesseract não foi encontrado ({limites.tesseract!r}); "
            "instale tesseract-ocr e tesseract-ocr-por ou desligue o OCR"
        )
    try:
        r = _executar([binario, "--list-langs"], _TIMEOUT_CONSULTA_S)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise ConfiguracaoInvalida(f"OCR ligado, mas o Tesseract não respondeu: {type(e).__name__}") from e
    # Versões antigas listam os idiomas em stderr.
    saida = (r.stdout + b"\n" + r.stderr).decode("utf-8", errors="replace")
    idiomas = {linha.strip() for linha in saida.splitlines()}
    if r.returncode != 0 or IDIOMA not in idiomas:
        raise ConfiguracaoInvalida(
            f"OCR ligado, mas o Tesseract não tem o idioma {IDIOMA!r} (instale tesseract-ocr-por)"
        )


def versao_tesseract(limites: LimitesPdf) -> str:
    """Primeira linha de `tesseract --version` (ex.: "tesseract 5.3.0"); "tesseract ?" se não der."""
    try:
        r = _executar([limites.tesseract, "--version"], _TIMEOUT_CONSULTA_S)
    except (OSError, subprocess.TimeoutExpired):
        return "tesseract ?"
    saida = (r.stdout or r.stderr).decode("utf-8", errors="replace").strip()
    primeira = saida.splitlines()[0].strip() if saida else ""
    return primeira if primeira.lower().startswith("tesseract") else "tesseract ?"


def ocr_paginas(caminho: Path, numeros: Iterable[int], limites: LimitesPdf) -> Iterator[tuple[int, str]]:
    """Renderiza cada página (numerada a partir de 1) e devolve `(n, texto)` lido pelo Tesseract.

    Levanta `TempoOcrExcedido` ou `FalhaOcr`; as mensagens não contêm texto do documento.
    """
    import pypdfium2 as pdfium

    escala = limites.ocr_dpi / 72
    documento = pdfium.PdfDocument(str(caminho))
    try:
        with tempfile.TemporaryDirectory(prefix="painel-ocr-") as pasta:
            imagem = Path(pasta) / "pagina.png"
            for n in numeros:
                pagina = documento[n - 1]
                try:
                    bitmap = pagina.render(scale=escala, grayscale=True)
                    bitmap.to_pil().save(imagem)
                    bitmap.close()
                finally:
                    pagina.close()
                yield n, _ler_imagem(imagem, n, limites)
    finally:
        documento.close()


def _ler_imagem(imagem: Path, n: int, limites: LimitesPdf) -> str:
    try:
        r = _executar([limites.tesseract, str(imagem), "stdout", "-l", IDIOMA], limites.ocr_timeout_pagina_s)
    except subprocess.TimeoutExpired as e:
        raise TempoOcrExcedido(f"OCR da página {n} passou de {limites.ocr_timeout_pagina_s:g} s") from e
    except OSError as e:
        raise FalhaOcr(f"Tesseract não pôde ser executado na página {n}: {type(e).__name__}") from e
    if r.returncode != 0:
        raise FalhaOcr(f"Tesseract terminou com código {r.returncode} na página {n}")
    return r.stdout.decode("utf-8", errors="replace")
