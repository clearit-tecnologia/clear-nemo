"""Extração de PDF em subprocesso com limites e OCR (002-T10; ADR-21, D002-03, CA002-13, CA002-18).

O Tesseract real não existe na VM de desenvolvimento: os testes de OCR usam um "tesseract" falso
(script em tmp_path). O teste com o binário real só roda onde ele está instalado (imagem Docker).
"""

from __future__ import annotations

import shutil
import stat
import time
from pathlib import Path

import pytest

from painel.classificacao.extracao.pdf import EXTRATOR_VERSAO, LimitesPdf, extrair_pdf, verificar_ocr_disponivel
from painel.nucleo.config import ConfiguracaoInvalida
from tests.fixtures.pdf import gerador

FRASE_VIGENCIA = "Esta Resolução entra em vigor em 1º de janeiro de 2027"
TEXTO_OCR_FALSO = "Texto lido pelo OCR falso: " + FRASE_VIGENCIA


def _tesseract_falso(pasta: Path, *, texto: str = TEXTO_OCR_FALSO, espera_s: float = 0, idiomas: str = "por") -> str:
    """Script executável que imita a interface do Tesseract usada pelo módulo."""
    script = pasta / "tesseract-falso"
    script.write_text(
        "#!/bin/sh\n"
        'if [ "$1" = "--version" ]; then echo "tesseract 9.9.9-falso"; exit 0; fi\n'
        'if [ "$1" = "--list-langs" ]; then\n'
        f"  printf 'List of available languages (2):\\n{idiomas}\\neng\\n'; exit 0\n"
        "fi\n"
        # `exec`: o sleep substitui o shell, e o timeout do OCR encerra o próprio processo (como o Tesseract real).
        f'if [ "{espera_s}" != "0" ]; then exec sleep {espera_s}; fi\n'
        # Registra a chamada (imagem, saída, idioma e limite de threads) para conferência.
        'echo "$@ OMP=$OMP_THREAD_LIMIT" >> "$(dirname "$0")/chamadas.log"\n'
        f"printf '%s\\n' '{texto}'\n",
        encoding="utf-8",
    )
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    return str(script)


def _chamadas(pasta: Path) -> list[str]:
    log = pasta / "chamadas.log"
    return log.read_text(encoding="utf-8").splitlines() if log.exists() else []


SEM_OCR = LimitesPdf(ocr_ligado=False)


# --- texto ---------------------------------------------------------------------------------------


def test_pdf_de_texto_multipagina_sai_com_paginas_numeradas(tmp_path):
    textos = [f"Nota Técnica 2026.00{i} — página {i} com texto suficiente para contar" for i in (1, 2, 3)]
    r = extrair_pdf(gerador.pdf_texto(tmp_path / "nt.pdf", textos), SEM_OCR)

    assert r.ok and r.tipo_falha is None and r.detalhe is None
    assert r.metodo == "pdf_texto"
    assert r.extrator_versao == EXTRATOR_VERSAO and "pdfplumber" in EXTRATOR_VERSAO
    assert [p.n for p in r.paginas] == [1, 2, 3]
    assert [p.texto for p in r.paginas] == textos
    assert all(p.tabelas == () for p in r.paginas)
    assert r.texto == "\f".join(textos)


def test_tabela_extraida_so_com_tabelas_ligado(tmp_path):
    linhas = [["Campo", "Tipo", "Tamanho"], ["vIBS", "N", "13v2"], ["vCBS", "N", "13v2"]]
    pdf = gerador.pdf_tabela(tmp_path / "tabela.pdf", linhas)

    com = extrair_pdf(pdf, SEM_OCR, com_tabelas=True)
    sem = extrair_pdf(pdf, SEM_OCR)

    assert com.ok and com.paginas[0].tabelas == (tuple(tuple(linha) for linha in linhas),)
    assert sem.ok and sem.paginas[0].tabelas == ()
    assert "vIBS" in sem.paginas[0].texto


# --- falhas --------------------------------------------------------------------------------------


def test_pdf_so_imagem_sem_ocr_e_texto_nao_extraivel(tmp_path):
    """CA002-13 com OCR desligado: falha explícita, nunca item vazio."""
    r = extrair_pdf(gerador.pdf_imagem(tmp_path / "digitalizado.pdf", [FRASE_VIGENCIA]), SEM_OCR)

    assert r.tipo_falha == "texto_nao_extraivel" and not r.ok
    assert r.paginas == ()
    assert "OCR desligado" in r.detalhe


