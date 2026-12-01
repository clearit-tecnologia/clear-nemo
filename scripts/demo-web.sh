#!/usr/bin/env bash
# Demo do painel web (spec 010, fase A) no PostgreSQL local, só com dados fictícios.
#
# Uso: scripts/demo-web.sh [preparar|subir] [--host H] [--porta P]
#   preparar  cria o banco painel_demo (se não existir), aplica as migrações, roda `referencia semear`,
#             `fontes sincronizar` (se o catálogo estiver vazio) e `demo semear` (dados fictícios, idempotente)
#   subir     (padrão) faz o preparar e sobe a web com PAINEL_AMBIENTE=demo e o provedor de login de teste
#
# As contas e PAINEL_ARQUIVOS_DIR ficam em env/web.env (fora do git, modo 600; ver .env.exemplo). O hash vem de
# `uv run painel web senha`; ninguém escreve hash nem senha no repositório. O arquivo é lido literalmente (sem
# expandir `$`). PAINEL_CONTATO_UA, se ausente, recebe um identificador genérico (nunca e-mail).
set -euo pipefail
RAIZ="$(cd "$(dirname "$0")/.." && pwd)"
cd "$RAIZ"

ACAO="subir"
HOST="127.0.0.1"
PORTA_WEB="8000"
while [ $# -gt 0 ]; do
  case "$1" in
    preparar|subir) ACAO="$1"; shift;;
    --host) HOST="$2"; shift 2;;
    --porta) PORTA_WEB="$2"; shift 2;;
    *) echo "uso: $0 [preparar|subir] [--host H] [--porta P]" >&2; exit 2;;
  esac
done

BANCO="painel_demo"
DADOS="${PAINEL_PG_DADOS:-$HOME/.cache/painel-tributario/pg}"
PORTA_PG="${PAINEL_PG_PORTA:-54329}"
# Administrador (postgres) só para criar o banco e migrar, como em tests/conftest.py; a web usa painel_app.
URL_ADMIN_BASE="postgresql://postgres@/postgres?host=$DADOS&port=$PORTA_PG"
URL_ADMIN="postgresql://postgres@/$BANCO?host=$DADOS&port=$PORTA_PG"
URL_APP="postgresql://painel_app@/$BANCO?host=$DADOS&port=$PORTA_PG"
ARQ_ENV="$RAIZ/env/web.env"

scripts/pg-local.sh iniciar

echo "Banco $BANCO: criando se não existir"
uv run --quiet python - "$URL_ADMIN_BASE" "$BANCO" <<'PY'
import sys

import psycopg
from psycopg import sql

url, nome = sys.argv[1], sys.argv[2]
with psycopg.connect(url, autocommit=True) as con:
    if con.execute("SELECT 1 FROM pg_database WHERE datname = %s", (nome,)).fetchone():
        print(f"  {nome} já existe")
    else:
        con.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(nome)))
        print(f"  {nome} criado")
PY

echo "Migrações"
PAINEL_BANCO_URL="$URL_ADMIN" uv run --quiet painel db migrar

echo "Semente do Perfil Fiscal e do Mapa (idempotente)"
PAINEL_AMBIENTE=demo PAINEL_BANCO_URL="$URL_APP" uv run --quiet painel referencia semear

ajuda_env() {
  cat >&2 <<EOF
Crie $ARQ_ENV (fora do git) com, por exemplo:
  mkdir -p env && chmod 700 env
  uv run painel web senha            # imprime o hash; repita para cada conta
  cat > env/web.env <<'FIM'
PAINEL_LOGIN_TESTE_CONTAS='bianca:administradora:<hash>,katiane:administradora:<hash>'
PAINEL_ARQUIVOS_DIR=$HOME/.cache/painel-tributario/arquivos
PAINEL_WEB_URL_PUBLICA=http://127.0.0.1:8000
PAINEL_WEB_ORIGENS=http://localhost:8000
FIM
  chmod 600 env/web.env
EOF
}

if [ ! -f "$ARQ_ENV" ]; then
  echo "Falta $ARQ_ENV." >&2
  ajuda_env
  exit 1
fi
MODO_ENV="$(stat -c %a "$ARQ_ENV")"
if [ "$MODO_ENV" != "600" ]; then
  echo "AVISO: $ARQ_ENV tem modo $MODO_ENV; deveria ser 600 (tem hash de senha). Corrija com: chmod 600 $ARQ_ENV" >&2
fi

# Leitura literal de env/web.env: só variáveis PAINEL_*, sem `source` (o hash scrypt tem `$`).
while IFS= read -r linha || [ -n "$linha" ]; do
  linha="${linha%$'\r'}"
  case "$linha" in ''|'#'*) continue;; esac
  chave="${linha%%=*}"
  valor="${linha#*=}"
  case "$chave" in PAINEL_[A-Z0-9_]*) ;; *) echo "env/web.env: linha ignorada (chave $chave)" >&2; continue;; esac
  case "$valor" in
    \'*\') valor="${valor:1:${#valor}-2}";;
    \"*\") valor="${valor:1:${#valor}-2}";;
  esac
  export "$chave=$valor"
done < "$ARQ_ENV"

if [ -z "${PAINEL_ARQUIVOS_DIR:-}" ]; then
  echo "env/web.env não define PAINEL_ARQUIVOS_DIR (pasta dos arquivos da demo: evidências e cargas)." >&2
  ajuda_env
  exit 1
fi
export PAINEL_CONTATO_UA="${PAINEL_CONTATO_UA:-painel-tributario-demo}"

echo "Catálogo de fontes (sincroniza se estiver vazio)"
QTD_FONTES="$(uv run --quiet python - "$URL_APP" <<'PY'
import sys

import psycopg

with psycopg.connect(sys.argv[1]) as con:
    print(con.execute("SELECT count(*) FROM coleta.fonte_vigente").fetchone()[0])
PY
)"
if [ "$QTD_FONTES" = "0" ]; then
  PAINEL_BANCO_URL="$URL_APP" uv run --quiet painel fontes sincronizar \
    --ator demo-web --justificativa "Preparação da demo (scripts/demo-web.sh)"
else
  echo "  já sincronizado"
fi

echo "Semente da demonstração (dados fictícios, idempotente)"
PAINEL_AMBIENTE=demo PAINEL_BANCO_URL="$URL_APP" uv run --quiet painel demo semear

if [ "$ACAO" = "preparar" ]; then
  echo "Banco $BANCO pronto."
  exit 0
fi

if [ -z "${PAINEL_LOGIN_TESTE_CONTAS:-}" ]; then
  echo "env/web.env não define PAINEL_LOGIN_TESTE_CONTAS" >&2
  ajuda_env
  exit 1
fi

export PAINEL_AMBIENTE=demo
export PAINEL_AUTH_PROVEDOR=teste
export PAINEL_BANCO_URL="$URL_APP"
export PAINEL_WEB_URL_PUBLICA="${PAINEL_WEB_URL_PUBLICA:-http://$HOST:$PORTA_WEB}"
# Quem abre http://localhost em vez de http://127.0.0.1 manda outro Origin; sem isto, o CSRF recusa a entrada.
if [ "$HOST" = "127.0.0.1" ] && [ -z "${PAINEL_WEB_ORIGENS:-}" ]; then
  export PAINEL_WEB_ORIGENS="http://localhost:$PORTA_WEB"
fi

echo "Web em $PAINEL_WEB_URL_PUBLICA (ambiente demo, dados fictícios). Ctrl+C para parar."
exec uv run --quiet painel web executar --host "$HOST" --porta "$PORTA_WEB"
