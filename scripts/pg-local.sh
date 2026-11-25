#!/usr/bin/env bash
# PostgreSQL 16 + pgvector local, para desenvolvimento e testes em máquina sem Docker.
# Usa os binários do pacote pgserver (grupo de dependências "pg-local").
# Uso: scripts/pg-local.sh iniciar|parar|estado
set -euo pipefail
RAIZ="$(cd "$(dirname "$0")/.." && pwd)"
# Dados fora do repositório: o repositório fica na pasta compartilhada /srv/projeto (permissão de grupo),
# e o PostgreSQL exige diretório de dados só do dono. Cada pessoa tem o seu banco de desenvolvimento.
DADOS="${PAINEL_PG_DADOS:-$HOME/.cache/painel-tributario/pg}"
PORTA="${PAINEL_PG_PORTA:-54329}"
BIN="$(cd "$RAIZ" && uv run --quiet python -c 'import pgserver, pathlib; print(pathlib.Path(pgserver.__file__).parent / "pginstall" / "bin")')"

case "${1:-}" in
  iniciar)
    if [ ! -f "$DADOS/PG_VERSION" ]; then
      mkdir -p "$DADOS"
      # trust só vale pelo socket Unix, que fica no diretório de dados (0700): nenhum outro usuário da VM entra.
      "$BIN/initdb" -D "$DADOS" -U postgres --auth-local=trust --auth-host=reject --encoding=UTF8 --locale=C.UTF-8 >/dev/null
      echo "timezone = 'UTC'" >> "$DADOS/postgresql.conf"
    fi
    if ! "$BIN/pg_ctl" -D "$DADOS" status >/dev/null 2>&1; then
      "$BIN/pg_ctl" -D "$DADOS" -l "$DADOS/servidor.log" -w \
        -o "-p $PORTA -k $DADOS -c listen_addresses=''" start >/dev/null
    fi
    chmod 700 "$DADOS"
    echo "PostgreSQL local (só socket Unix): postgresql://postgres@/postgres?host=$DADOS&port=$PORTA"
    ;;
  parar)
    "$BIN/pg_ctl" -D "$DADOS" -w stop >/dev/null && echo "PostgreSQL local parado"
    ;;
  estado)
    "$BIN/pg_ctl" -D "$DADOS" status
    ;;
  *)
    echo "uso: $0 iniciar|parar|estado" >&2; exit 2;;
esac
