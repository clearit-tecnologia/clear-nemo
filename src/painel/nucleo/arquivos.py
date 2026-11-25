"""Armazenamento de originais endereçado por conteúdo (ADR-08).

Caminho: `<raiz>/sha256/ab/cd/<hash>`. Gravação em arquivo temporário, `fsync`, `rename`
atômico e `chmod 0444`. O mesmo conteúdo é guardado uma única vez. O registro em
`nucleo.arquivo` acontece na transação de quem chamou (arquivo órfão é inofensivo e a
verificação periódica da 010 o identifica).
"""

from __future__ import annotations

import hashlib
import os
import re
import tempfile
from pathlib import Path

import psycopg

_HASH = re.compile(r"^[0-9a-f]{64}$")


class ArquivoCorrompido(RuntimeError):
    pass


def sha256(conteudo: bytes) -> str:
    return hashlib.sha256(conteudo).hexdigest()


class Armazenamento:
    def __init__(self, raiz: Path) -> None:
        self.raiz = Path(raiz)

    def caminho(self, hash_: str) -> Path:
        if not _HASH.match(hash_):
            raise ValueError(f"hash SHA-256 inválido: {hash_!r}")
        return self.raiz / "sha256" / hash_[:2] / hash_[2:4] / hash_

    def salvar(
        self,
        con: psycopg.Connection,
        conteudo: bytes,
        *,
        tipo_mime: str | None = None,
        nome_original: str | None = None,
    ) -> str:
        hash_ = sha256(conteudo)
        destino = self.caminho(hash_)
        if not destino.exists():
            destino.parent.mkdir(parents=True, exist_ok=True)
            fd, temporario = tempfile.mkstemp(dir=destino.parent, prefix=".tmp-")
            try:
                with os.fdopen(fd, "wb") as f:
                    f.write(conteudo)
                    f.flush()
                    os.fsync(f.fileno())
                os.chmod(temporario, 0o444)
                os.replace(temporario, destino)
            except BaseException:
                Path(temporario).unlink(missing_ok=True)
                raise
            dir_fd = os.open(destino.parent, os.O_RDONLY)
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)
        elif not self.verificar(hash_):
            raise ArquivoCorrompido(f"Arquivo {hash_} existe no armazenamento mas o conteúdo não confere")
        con.execute(
            "INSERT INTO nucleo.arquivo (sha256, tamanho, tipo_mime, nome_original) VALUES (%s, %s, %s, %s) "
            "ON CONFLICT (sha256) DO NOTHING",
            (hash_, len(conteudo), tipo_mime, nome_original),
        )
        return hash_

    def abrir(self, hash_: str) -> bytes:
        conteudo = self.caminho(hash_).read_bytes()
        if sha256(conteudo) != hash_:
            raise ArquivoCorrompido(f"Arquivo {hash_} com conteúdo divergente do hash")
        return conteudo

    def verificar(self, hash_: str) -> bool:
        caminho = self.caminho(hash_)
        if not caminho.is_file():
            return False
        h = hashlib.sha256()
        with caminho.open("rb") as f:
            for bloco in iter(lambda: f.read(1 << 20), b""):
                h.update(bloco)
        return h.hexdigest() == hash_
