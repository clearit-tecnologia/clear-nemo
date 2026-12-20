"""Texto extraído de um item (PRESUMIDO fis-d008-visualizador-texto; spec 008 CA008-08, ADR-92): o JSON
`{paginas: [{n, texto}]}` gravado pela extração da 002, para o visualizador da SPA (`/itens/{id}/texto`).

- Só texto puro: a SPA mostra o texto como texto (nada de HTML do portal na origem do painel). O original continua
  em `GET /itens/{id}/versoes/{v}/original` (HTML vai como anexo com CSP `sandbox`).
- Posse: a extração tem de ser do item (`e.item_id`) ou da versão de um documento do item, direto ou pelo capítulo
  (capítulo da LC 214: o item-capítulo é dono do capítulo; o documento é do item-pai). Senão → `None` (404).
- O arquivo é conferido pelo hash (`Armazenamento.abrir`); ausente ou divergente → `TextoIndisponivel` (404 + log).
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import psycopg

from painel.classificacao import persistencia as cpersistencia
from painel.dashboard import origem
from painel.nucleo.arquivos import ArquivoCorrompido

log = logging.getLogger(__name__)
SHA_CURTO = 12


class TextoIndisponivel(RuntimeError):
    """O arquivo do texto extraído sumiu do armazenamento, não confere com o hash ou não é o JSON esperado."""


@dataclass(frozen=True)
class PaginaTexto:
    n: int
    texto: str


@dataclass(frozen=True)
class VersaoTexto:
    versao_id: int
    numero: int
    sha256_curto: str
    capturado_em: datetime
    href_original: str


@dataclass(frozen=True)
class CapituloTexto:
    rotulo: str
    titulo: str


@dataclass(frozen=True)
class TextoItem:
    item_id: str
    titulo: str
    fonte_codigo: str | None
    fonte_nome: str | None
    url_fonte: str | None  # página da fonte onde o item foi visto (ocorrência)
    extracao_id: int
    origem_texto: str
    metodo: str
    extrator_versao: str
    extraido_em: datetime
    versao: VersaoTexto | None
    capitulo: CapituloTexto | None
    documento_url: str | None  # endereço do documento na fonte (da versão extraída)
    paginas: list[PaginaTexto]


# Extração com sucesso + versão do documento (direta ou pelo capítulo) + posse pelo item.
_EXTRACAO = """
SELECT e.id, e.item_id::text AS item_id, e.origem_texto, e.metodo, e.extrator_versao, e.texto_sha256, e.criado_em,
       e.capitulo_versao_id, cv.rotulo AS capitulo_rotulo, cv.titulo AS capitulo_titulo,
       dv.id AS versao_id, dv.numero AS versao_numero, dv.sha256 AS versao_sha256, dv.capturado_em,
       d.url AS documento_url, d.item_id::text AS documento_item_id
  FROM classificacao.extracao e
  LEFT JOIN coleta.capitulo_versao cv ON cv.id = e.capitulo_versao_id
  LEFT JOIN coleta.documento_versao dv ON dv.id = coalesce(e.documento_versao_id, cv.documento_versao_id)
  LEFT JOIN coleta.documento d ON d.id = dv.documento_id
 WHERE e.resultado = 'sucesso' AND e.texto_sha256 IS NOT NULL
   AND (e.item_id = %(item)s
        OR d.item_id = %(item)s
        OR EXISTS (SELECT 1 FROM coleta.item_capitulo ic
                    WHERE ic.item_id = %(item)s
                      AND e.capitulo_versao_id IN (ic.capitulo_novo_id, ic.capitulo_anterior_id)))"""


def _por_extracao(con: psycopg.Connection, item_id: str, extracao_id: int) -> dict[str, Any] | None:
    return con.execute(f"{_EXTRACAO} AND e.id = %(extracao)s", {"item": item_id, "extracao": extracao_id}).fetchone()


def _por_versao(con: psycopg.Connection, item_id: str, versao_id: int) -> dict[str, Any] | None:
    """Extração mais recente daquela versão que é o texto do item: a do documento inteiro (item do documento) ou a
    do capítulo do item-capítulo. Capítulos extraídos só para o chatbot não valem como texto do item-pai."""
    return con.execute(
        f"""{_EXTRACAO} AND dv.id = %(versao)s
              AND ((e.capitulo_versao_id IS NULL AND d.item_id = %(item)s)
                   OR EXISTS (SELECT 1 FROM coleta.item_capitulo ic
                               WHERE ic.item_id = %(item)s
                                 AND e.capitulo_versao_id IN (ic.capitulo_novo_id, ic.capitulo_anterior_id)))
            ORDER BY e.id DESC LIMIT 1""",
        {"item": item_id, "versao": versao_id},
    ).fetchone()


def tem_texto(con: psycopg.Connection, item_id: str) -> bool:
    return cpersistencia.extracao_do_item(con, item_id) is not None


def _item(con: psycopg.Connection, item_id: str) -> dict[str, Any] | None:
    return con.execute(
        """SELECT i.titulo, o.fonte_codigo, o.url AS url_fonte, fv.nome AS fonte_nome
             FROM coleta.item i
             LEFT JOIN LATERAL (SELECT fonte_codigo, url, fonte_versao_id FROM coleta.ocorrencia
                                 WHERE item_id = i.id ORDER BY id LIMIT 1) o ON true
             LEFT JOIN coleta.fonte_versao fv ON fv.id = o.fonte_versao_id
            WHERE i.id = %s""",
        (item_id,),
    ).fetchone()


def _paginas(armazenamento: Any, texto_sha256: str) -> list[PaginaTexto]:
    try:
        corpo = json.loads(armazenamento.abrir(texto_sha256))
        paginas = [PaginaTexto(n=int(p["n"]), texto=str(p["texto"])) for p in corpo["paginas"]]
    except (FileNotFoundError, ArquivoCorrompido, ValueError, KeyError, TypeError) as erro:
        raise TextoIndisponivel(type(erro).__name__) from erro
    return sorted(paginas, key=lambda p: p.n)


def texto_do_item(
    con: psycopg.Connection,
    armazenamento: Any,
    item_id: str,
    *,
    extracao_id: int | None = None,
    versao_id: int | None = None,
) -> TextoItem | None:
    """O texto de `extracao_id`, ou da versão `versao_id`, ou (sem nenhum) o texto vigente do item (a mesma extração
    que a classificação e o diagnóstico usam: `classificacao.persistencia.extracao_do_item`).

    `None` quando o item não existe ou não há extração com sucesso dele para o pedido (→ 404).
    `TextoIndisponivel` quando o arquivo do texto não pode ser lido (→ 404 com log)."""
    item = _item(con, item_id)
    if item is None:
        return None
    if extracao_id is not None:
        e = _por_extracao(con, item_id, extracao_id)
    elif versao_id is not None:
        e = _por_versao(con, item_id, versao_id)
    else:
        vigente = cpersistencia.extracao_do_item(con, item_id)
        e = _por_extracao(con, item_id, vigente["id"]) if vigente else None
    if e is None:
        return None
    try:
        paginas = _paginas(armazenamento, e["texto_sha256"])
    except TextoIndisponivel as erro:
        log.error(
            "texto extraído ausente ou corrompido",
            extra={"item_id": item_id, "extracao_id": e["id"], "erro": str(erro)},
        )
        raise
    versao = None
    if e["versao_id"] is not None:
        versao = VersaoTexto(
            versao_id=e["versao_id"],
            numero=e["versao_numero"],
            sha256_curto=e["versao_sha256"][:SHA_CURTO],
            capturado_em=e["capturado_em"],
            # o original é do item dono do documento (no item-capítulo, o item-pai: a LC inteira)
            href_original=origem.href_original(e["documento_item_id"], e["versao_id"]),
        )
    capitulo = None
    if e["capitulo_versao_id"] is not None:
        capitulo = CapituloTexto(rotulo=e["capitulo_rotulo"], titulo=e["capitulo_titulo"])
    return TextoItem(
        item_id=item_id,
        titulo=item["titulo"],
        fonte_codigo=item["fonte_codigo"],
        fonte_nome=item["fonte_nome"],
        url_fonte=item["url_fonte"],
        extracao_id=e["id"],
        origem_texto=e["origem_texto"],
        metodo=e["metodo"],
        extrator_versao=e["extrator_versao"],
        extraido_em=e["criado_em"],
        versao=versao,
        capitulo=capitulo,
        documento_url=e["documento_url"],
        paginas=paginas,
    )
