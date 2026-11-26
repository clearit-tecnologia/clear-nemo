"""Gerador de PDFs fictícios para os testes de extração (reportlab, só dev; plano 002 §9).

Cada função grava o PDF em `destino` (normalmente dentro de `tmp_path`) e devolve o caminho.
Nenhum PDF binário é versionado: os casos ficam descritos aqui.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.pdfencrypt import StandardEncryption
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle

SENHA_USUARIO = "senha-de-teste"
_MARGEM = 72


def _escrever_linhas(c: canvas.Canvas, texto: str) -> None:
    y = A4[1] - _MARGEM
    for linha in texto.splitlines():
        c.drawString(_MARGEM, y, linha)
        y -= 16


def pdf_texto(destino: Path, paginas: list[str]) -> Path:
    """PDF com camada de texto: uma página por elemento de `paginas`."""
    c = canvas.Canvas(str(destino), pagesize=A4)
    for texto in paginas:
        _escrever_linhas(c, texto)
        c.showPage()
    c.save()
    return destino


def pdf_tabela(destino: Path, linhas: list[list[str]]) -> Path:
    """PDF de uma página com tabela de grade (bordas desenhadas, detectáveis pelo pdfplumber)."""
    doc = SimpleDocTemplate(str(destino), pagesize=A4)
    tabela = Table(linhas)
    tabela.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.8, colors.black)]))
    doc.build([tabela])
    return destino


def _imagem_do_texto(texto: str) -> Image.Image:
    fonte = ImageFont.load_default(size=36)
    imagem = Image.new("L", (2000, 400), color=255)
    ImageDraw.Draw(imagem).multiline_text((40, 40), texto, fill=0, font=fonte, spacing=12)
    return imagem


def _pagina_imagem(c: canvas.Canvas, texto: str) -> None:
    imagem = _imagem_do_texto(texto)
    largura = A4[0] - 2 * _MARGEM
    altura = largura * imagem.height / imagem.width
    c.drawImage(ImageReader(imagem), _MARGEM, A4[1] - _MARGEM - altura, width=largura, height=altura)


def pdf_imagem(destino: Path, paginas: list[str]) -> Path:
    """PDF "digitalizado": cada página só tem uma imagem do texto, sem camada de texto."""
    c = canvas.Canvas(str(destino), pagesize=A4)
    for texto in paginas:
        _pagina_imagem(c, texto)
        c.showPage()
    c.save()
    return destino


def pdf_misto(destino: Path, paginas: list[tuple[str, str]]) -> Path:
    """PDF com páginas de texto e de imagem; cada item é ("texto" | "imagem", conteúdo)."""
    c = canvas.Canvas(str(destino), pagesize=A4)
    for tipo, texto in paginas:
        if tipo == "imagem":
            _pagina_imagem(c, texto)
        else:
            _escrever_linhas(c, texto)
        c.showPage()
    c.save()
    return destino


def pdf_protegido(destino: Path, texto: str = "Documento protegido por senha de abertura.") -> Path:
    """PDF cifrado com senha de usuário (não abre sem a senha)."""
    cifra = StandardEncryption(SENHA_USUARIO, ownerPassword="dono-" + SENHA_USUARIO, strength=128)
    c = canvas.Canvas(str(destino), pagesize=A4, encrypt=cifra)
    _escrever_linhas(c, texto)
    c.showPage()
    c.save()
    return destino


def pdf_corrompido(destino: Path) -> Path:
    """Arquivo com cabeçalho de PDF e conteúdo sem estrutura (sem objetos, xref nem /Root)."""
    destino.write_bytes(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\nisto nao e um PDF de verdade\n" + bytes(range(256)) * 8)
    return destino