def test_pdf_protegido(tmp_path):
    r = extrair_pdf(gerador.pdf_protegido(tmp_path / "protegido.pdf", "Conteúdo sigiloso da norma"), SEM_OCR)

    assert r.tipo_falha == "pdf_protegido" and r.paginas == ()
    assert "sigiloso" not in r.detalhe


def test_pdf_corrompido(tmp_path):
    r = extrair_pdf(gerador.pdf_corrompido(tmp_path / "corrompido.pdf"), SEM_OCR)

    assert r.tipo_falha == "arquivo_corrompido" and r.paginas == ()
    assert "isto nao e" not in r.detalhe


def test_arquivo_inexistente_e_erro_interno(tmp_path):
    r = extrair_pdf(tmp_path / "nao-existe.pdf", SEM_OCR)

    assert r.tipo_falha == "erro_interno"


def test_limite_de_paginas(tmp_path):
    pdf = gerador.pdf_texto(tmp_path / "grande.pdf", [f"Página {i} com texto suficiente para contar" for i in range(6)])

    r = extrair_pdf(pdf, LimitesPdf(max_paginas=5, ocr_ligado=False))

    assert r.tipo_falha == "limite_excedido"
    assert "6 páginas" in r.detalhe and "5" in r.detalhe


def test_timeout_do_subprocesso_nao_trava(tmp_path):
    """PDF gigante não trava a fila `geral`: o filho é encerrado e o resultado é limite_excedido."""
    pdf = gerador.pdf_texto(tmp_path / "lento.pdf", ["Texto suficiente para a página contar"] * 300)
    inicio = time.monotonic()

    r = extrair_pdf(pdf, LimitesPdf(timeout_s=0.2, ocr_ligado=False))

    assert r.tipo_falha == "limite_excedido"
    assert "tempo limite" in r.detalhe
    assert time.monotonic() - inicio < 10


def test_limite_de_memoria_abaixo_do_uso_inicial_falha_sem_derrubar_o_filho(tmp_path):
    pdf = gerador.pdf_texto(tmp_path / "nt.pdf", ["Texto suficiente para a página contar"])

    r = extrair_pdf(pdf, LimitesPdf(memoria_mb=5, ocr_ligado=False))

    assert r.tipo_falha == "limite_excedido" and r.paginas == ()
    assert "limite de memória de 5 MB" in r.detalhe


def test_limites_invalidos_sao_recusados():
    with pytest.raises(ValueError, match="timeout_s"):
        LimitesPdf(timeout_s=0)
    with pytest.raises(ValueError, match="fracao_paginas_vazias"):
        LimitesPdf(fracao_paginas_vazias=1.5)


# --- OCR -----------------------------------------------------------------------------------------


def test_pdf_so_imagem_passa_por_ocr(tmp_path):
    """CA002-18: o texto vem do OCR, com metodo = pdf_ocr."""
    tesseract = _tesseract_falso(tmp_path)
    pdf = gerador.pdf_imagem(tmp_path / "digitalizado.pdf", [FRASE_VIGENCIA, FRASE_VIGENCIA])

    r = extrair_pdf(pdf, LimitesPdf(tesseract=tesseract, ocr_dpi=72))

    assert r.ok and r.metodo == "pdf_ocr"
    assert [p.n for p in r.paginas] == [1, 2]
    assert all(FRASE_VIGENCIA in p.texto for p in r.paginas)
    assert r.detalhe == "OCR em 2 de 2 páginas"
    assert "pypdfium2" in r.extrator_versao and "tesseract 9.9.9-falso" in r.extrator_versao
    chamadas = _chamadas(tmp_path)
    assert len(chamadas) == 2
    assert all(" stdout -l por OMP=1" in c and c.split()[0].endswith(".png") for c in chamadas)


def test_pdf_misto_faz_ocr_so_nas_paginas_vazias(tmp_path):
    tesseract = _tesseract_falso(tmp_path)
    texto = "Página com camada de texto suficiente para contar"
    pdf = gerador.pdf_misto(
        tmp_path / "misto.pdf",
        [
            ("texto", texto),
            ("imagem", FRASE_VIGENCIA),
            ("imagem", FRASE_VIGENCIA),
            ("imagem", FRASE_VIGENCIA),
            ("imagem", FRASE_VIGENCIA),
        ],
    )

    r = extrair_pdf(pdf, LimitesPdf(tesseract=tesseract, ocr_dpi=72))

    assert r.ok and r.metodo == "pdf_ocr"
    assert r.detalhe == "OCR em 4 de 5 páginas"
    assert r.paginas[0].texto == texto
    assert all(TEXTO_OCR_FALSO in p.texto for p in r.paginas[1:])
    assert len(_chamadas(tmp_path)) == 4


