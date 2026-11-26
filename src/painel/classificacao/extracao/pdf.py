"""Extração de texto de PDF em subprocesso com limites (ADR-21) e OCR em português (D002-03).

`extrair_pdf` recebe o caminho do original (armazenamento endereçado por conteúdo) e roda o
pdfplumber num processo `spawn` com limite de memória (`RLIMIT_AS`), de páginas e de tempo. Um
PDF malformado ou gigante não trava a fila `geral`: estourou, o filho é encerrado (SIGTERM e
depois SIGKILL, no grupo de processos, para levar junto um Tesseract em andamento) e o resultado
é `limite_excedido`.

PDF sem camada de texto (fração de páginas "vazias" ≥ `fracao_paginas_vazias`) passa por OCR
nas páginas vazias, até `ocr_max_paginas`; o resultado sai com `metodo = "pdf_ocr"`. Se nem o OCR
produzir texto, a falha é `texto_nao_extraivel` (Princípio 5). Este módulo não acessa banco nem
publica eventos: quem persiste e alerta é o chamador.
"""

from __future__ import annotations

import json
import logging
import multiprocessing
import os
import signal
import time
from dataclasses import dataclass
from importlib.metadata import version
from multiprocessing.process import BaseProcess
from pathlib import Path
from typing import Any

from painel.classificacao.extracao import _pdf_filho
from painel.classificacao.extracao.ocr import verificar_ocr_disponivel
from painel.classificacao.extracao.tipos import Pagina, ResultadoExtracao, TipoFalhaExtracao

__all__ = ["EXTRATOR_VERSAO", "LimitesPdf", "extrair_pdf", "verificar_ocr_disponivel"]

log = logging.getLogger(__name__)

# Muda quando a lógica desta extração mudar (o texto guardado aponta a versão que o produziu).
EXTRATOR_VERSAO = f"painel-pdf 1; pdfplumber {version('pdfplumber')}"
_VERSAO_OCR = f"pypdfium2 {version('pypdfium2')}"
_ESPERA_SINAL_S = 2.0


@dataclass(frozen=True)
class LimitesPdf:
    max_paginas: int = 500
    timeout_s: float = 120
    memoria_mb: int = 1024
    min_caracteres_pagina: int = 20
    fracao_paginas_vazias: float = 0.8
    ocr_ligado: bool = True
    ocr_max_paginas: int = 50
    ocr_timeout_pagina_s: float = 60
    ocr_dpi: int = 300
    tesseract: str = "tesseract"

    def __post_init__(self) -> None:
        positivos = ("max_paginas", "timeout_s", "memoria_mb", "ocr_max_paginas", "ocr_timeout_pagina_s", "ocr_dpi")
        for nome in positivos:
            if getattr(self, nome) <= 0:
                raise ValueError(f"LimitesPdf.{nome} precisa ser positivo")
        if self.min_caracteres_pagina < 0:
            raise ValueError("LimitesPdf.min_caracteres_pagina não pode ser negativo")
        if not 0 < self.fracao_paginas_vazias <= 1:
            raise ValueError("LimitesPdf.fracao_paginas_vazias precisa estar em (0, 1]")
        if not self.tesseract:
            raise ValueError("LimitesPdf.tesseract não pode ser vazio")


def extrair_pdf(caminho: Path, limites: LimitesPdf, *, com_tabelas: bool = False) -> ResultadoExtracao:
    """Extrai o texto (e, se pedido, as tabelas) de cada página. Nunca levanta por causa do PDF."""
    caminho = Path(caminho)
    inicio = time.monotonic()
    if not caminho.is_file():
        resultado = _falha("erro_interno", "arquivo do PDF não encontrado")
    else:
        resultado = _no_subprocesso(caminho, limites, com_tabelas, inicio)
    extra = {
        "arquivo": caminho.name,
        "metodo": resultado.metodo,
        "paginas": len(resultado.paginas),
        "tipo_falha": resultado.tipo_falha,
        "detalhe": resultado.detalhe,
        "duracao_s": round(time.monotonic() - inicio, 3),
    }
    if resultado.tipo_falha:
        log.warning("extração de PDF falhou", extra=extra)
    else:
        log.info("extração de PDF concluída", extra=extra)
    return resultado


