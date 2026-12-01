"""Evidências das ações (spec 006 §5.4; RN24; D006-05, D006-11).

- Arquivo: PDF, PNG, JPG, DOCX, XLSX, CSV, TXT, EML ou MSG, até 25 MB (PRESUMIDO(fis-d006-05), guarda de 5 anos).
  O tipo é conferido pela extensão **e** pela assinatura do conteúdo; o tipo MIME gravado vem da extensão (nunca
  do navegador). Gravado uma vez em `nucleo.arquivo` (SHA-256, somente leitura) pelo `Armazenamento`.
  PRESUMIDO(ti-antivirus): sem antivírus na demo; cada arquivo fica com `antivirus = sem_verificacao` e a tela avisa.
- Link: só `https://`, guardado sem cópia da página (`link_sem_copia`); nunca conclui a ação do jurídico (D006-11).
"""

from __future__ import annotations

import io
import logging
import re
import zipfile
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

import psycopg

from painel.nucleo import auditoria
from painel.nucleo.arquivos import Armazenamento
from painel.referencia.acesso import TextoLivreRecusado, exigir_administradora, exigir_texto_livre_seguro
from painel.revisao import TERMINAIS, Autor, Conflito, ErroValidacao, NaoEncontrado, config

log = logging.getLogger(__name__)

MIME = {
    "pdf": "application/pdf",
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "csv": "text/csv",
    "txt": "text/plain",
    "eml": "message/rfc822",
    "msg": "application/vnd.ms-outlook",
}
_OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_NOME_PROIBIDO = re.compile(r"[\x00-\x1f\x7f/\\]")
_CABECALHO_EML = re.compile(rb"^[A-Za-z][A-Za-z0-9-]*:[ \t]")


@dataclass(frozen=True)
class ArquivoRecebido:
    nome: str
    conteudo: bytes


def nome_seguro(nome: str | None) -> str:
    """Só o nome-base, sem caminho nem caracteres de controle, com até 200 caracteres."""
    base = (nome or "").replace("\\", "/").rsplit("/", 1)[-1].strip()
    base = _NOME_PROIBIDO.sub("_", base)
    if not base or base in (".", ".."):
        raise ErroValidacao("O arquivo precisa ter nome.")
    return base[-200:]


def extensao(nome: str) -> str:
    return nome.rsplit(".", 1)[-1].casefold() if "." in nome else ""


def _texto(conteudo: bytes) -> bool:
    amostra = conteudo[:65536]
    if b"\x00" in amostra:
        return False
    try:
        amostra.decode("utf-8")
        return True
    except UnicodeDecodeError as erro:
        if erro.start >= len(amostra) - 4:  # multibyte cortado no fim da amostra
            return True
    try:
        amostra.decode("cp1252")
        return True
    except UnicodeDecodeError:
        return False


def _zip_com(conteudo: bytes, prefixo: str) -> bool:
    if not conteudo.startswith(b"PK\x03\x04"):
        return False
    try:
        with zipfile.ZipFile(io.BytesIO(conteudo)) as z:  # só a lista de nomes; nada é extraído
            nomes = z.namelist()
    except zipfile.BadZipFile:
        return False
    return "[Content_Types].xml" in nomes and any(n.startswith(prefixo) for n in nomes)


def assinatura_confere(ext: str, conteudo: bytes) -> bool:
    if ext == "pdf":
        return conteudo.startswith(b"%PDF-")
    if ext == "png":
        return conteudo.startswith(b"\x89PNG\r\n\x1a\n")
    if ext in ("jpg", "jpeg"):
        return conteudo.startswith(b"\xff\xd8\xff")
    if ext == "docx":
        return _zip_com(conteudo, "word/")
    if ext == "xlsx":
        return _zip_com(conteudo, "xl/")
    if ext == "msg":
        return conteudo.startswith(_OLE)
    if ext in ("csv", "txt"):
        return _texto(conteudo)
    if ext == "eml":
        primeira = conteudo.lstrip()[:1000]
        return _texto(conteudo) and bool(_CABECALHO_EML.match(primeira))
    return False


def validar_arquivo(arquivo: ArquivoRecebido) -> tuple[str, str]:
    """Devolve (nome seguro, tipo MIME). Recusa extensão fora da lista, vazio, grande demais ou assinatura errada."""
    cfg = config().evidencia
    nome = nome_seguro(arquivo.nome)
    ext = extensao(nome)
    if ext not in cfg.extensoes or ext not in MIME:
        aceitos = ", ".join(x.upper() for x in cfg.extensoes)
        raise ErroValidacao(f"Tipo de arquivo não aceito. Tipos aceitos: {aceitos}.")
    if not arquivo.conteudo:
        raise ErroValidacao("O arquivo está vazio.")
    if len(arquivo.conteudo) > cfg.max_bytes:
        raise ErroValidacao(f"O arquivo passa de {cfg.max_mb} MB.")
    if not assinatura_confere(ext, arquivo.conteudo):
        raise ErroValidacao(f"O conteúdo do arquivo não corresponde a um {ext.upper()}.")
    return nome, MIME[ext]


