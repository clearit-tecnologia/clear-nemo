"""Executor de migrações em SQL puro (ADR-02).

- Arquivos `migracoes/NNNN_*.sql` aplicados em ordem, cada um numa transação.
- `0000_preparo.sql` roda com o usuário da conexão (administrador): papéis, extensão e schema
  `nucleo`. As demais rodam com `SET LOCAL ROLE painel_migracao`, dono de todos os objetos.
- Cada arquivo aplicado fica em `nucleo.migracao` com o SHA-256. Arquivo já aplicado com hash
  diferente faz o executor recusar tudo (correção = nova migração).
"""

from __future__ import annotations

import hashlib
import logging
import re
from dataclasses import dataclass
from pathlib import Path

from painel.nucleo.banco import conectar

log = logging.getLogger(__name__)

PADRAO_NOME = re.compile(r"^\d{4}_[a-z0-9_]+\.sql$")
TRAVA_MIGRACAO = 727_001  # pg_advisory_lock exclusivo do executor


class MigracaoRecusada(RuntimeError):
    pass


@dataclass(frozen=True)
class Migracao:
    nome: str
    caminho: Path
    sha256: str

    @property
    def preparo(self) -> bool:
        return self.nome.startswith("0000_")


def descobrir(diretorio: Path) -> list[Migracao]:
    if not diretorio.is_dir():
        raise MigracaoRecusada(f"Diretório de migrações não encontrado: {diretorio}")
    migracoes = []
    for caminho in sorted(diretorio.glob("*.sql")):
        if not PADRAO_NOME.match(caminho.name):
            raise MigracaoRecusada(f"Nome de migração fora do padrão NNNN_nome.sql: {caminho.name}")
        conteudo = caminho.read_bytes()
        migracoes.append(Migracao(caminho.name, caminho, hashlib.sha256(conteudo).hexdigest()))
    numeros = [m.nome[:4] for m in migracoes]
    if len(numeros) != len(set(numeros)):
        raise MigracaoRecusada("Há duas migrações com o mesmo número")
    return migracoes


def aplicar(url: str, diretorio: Path) -> list[str]:
    """Aplica as migrações pendentes. Devolve os nomes aplicados nesta execução."""
    migracoes = descobrir(diretorio)
    aplicadas_agora: list[str] = []
    with conectar(url, autocommit=True) as con:
        con.execute("SELECT pg_advisory_lock(%s)", (TRAVA_MIGRACAO,))
        try:
            existentes = _aplicadas(con)
            for m in migracoes:
                if m.nome in existentes and existentes[m.nome] != m.sha256:
                    raise MigracaoRecusada(
                        f"A migração {m.nome} já foi aplicada com outro conteúdo (hash diferente). "
                        "Migração aplicada não se altera: crie uma nova."
                    )
            desconhecidas = set(existentes) - {m.nome for m in migracoes}
            if desconhecidas:
                raise MigracaoRecusada(
                    "O banco tem migrações que não existem no diretório: " + ", ".join(sorted(desconhecidas))
                )
            for m in migracoes:
                if m.nome in existentes:
                    continue
                sql = m.caminho.read_text(encoding="utf-8")
                with con.transaction():
                    if not m.preparo:
                        con.execute("SET LOCAL ROLE painel_migracao")
                    con.execute(sql)
                    con.execute(
                        "INSERT INTO nucleo.migracao (nome, sha256) VALUES (%s, %s)", (m.nome, m.sha256)
                    )
                log.info("migração aplicada", extra={"migracao": m.nome})
                aplicadas_agora.append(m.nome)
        finally:
            con.execute("SELECT pg_advisory_unlock(%s)", (TRAVA_MIGRACAO,))
    return aplicadas_agora


def _aplicadas(con) -> dict[str, str]:
    existe = con.execute("SELECT to_regclass('nucleo.migracao') IS NOT NULL AS existe").fetchone()["existe"]
    if not existe:
        return {}
    return {r["nome"]: r["sha256"] for r in con.execute("SELECT nome, sha256 FROM nucleo.migracao")}