def _falha(tipo: TipoFalhaExtracao, detalhe: str) -> ResultadoExtracao:
    return ResultadoExtracao(
        metodo="pdf_texto", extrator_versao=EXTRATOR_VERSAO, paginas=(), tipo_falha=tipo, detalhe=detalhe
    )


_MAX_RESPOSTA_BYTES = 256 * 1024 * 1024


def _no_subprocesso(caminho: Path, limites: LimitesPdf, com_tabelas: bool, inicio: float) -> ResultadoExtracao:
    contexto = multiprocessing.get_context("spawn")
    receptor, emissor = contexto.Pipe(duplex=False)
    processo = contexto.Process(
        target=_pdf_filho.executar,
        args=(str(caminho), limites, com_tabelas, emissor),
        name="painel-extracao-pdf",
        daemon=True,
    )
    prazo = inicio + limites.timeout_s
    concluido = False
    try:
        processo.start()
        emissor.close()  # sem cópia no pai: se o filho morrer, recv() vê EOF em vez de esperar para sempre
        # Lê antes de qualquer join: um resultado grande enche o pipe e o filho só termina depois de enviado.
        while True:
            restante = prazo - time.monotonic()
            if restante <= 0 or not receptor.poll(restante):
                return _falha("limite_excedido", f"extração passou do tempo limite ({time.monotonic() - inicio:.0f} s)")
            try:
                mensagem = json.loads(receptor.recv_bytes(maxlength=_MAX_RESPOSTA_BYTES))
                tipo, valor = mensagem["tipo"], mensagem["valor"]
            except OSError:  # resposta acima do limite
                return _falha("limite_excedido", "resposta do subprocesso de extração grande demais")
            except (ValueError, KeyError):
                return _falha("erro_interno", "resposta do subprocesso de extração ilegível")
            except EOFError:
                processo.join(_ESPERA_SINAL_S)
                codigo = processo.exitcode
                return _falha("erro_interno", f"subprocesso de extração terminou sem resultado (código {codigo})")
            if tipo == "ocr":
                # OCR tem limite próprio por página; o prazo total passa a contar a partir daqui.
                prazo = time.monotonic() + limites.timeout_s + valor * limites.ocr_timeout_pagina_s
                continue
            concluido = True
            return _montar(valor)
    finally:
        emissor.close()
        receptor.close()
        _encerrar(processo, concluido)


def _montar(dados: dict[str, Any]) -> ResultadoExtracao:
    versao = EXTRATOR_VERSAO
    if dados["metodo"] == "pdf_ocr":
        versao = f"{versao}; {_VERSAO_OCR}; {dados['versao_ocr'] or 'tesseract ?'}"
    return ResultadoExtracao(
        metodo=dados["metodo"],
        extrator_versao=versao,
        paginas=tuple(
            Pagina(p["n"], p["texto"], tuple(tuple(tuple(linha) for linha in t) for t in p["tabelas"]))
            for p in dados["paginas"]
        ),
        tipo_falha=dados["tipo_falha"],
        detalhe=dados["detalhe"],
    )


def _sinalizar(processo: BaseProcess, sinal: signal.Signals) -> None:
    """Sinal ao grupo do filho (inclui o Tesseract); se o grupo ainda não existe, só ao filho."""
    if processo.pid is None:
        return
    try:
        os.killpg(processo.pid, sinal)
    except ProcessLookupError:
        if processo.is_alive() and sinal == signal.SIGKILL:
            processo.kill()
        elif processo.is_alive():
            processo.terminate()


def _encerrar(processo: BaseProcess, concluido: bool) -> None:
    if processo.pid is None:  # não chegou a iniciar
        return
    if concluido:
        processo.join(_ESPERA_SINAL_S)
    if processo.is_alive() or not concluido:
        _sinalizar(processo, signal.SIGTERM)
        processo.join(_ESPERA_SINAL_S)
        _sinalizar(processo, signal.SIGKILL)
        processo.join(_ESPERA_SINAL_S)
    if processo.is_alive():
        log.error("subprocesso de extração de PDF não terminou", extra={"pid": processo.pid})
    else:
        processo.close()
