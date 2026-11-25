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


def _cmd_eventos_listar(args: argparse.Namespace) -> int:
    import json

    from painel.nucleo import banco, eventos, tempo

    with banco.conectar(_url_banco()) as con:
        linhas = eventos.listar(con, tipo=args.tipo, categoria=args.categoria, limite=args.limite)
    for e in linhas:
        print(
            f"#{e['id']} {tempo.formatar(e['ocorrido_em'])} [{e['categoria']}] {e['tipo']} "
            + json.dumps(e["payload"], ensure_ascii=False)
        )
    if not linhas:
        print("Nenhum evento.")
    return 0


def construir_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="painel", description="Painel Tributário ClearIT")
    sub = p.add_subparsers(dest="comando", required=True)

    db = sub.add_parser("db", help="banco de dados").add_subparsers(dest="acao", required=True)
    migrar = db.add_parser("migrar", help="aplica as migrações pendentes")
    migrar.add_argument("--diretorio", default=os.environ.get("PAINEL_MIGRACOES_DIR", "migracoes"))
    migrar.set_defaults(func=_cmd_db_migrar)

    ev = sub.add_parser("eventos", help="eventos (outbox)").add_subparsers(dest="acao", required=True)
    listar = ev.add_parser("listar", help="lista os eventos mais recentes")
    listar.add_argument("--tipo")
    listar.add_argument("--categoria", choices=["conteudo", "operacional", "seguranca"])
    listar.add_argument("--limite", type=int, default=50)
    listar.set_defaults(func=_cmd_eventos_listar)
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
