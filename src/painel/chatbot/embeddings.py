"""Embeddings do chatbot (plano 007 §7.1; versão da demo).

- `fixo`: determinístico, sem modelo. Cada lexema (o mesmo do `tsvector`, `chatbot.painel_pt`) vai para uma das 1024
  dimensões por hashing assinado (SHA-256: índice e sinal), e o vetor é normalizado em L2. Serve para a demo e para os
  testes; a similaridade de cosseno mede a sobreposição de lexemas.
- `nenhum`: sem vetores; a busca usa só o `tsvector`.

`PAINEL_EMBED_ADAPTADOR` escolhe (`fixo` é o padrão). O adaptador `local` (llama-server com Qwen3-Embedding, plano 007
§7.1) ainda não existe: pedi-lo é `ConfiguracaoInvalida` (falha alta, Princípio 5).
"""

from __future__ import annotations

import hashlib
import math
import os
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Protocol

import psycopg

from painel.nucleo.config import ConfiguracaoInvalida

DIMENSAO = 1024
VERSAO_FIXO = "fixo-hash-lexemas-1"


class Embedder(Protocol):
    nome: str
    modelo: str
    modelo_sha256: str

    def vetor(self, lexemas: Iterable[str]) -> list[float]: ...


@dataclass(frozen=True)
class EmbedderFixo:
    nome: str = "fixo"
    modelo: str = VERSAO_FIXO
    modelo_sha256: str = hashlib.sha256(VERSAO_FIXO.encode()).hexdigest()

    def vetor(self, lexemas: Iterable[str]) -> list[float]:
        v = [0.0] * DIMENSAO
        for lexema in sorted(set(lexemas)):
            h = hashlib.sha256(lexema.encode("utf-8")).digest()
            indice = int.from_bytes(h[:4], "big") % DIMENSAO
            v[indice] += 1.0 if h[4] & 1 else -1.0
        norma = math.sqrt(sum(x * x for x in v))
        return [x / norma for x in v] if norma else v


def carregar(valor: str | None = None) -> Embedder | None:
    """Embedder conforme `PAINEL_EMBED_ADAPTADOR` (`fixo` por padrão); `nenhum` → None (só texto)."""
    escolha = (valor if valor is not None else os.environ.get("PAINEL_EMBED_ADAPTADOR", "fixo")).strip() or "fixo"
    if escolha == "fixo":
        return EmbedderFixo()
    if escolha == "nenhum":
        return None
    raise ConfiguracaoInvalida(
        f"PAINEL_EMBED_ADAPTADOR={escolha!r} não suportado nesta versão (use 'fixo' ou 'nenhum')"
    )


def literal(v: Sequence[float]) -> str:
    """Texto aceito pelo tipo `vector` do pgvector (`'[0.1,0.2]'::vector`)."""
    return "[" + ",".join(f"{x:.6g}" for x in v) + "]"


def geracao(con: psycopg.Connection, embedder: Embedder, fatiador_versao: int) -> int:
    """Id da geração ativa (modelo + fatiador), criada se ainda não existir."""
    con.execute(
        """INSERT INTO chatbot.geracao (modelo_embedding, modelo_sha256, dimensao, fatiador_versao)
           VALUES (%s, %s, %s, %s) ON CONFLICT (modelo_sha256, fatiador_versao) DO NOTHING""",
        (embedder.modelo, embedder.modelo_sha256, DIMENSAO, fatiador_versao),
    )
    linha = con.execute(
        "SELECT id FROM chatbot.geracao WHERE modelo_sha256 = %s AND fatiador_versao = %s",
        (embedder.modelo_sha256, fatiador_versao),
    ).fetchone()
    return linha["id"]