def test_pdf_com_poucas_paginas_vazias_nao_aciona_ocr(tmp_path):
    tesseract = _tesseract_falso(tmp_path)
    texto = "Página com camada de texto suficiente para contar"
    pdf = gerador.pdf_misto(tmp_path / "quase.pdf", [("texto", texto), ("texto", texto), ("imagem", FRASE_VIGENCIA)])

    r = extrair_pdf(pdf, LimitesPdf(tesseract=tesseract, ocr_dpi=72))

    assert r.ok and r.metodo == "pdf_texto"
    assert r.paginas[2].texto == ""
    assert _chamadas(tmp_path) == []


def test_ocr_sem_texto_legivel_e_texto_nao_extraivel(tmp_path):
    """CA002-13 com OCR ligado: o OCR é tentado e, sem texto, a falha é texto_nao_extraivel."""
    tesseract = _tesseract_falso(tmp_path, texto="")
    pdf = gerador.pdf_imagem(tmp_path / "ilegivel.pdf", [FRASE_VIGENCIA])

    r = extrair_pdf(pdf, LimitesPdf(tesseract=tesseract, ocr_dpi=72))

    assert r.tipo_falha == "texto_nao_extraivel" and r.metodo == "pdf_ocr"
    assert r.paginas == ()
    assert "OCR em 1 de 1 páginas" in r.detalhe
    assert len(_chamadas(tmp_path)) == 1


def test_ocr_acima_do_limite_de_paginas(tmp_path):
    tesseract = _tesseract_falso(tmp_path)
    pdf = gerador.pdf_imagem(tmp_path / "longo.pdf", [FRASE_VIGENCIA] * 3)

    r = extrair_pdf(pdf, LimitesPdf(tesseract=tesseract, ocr_max_paginas=2, ocr_dpi=72))

    assert r.tipo_falha == "limite_excedido"
    assert "3 páginas precisariam de OCR" in r.detalhe
    assert _chamadas(tmp_path) == []


def test_ocr_lento_por_pagina_e_limite_excedido(tmp_path):
    tesseract = _tesseract_falso(tmp_path, espera_s=30)
    pdf = gerador.pdf_imagem(tmp_path / "lento.pdf", [FRASE_VIGENCIA])
    inicio = time.monotonic()

    r = extrair_pdf(pdf, LimitesPdf(tesseract=tesseract, ocr_timeout_pagina_s=0.5, ocr_dpi=72))

    assert r.tipo_falha == "limite_excedido"
    assert "página 1" in r.detalhe
    assert time.monotonic() - inicio < 15


def test_ocr_com_tesseract_quebrado_e_erro_interno(tmp_path):
    quebrado = tmp_path / "tesseract-quebrado"
    quebrado.write_text("#!/bin/sh\nexit 3\n", encoding="utf-8")
    quebrado.chmod(0o755)
    pdf = gerador.pdf_imagem(tmp_path / "digitalizado.pdf", [FRASE_VIGENCIA])

    r = extrair_pdf(pdf, LimitesPdf(tesseract=str(quebrado), ocr_dpi=72))

    assert r.tipo_falha == "erro_interno"
    assert "código 3" in r.detalhe


# --- verificação do OCR na subida ----------------------------------------------------------------


def test_verificar_ocr_com_binario_inexistente(tmp_path):
    with pytest.raises(ConfiguracaoInvalida, match="Tesseract não foi encontrado"):
        verificar_ocr_disponivel(LimitesPdf(tesseract=str(tmp_path / "nao-existe")))


def test_verificar_ocr_sem_idioma_por(tmp_path):
    with pytest.raises(ConfiguracaoInvalida, match="idioma 'por'"):
        verificar_ocr_disponivel(LimitesPdf(tesseract=_tesseract_falso(tmp_path, idiomas="eng")))


def test_verificar_ocr_disponivel_e_ocr_desligado(tmp_path):
    verificar_ocr_disponivel(LimitesPdf(tesseract=_tesseract_falso(tmp_path)))
    verificar_ocr_disponivel(LimitesPdf(ocr_ligado=False, tesseract=str(tmp_path / "nao-existe")))


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="Tesseract não instalado (vem na imagem Docker)")
def test_ocr_com_tesseract_real(tmp_path):
    limites = LimitesPdf()
    verificar_ocr_disponivel(limites)
    pdf = gerador.pdf_imagem(tmp_path / "digitalizado.pdf", [FRASE_VIGENCIA])

    r = extrair_pdf(pdf, limites)

    assert r.ok and r.metodo == "pdf_ocr"
    texto = " ".join(r.paginas[0].texto.split())
    assert "entra em vigor" in texto and "2027" in texto
