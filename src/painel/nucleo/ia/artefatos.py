"""Prompts e schemas versionados no repositório, registrados com hash (ADR-18).

Layout: `<raiz>/prompts/<nome>/v<N>.txt` e `<raiz>/schemas/<nome>/v<N>.json`. Uma mudança de
texto exige versão nova: a mesma (tipo, nome, versão) com SHA-256 diferente do já registrado em
`nucleo.ia_artefato` é recusada (falhar alto, como `nucleo.migracao`).
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

import psycopg

RECURSOS_IA = Path(__file__).resolve().parent.parent.parent / "recursos_ia"

_NOME = re.compile(r"^[a-z0-9_]+$")
_ARQUIVO = {"prompt": re.compile(r"^v([1-9]\d*)\.txt$"), "schema": re.compile(r"^v([1-9]\d*)\.json$")}
_PASTA = {"prompt": "prompts", "schema": "schemas"}


class ArtefatoInvalido(RuntimeError):
    """Artefato ausente, com nome fora do padrão ou conteúdo ilegível."""


class ArtefatoDivergente(ArtefatoInvalido):
    """Mesma versão já registrada com outro conteúdo: crie uma versão nova."""


@dataclass(frozen=True)
class Artefato:
    tipo: str
    nome: str
    versao: int
    sha256: str
    conteudo: str


def ler(raiz: Path) -> list[Artefato]:
    raiz = Path(raiz)
    if not raiz.is_dir():
        raise ArtefatoInvalido(f"diretório de prompts e schemas inexistente: {raiz}")
    artefatos = []
    for tipo, pasta in _PASTA.items():
        base = raiz / pasta
        if not base.is_dir():
            continue
        for dir_nome in sorted(base.iterdir()):
            if not dir_nome.is_dir() or not _NOME.match(dir_nome.name):
                raise ArtefatoInvalido(f"entrada inesperada em {base}: {dir_nome.name!r}")
            for arquivo in sorted(dir_nome.iterdir()):
                m = _ARQUIVO[tipo].match(arquivo.name)
                if not m or not arquivo.is_file():
                    raise ArtefatoInvalido(f"arquivo fora do padrão v<N>: {arquivo}")
                bruto = arquivo.read_bytes()
                try:
                    conteudo = bruto.decode("utf-8")
                    if tipo == "schema" and not isinstance(json.loads(conteudo), dict):
                        raise ValueError("o schema precisa ser um objeto JSON")
                except ValueError as erro:
                    raise ArtefatoInvalido(f"{arquivo}: conteúdo inválido ({erro})") from None
                artefatos.append(Artefato(tipo, dir_nome.name, int(m[1]), hashlib.sha256(bruto).hexdigest(), conteudo))
    return artefatos


def registrar(con: psycopg.Connection, artefatos: list[Artefato]) -> dict[tuple[str, str, int], int]:
    """Grava os artefatos novos e confere os já registrados. Devolve (tipo, nome, versão) → id."""
    ids: dict[tuple[str, str, int], int] = {}
    for a in artefatos:
        con.execute(
            """INSERT INTO nucleo.ia_artefato (tipo, nome, versao, sha256, conteudo) VALUES (%s, %s, %s, %s, %s)
               ON CONFLICT (tipo, nome, versao) DO NOTHING""",
            (a.tipo, a.nome, a.versao, a.sha256, a.conteudo),
        )
        linha = con.execute(
            "SELECT id, sha256 FROM nucleo.ia_artefato WHERE tipo = %s AND nome = %s AND versao = %s",
            (a.tipo, a.nome, a.versao),
        ).fetchone()
        id_, sha = (linha["id"], linha["sha256"]) if isinstance(linha, dict) else linha
        if sha != a.sha256:
            raise ArtefatoDivergente(
                f"{a.tipo} {a.nome} v{a.versao} já registrado com outro conteúdo "
                f"(registrado {sha[:12]}…, arquivo {a.sha256[:12]}…); crie a versão v{a.versao + 1}"
            )
        ids[(a.tipo, a.nome, a.versao)] = id_
    return ids
