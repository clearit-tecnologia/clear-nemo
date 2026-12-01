"""`PAINEL_OCR`: OCR desligável só em dev/demo; os limites montados pelo CLI chegam às tarefas."""

import pytest

from painel import cli
from painel.classificacao.extracao.ocr import verificar_ocr_disponivel
from painel.nucleo.config import ConfiguracaoInvalida


def test_padrao_e_ocr_ligado(monkeypatch):
    monkeypatch.delenv("PAINEL_OCR", raising=False)
    assert cli._limites_pdf("producao").ocr_ligado is True


@pytest.mark.parametrize("ambiente", ["dev", "demo"])
def test_desligado_em_dev_e_demo(monkeypatch, ambiente):
    monkeypatch.setenv("PAINEL_OCR", "desligado")
    limites = cli._limites_pdf(ambiente)
    assert limites.ocr_ligado is False
    verificar_ocr_disponivel(limites)  # não procura o Tesseract (a VM não tem)


@pytest.mark.parametrize("ambiente", ["homologacao", "producao"])
def test_desligado_recusado_fora_de_dev_e_demo(monkeypatch, ambiente):
    monkeypatch.setenv("PAINEL_OCR", "desligado")
    with pytest.raises(ConfiguracaoInvalida, match="PAINEL_OCR"):
        cli._limites_pdf(ambiente)


def test_valor_desconhecido_falha_alto(monkeypatch):
    monkeypatch.setenv("PAINEL_OCR", "talvez")
    with pytest.raises(ConfiguracaoInvalida, match="PAINEL_OCR"):
        cli._limites_pdf("dev")
