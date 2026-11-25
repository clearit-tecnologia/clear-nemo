"""Linha de comando `painel` (argparse)."""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

from painel.nucleo import logs

log = logging.getLogger("painel.cli")


def _url_banco() -> str:
    url = os.environ.get("PAINEL_BANCO_URL")
    if not url:
        raise SystemExit("PAINEL_BANCO_URL não definida; o processo não sobe.")
    logs.registrar_segredo(url)
    return url


def _cmd_db_migrar(args: argparse.Namespace) -> int:
    from painel.nucleo import migracoes

    aplicadas = migracoes.aplicar(_url_banco(), Path(args.diretorio))
    print(f"{len(aplicadas)} migração(ões) aplicada(s)" + (": " + ", ".join(aplicadas) if aplicadas else ""))
    return 0


def construir_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="painel", description="Painel Tributário ClearIT")
    sub = p.add_subparsers(dest="comando", required=True)

    db = sub.add_parser("db", help="banco de dados").add_subparsers(dest="acao", required=True)
    migrar = db.add_parser("migrar", help="aplica as migrações pendentes")
    migrar.add_argument("--diretorio", default=os.environ.get("PAINEL_MIGRACOES_DIR", "migracoes"))
    migrar.set_defaults(func=_cmd_db_migrar)
    return p


def main(argv: list[str] | None = None) -> int:
    logs.configurar(os.environ.get("PAINEL_LOG_NIVEL", "INFO"))
    args = construir_parser().parse_args(argv)
    try:
        return args.func(args)
    except Exception:
        log.exception("comando falhou", extra={"comando": args.comando})
        return 1


if __name__ == "__main__":
    sys.exit(main())
