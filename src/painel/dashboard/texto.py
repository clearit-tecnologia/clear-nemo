"""Texto extraído de um item (PRESUMIDO fis-d008-visualizador-texto; spec 008 CA008-08, ADR-92): o JSON
`{paginas: [{n, texto}]}` gravado pela extração da 002, para o visualizador da SPA (`/itens/{id}/texto`).

- Só texto puro: a SPA mostra o texto como texto (nada de HTML do portal na origem do painel). O original continua
  em `GET /itens/{id}/versoes/{v}/original` (HTML vai como anexo com CSP `sandbox`).
- Posse: a extração tem de ser do item (`e.item_id`) ou da versão de um documento do item, direto ou pelo capítulo
  (capítulo da LC 214: o item-capítulo é dono do capítulo; o documento é do item-pai). Senão → `None` (404).
- O arquivo é conferido pelo hash (`Armazenamento.abrir`); ausente ou divergente → `TextoIndisponivel` (404 + log).
- Texto compilado (LC 214) extraído só por capítulos: o item-pai não tem extração do documento inteiro; a lei inteira
  é montada das extrações dos capítulos daquela versão, na ordem do documento (`origem_texto='capitulos'`, uma página
  por capítulo, com o rótulo). Só capítulos da versão de um documento do item; se algum capítulo não tiver extração,
  o texto não sai pela metade: `TextoIndisponivel` (404 + log), e o link (`texto_href`) também não aparece.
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
    rotulo: str | None = None  # só na lei montada por capítulos: "LIVRO I > TÍTULO I > CAPÍTULO I — Título"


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


# Capítulos da versão (de um documento do item), na ordem do documento, cada um com a extração equivalente mais
# recente (LEFT JOIN: capítulo sem extração vem com `extracao_id` nulo). Uma consulta só, sem N+1.
_CAPITULOS = f"""
SELECT cv.ordem, cv.rotulo, cv.titulo, x.id AS extracao_id, x.texto_sha256, x.metodo, x.extrator_versao, x.criado_em,
       dv.id AS versao_id, dv.numero AS versao_numero, dv.sha256 AS versao_sha256, dv.capturado_em,
       d.url AS documento_url
  FROM coleta.capitulo_versao cv
  JOIN coleta.documento_versao dv ON dv.id = cv.documento_versao_id
  JOIN coleta.documento d ON d.id = dv.documento_id
  LEFT JOIN LATERAL ({origem.EXTRACAO_DO_CAPITULO} ORDER BY e.id DESC LIMIT 1) x ON true
 WHERE cv.documento_versao_id = %(versao)s AND d.item_id = %(item)s
 ORDER BY cv.ordem"""


def _versao_com_capitulos(con: psycopg.Connection, item_id: str) -> int | None:
    """A versão mais recente de um documento do item que foi dividida em capítulos (texto compilado)."""
    r = con.execute(
        """SELECT dv.id FROM coleta.documento d JOIN coleta.documento_versao dv ON dv.documento_id = d.id
            WHERE d.item_id = %s
              AND EXISTS (SELECT 1 FROM coleta.capitulo_versao cv WHERE cv.documento_versao_id = dv.id)
            ORDER BY dv.capturado_em DESC, dv.numero DESC, dv.id DESC LIMIT 1""",
        (item_id,),
    ).fetchone()
    return r["id"] if r else None


def _so_metadados(con: psycopg.Connection, extracao_id: int) -> bool:
    r = con.execute("SELECT origem_texto FROM classificacao.extracao WHERE id = %s", (extracao_id,)).fetchone()
    return r is not None and r["origem_texto"] == "metadados_item"


def tem_texto(con: psycopg.Connection, item_id: str) -> bool:
    """O visualizador abre (mesma escolha de `texto_do_item` sem parâmetro): o texto vigente do item ou, sem extração
    do documento inteiro, a lei inteira montada pelos capítulos da versão vigente (todos com texto)."""
    vigente = cpersistencia.extracao_do_item(con, item_id)
    if vigente is not None and not _so_metadados(con, vigente["id"]):
        return True
    versao_id = _versao_com_capitulos(con, item_id)
    if versao_id is None:
        return vigente is not None
    r = con.execute(
        f"SELECT {origem.LEI_POR_CAPITULOS} AS completa FROM coleta.documento_versao dv WHERE dv.id = %s",
        (versao_id,),
    ).fetchone()
    return bool(r and r["completa"])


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


def _rotulo(rotulo: str, titulo: str) -> str:
    return f"{rotulo} — {titulo}" if titulo.strip() else rotulo


def _lei_por_capitulos(
    con: psycopg.Connection, armazenamento: Any, item_id: str, item: dict[str, Any], versao_id: int
) -> TextoItem | None:
    """A lei inteira da versão, um capítulo por página. `None` se a versão não tem capítulos (ou não é do item);
    `TextoIndisponivel` se falta a extração de algum capítulo ou um arquivo não confere."""
    capitulos = con.execute(_CAPITULOS, {"item": item_id, "versao": versao_id}).fetchall()
    if not capitulos:
        return None
    faltando = [c["ordem"] for c in capitulos if c["extracao_id"] is None]
    if faltando:
        log.error(
            "lei por capítulos incompleta",
            extra={"item_id": item_id, "versao_id": versao_id, "capitulos": len(capitulos),
                   "sem_extracao": len(faltando), "primeiro_sem_extracao": faltando[0]},
        )  # fmt: skip
        raise TextoIndisponivel("capitulo_sem_extracao")
    paginas: list[PaginaTexto] = []
    for c in capitulos:
        try:
            partes = _paginas(armazenamento, c["texto_sha256"])
        except TextoIndisponivel as erro:
            log.error(
                "texto extraído ausente ou corrompido",
                extra={"item_id": item_id, "extracao_id": c["extracao_id"], "erro": str(erro)},
            )
            raise
        paginas.append(
            PaginaTexto(
                n=len(paginas) + 1,
                texto="\n\n".join(p.texto for p in partes),
                rotulo=_rotulo(c["rotulo"], c["titulo"]),
            )
        )
    # extração de referência (id, método, versão do extrator): a mais recente entre as dos capítulos
    recente = max(capitulos, key=lambda c: c["extracao_id"])
    v = capitulos[0]
    return TextoItem(
        item_id=item_id,
        titulo=item["titulo"],
        fonte_codigo=item["fonte_codigo"],
        fonte_nome=item["fonte_nome"],
        url_fonte=item["url_fonte"],
        extracao_id=recente["extracao_id"],
        origem_texto="capitulos",
        metodo=recente["metodo"],
        extrator_versao=recente["extrator_versao"],
        extraido_em=max(c["criado_em"] for c in capitulos),
        versao=VersaoTexto(
            versao_id=v["versao_id"],
            numero=v["versao_numero"],
            sha256_curto=v["versao_sha256"][:SHA_CURTO],
            capturado_em=v["capturado_em"],
            href_original=origem.href_original(item_id, v["versao_id"]),
        ),
        capitulo=None,
        documento_url=v["documento_url"],
        paginas=paginas,
    )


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
    Sem extração do documento inteiro (versão pedida ou, sem parâmetro, a vigente), a lei inteira montada pelos
    capítulos daquela versão, se houver.

    `None` quando o item não existe ou não há extração com sucesso dele para o pedido (→ 404).
    `TextoIndisponivel` quando o arquivo do texto não pode ser lido ou falta capítulo (→ 404 com log)."""
    item = _item(con, item_id)
    if item is None:
        return None
    if extracao_id is not None:
        e = _por_extracao(con, item_id, extracao_id)
    elif versao_id is not None:
        e = _por_versao(con, item_id, versao_id)
        if e is None:
            return _lei_por_capitulos(con, armazenamento, item_id, item, versao_id)
    else:
        vigente = cpersistencia.extracao_do_item(con, item_id)
        e = _por_extracao(con, item_id, vigente["id"]) if vigente else None
        # texto compilado: os metadados do item não são a lei; a lei inteira vem dos capítulos
        if e is None or e["origem_texto"] == "metadados_item":
            capitulos_de = _versao_com_capitulos(con, item_id)
            if capitulos_de is not None:
                return _lei_por_capitulos(con, armazenamento, item_id, item, capitulos_de)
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