def validar_url(url: str | None) -> str:
    valor = (url or "").strip()
    partes = urlsplit(valor)
    if partes.scheme != "https" or not partes.hostname or len(valor) > 2000 or any(c.isspace() for c in valor):
        raise ErroValidacao("Informe um link que comece com https:// (até 2000 caracteres, sem espaços).")
    if partes.username or partes.password:
        raise ErroValidacao("O link não pode conter usuário ou senha.")
    return valor


def _descricao(valor: str | None) -> str:
    texto = (valor or "").strip()
    if not texto:
        raise ErroValidacao("Descreva o que a evidência comprova.")
    if len(texto) > 1000:
        raise ErroValidacao("A descrição da evidência tem no máximo 1000 caracteres.")
    return texto


def gravar_evidencia(
    con: psycopg.Connection,
    *,
    acao_id: str,
    tipo: str,
    descricao: str | None,
    autor: Autor,
    agora: datetime,
    armazenamento: Armazenamento | None = None,
    arquivo: ArquivoRecebido | None = None,
    url: str | None = None,
) -> str:
    """Grava a evidência (na transação de quem chamou). Devolve o id."""
    texto = _descricao(descricao)
    a = con.execute("SELECT status, item_id FROM revisao.acao_vigente WHERE id = %s", (acao_id,)).fetchone()
    if a is None:
        raise NaoEncontrado("Ação não encontrada.")
    if a["status"] in TERMINAIS:
        raise Conflito("Ação encerrada não aceita evidência nova.")
    depois: dict[str, Any]
    if tipo == "arquivo":
        if arquivo is None:
            raise ErroValidacao("Escolha o arquivo da evidência.")
        nome, mime = validar_arquivo(arquivo)
        if armazenamento is None:
            raise RuntimeError("armazenamento de arquivos não configurado")
        sha = armazenamento.salvar(con, arquivo.conteudo, tipo_mime=mime, nome_original=nome)
        linha = con.execute(
            """INSERT INTO revisao.evidencia (acao_id, tipo, arquivo_sha256, nome_original, tipo_mime, tamanho,
                 antivirus, descricao, autor, autor_id, anexada_em)
               VALUES (%s, 'arquivo', %s, %s, %s, %s, 'sem_verificacao', %s, %s, %s, %s) RETURNING id""",
            (acao_id, sha, nome, mime, len(arquivo.conteudo), texto, autor.ator, autor.ator_id, agora),
        ).fetchone()
        depois = {"tipo": "arquivo", "sha256": sha, "tamanho": len(arquivo.conteudo), "tipo_mime": mime}
    elif tipo == "link":
        valor = validar_url(url)
        linha = con.execute(
            """INSERT INTO revisao.evidencia (acao_id, tipo, url, copia, descricao, autor, autor_id, anexada_em)
               VALUES (%s, 'link', %s, 'link_sem_copia', %s, %s, %s, %s) RETURNING id""",
            (acao_id, valor, texto, autor.ator, autor.ator_id, agora),
        ).fetchone()
        depois = {"tipo": "link", "host": urlsplit(valor).hostname}
    else:
        raise ErroValidacao("Escolha o tipo de evidência: arquivo ou link.")
    evidencia_id = str(linha["id"])
    auditoria.registrar(
        con,
        ator=autor.ator,
        tipo_ator=autor.tipo,
        entidade="revisao.evidencia",
        entidade_id=evidencia_id,
        operacao="upload" if tipo == "arquivo" else "criar",
        antes=None,
        depois={"acao_id": acao_id, **depois},
        justificativa=texto,
        origem=autor.origem,
        ator_id=autor.ator_id,
        perfil=autor.perfil,
        ip=autor.ip,
        sessao_id=autor.sessao_id,
        item_id=a["item_id"],
    )
    log.info("evidência anexada", extra={"acao_id": acao_id, "tipo": tipo})
    return evidencia_id


def anexar(
    con: psycopg.Connection,
    *,
    acao_id: str,
    tipo: str,
    descricao: str | None,
    autor: Autor,
    agora: datetime,
    administradoras: frozenset[str],
    armazenamento: Armazenamento | None = None,
    arquivo: ArquivoRecebido | None = None,
    url: str | None = None,
) -> str:
    # Valida antes de tocar no banco: arquivo recusado não chega ao armazenamento.
    _descricao(descricao)
    if tipo == "arquivo" and arquivo is not None:
        validar_arquivo(arquivo)
    elif tipo == "link":
        validar_url(url)
    try:
        exigir_texto_livre_seguro(ator=autor.ator, justificativa=(descricao or "")[:1000] or None)
    except TextoLivreRecusado as erro:
        raise ErroValidacao(str(erro)) from None
    exigir_administradora(con, autor.ator, f"anexar evidência à ação {acao_id}", lista=administradoras)
    with con.transaction():
        return gravar_evidencia(
            con,
            acao_id=acao_id,
            tipo=tipo,
            descricao=descricao,
            autor=autor,
            agora=agora,
            armazenamento=armazenamento,
            arquivo=arquivo,
            url=url,
        )


def ler(con: psycopg.Connection, acao_id: str, evidencia_id: str) -> dict[str, Any]:
    r = con.execute(
        "SELECT * FROM revisao.evidencia WHERE id = %s AND acao_id = %s", (evidencia_id, acao_id)
    ).fetchone()
    if r is None:
        raise NaoEncontrado("Evidência não encontrada.")
    return r
