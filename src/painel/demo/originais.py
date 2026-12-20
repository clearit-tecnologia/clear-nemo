"""Original fictício dos itens oficiais da semente da demo (PRESUMIDO fis-d008-visualizador-texto).

Cada item oficial fictício ganha um documento arquivado como na coleta real: o original (`text/plain`, o mesmo texto
fictício que vira a extração), `coleta.documento` (`https://demo.invalid/<fonte>/<slug>`) e `coleta.documento_versao`
(número 1, na captura `refiltragem` do item). A extração passa a ser `origem_texto='documento'` dessa versão, então
o item mostra "Abrir o original" e o visualizador do texto. Notícias e proposições continuam sem documento.

Só é chamado quando o item é criado (as etapas pulam item existente): numa base semeada antes desta mudança, os
itens antigos ficam sem documento até a demo ser recriada (tabelas imutáveis, `documento.url` única).
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from psycopg.types.json import Jsonb

from painel.demo import ContextoSemente, SementeDemoRecusada

TIPO_ORIGINAL = "text/plain; charset=utf-8"
EXTRATOR_VERSAO = "semente-demo-1"


def url_documento(fonte_codigo: str, slug: str) -> str:
    return f"https://demo.invalid/{fonte_codigo}/{slug}"


def gravar_original(
    ctx: ContextoSemente,
    *,
    item_id: str,
    fonte_codigo: str,
    slug: str,
    texto: str,
    captura_id: int,
    capturado_em: datetime,
) -> int:
    """Arquiva o original e cria documento + versão 1 do item. Devolve o id da versão.

    Idempotente pela URL do documento: se já existe (do mesmo item), devolve a versão 1 dele; de outro item, recusa."""
    con = ctx.con
    url = url_documento(fonte_codigo, slug)
    doc = con.execute("SELECT id, item_id::text AS item_id FROM coleta.documento WHERE url = %s", (url,)).fetchone()
    if doc is not None:
        if doc["item_id"] != item_id:
            raise SementeDemoRecusada(f"documento fictício {url} já pertence a outro item")
        versao = con.execute(
            "SELECT id FROM coleta.documento_versao WHERE documento_id = %s AND numero = 1", (doc["id"],)
        ).fetchone()
        if versao is None:
            raise SementeDemoRecusada(f"documento fictício {url} sem a versão 1")
        return versao["id"]
    sha = ctx.armazenamento.salvar(con, texto.encode(), tipo_mime=TIPO_ORIGINAL, nome_original=f"{slug}.txt")
    documento_id = con.execute(
        "INSERT INTO coleta.documento (url, item_id) VALUES (%s, %s) RETURNING id", (url, item_id)
    ).fetchone()["id"]
    return con.execute(
        """INSERT INTO coleta.documento_versao (documento_id, numero, sha256, captura_id, capturado_em, metadados)
           VALUES (%s, 1, %s, %s, %s, %s) RETURNING id""",
        (documento_id, sha, captura_id, capturado_em, Jsonb({"demo": True})),
    ).fetchone()["id"]


def versao_do_item(ctx: ContextoSemente, item_id: str) -> dict[str, Any] | None:
    """A versão mais recente do documento do item (id), se houver."""
    return ctx.con.execute(
        """SELECT dv.id FROM coleta.documento d JOIN coleta.documento_versao dv ON dv.documento_id = d.id
            WHERE d.item_id = %s ORDER BY dv.numero DESC, dv.id DESC LIMIT 1""",
        (item_id,),
    ).fetchone()


def gravar_extracao(ctx: ContextoSemente, item_id: str, texto: str) -> int:
    """Texto extraído (página única) do item: do documento arquivado, se houver; senão, dos metadados do item."""
    con = ctx.con
    corpo = {"paginas": [{"n": 1, "texto": texto, "tabelas": []}]}
    sha = ctx.armazenamento.salvar(con, json.dumps(corpo, ensure_ascii=False).encode(), tipo_mime="application/json")
    versao = versao_do_item(ctx, item_id)
    return con.execute(
        """INSERT INTO classificacao.extracao (item_id, documento_versao_id, origem_texto, metodo, extrator_versao,
             resultado, texto_sha256, paginas, caracteres)
           VALUES (%s, %s, %s, 'texto', %s, 'sucesso', %s, 1, %s) RETURNING id""",
        (item_id, versao["id"] if versao else None, "documento" if versao else "metadados_item", EXTRATOR_VERSAO,
         sha, len(texto)),
    ).fetchone()["id"]  # fmt: skip
