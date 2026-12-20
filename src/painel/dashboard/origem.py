"""Origem de um item normativo (spec 008 CA008-08, ADR-92; T07): as versões arquivadas do documento (hash, data de
captura e o link do original) e o diagnóstico vigente, para a página do item (`/api/itens/{id}`, tela React).

O original é servido por `GET /itens/{id}/versoes/{versao_id}/original` (rota em `web/rotas/original.py`): a versão
tem de ser de um documento do item; tipos que o navegador executaria (HTML, SVG, XML…) vão como anexo com CSP
`sandbox`; só PDF, texto puro e imagens rasterizadas abrem no navegador. Sempre com `nosniff`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

import psycopg

# Tipos que o navegador mostra sem executar código: abrem na aba (inline). O resto vai como anexo, com sandbox.
TIPOS_EXIBIVEIS = frozenset({"application/pdf", "text/plain", "image/png", "image/jpeg", "image/gif", "image/webp"})
CSP_ORIGINAL = "sandbox; default-src 'none'; img-src data:; style-src 'unsafe-inline'"


@dataclass(frozen=True)
class VersaoDocumento:
    versao_id: int
    numero: int
    url: str  # endereço do documento na fonte
    sha256: str
    capturado_em: datetime
    tipo_mime: str | None
    tamanho: int | None
    href_original: str
    # visualizador do texto extraído desta versão na SPA (None: sem extração do documento nem lei inteira por capítulos)
    texto_href: str | None = None

    @property
    def exibivel(self) -> bool:
        return exibivel(self.tipo_mime)


@dataclass(frozen=True)
class DiagnosticoItem:
    diagnostico_id: str
    estado_revisao: str | None
    href: str


@dataclass(frozen=True)
class OrigemItem:
    versoes: list[VersaoDocumento]  # a mais recente primeiro
    diagnostico: DiagnosticoItem | None


def tipo_base(tipo_mime: str | None) -> str:
    return (tipo_mime or "").split(";", 1)[0].strip().lower()


def exibivel(tipo_mime: str | None) -> bool:
    """Abre na aba só o que o navegador não executa; HTML de portal nunca roda na origem do painel (ADR-92)."""
    return tipo_base(tipo_mime) in TIPOS_EXIBIVEIS


def href_original(item_id: str, versao_id: int) -> str:
    return f"/itens/{item_id}/versoes/{versao_id}/original"


def texto_href(item_id: str, versao_id: int | None = None) -> str:
    """Visualizador do texto extraído na SPA (`/itens/{id}/texto`); o front acrescenta o prefixo `/app`."""
    return f"/itens/{item_id}/texto" + (f"?versao={versao_id}" if versao_id is not None else "")


# Extração com sucesso equivalente ao capítulo `cv` (do documento `dv`): a do próprio capítulo ou a de um capítulo
# de outra versão do MESMO documento com o mesmo rótulo e o mesmo texto normalizado (capítulo inalterado não é
# extraído de novo: `classificacao.tarefas.SQL_CAPITULOS_SEM_EXTRACAO`; a base do chatbot faz o mesmo).
EXTRACAO_DO_CAPITULO = """
SELECT e.id, e.texto_sha256, e.metodo, e.extrator_versao, e.criado_em
  FROM classificacao.extracao e
  JOIN coleta.capitulo_versao c2 ON c2.id = e.capitulo_versao_id
  JOIN coleta.documento_versao d2 ON d2.id = c2.documento_versao_id
 WHERE e.resultado = 'sucesso' AND e.texto_sha256 IS NOT NULL
   AND d2.documento_id = dv.documento_id AND c2.rotulo = cv.rotulo AND c2.hash_normalizado = cv.hash_normalizado"""

# A lei inteira da versão sai dos capítulos quando ela tem capítulos e TODOS têm extração equivalente
# (`dashboard.texto`: capítulo faltando → 404; o link só aparece quando o texto abre inteiro).
LEI_POR_CAPITULOS = f"""
(EXISTS (SELECT 1 FROM coleta.capitulo_versao cv WHERE cv.documento_versao_id = dv.id)
 AND NOT EXISTS (SELECT 1 FROM coleta.capitulo_versao cv
                  WHERE cv.documento_versao_id = dv.id AND NOT EXISTS ({EXTRACAO_DO_CAPITULO})))"""

_VERSOES = f"""
SELECT dv.id AS versao_id, dv.numero, d.url, dv.sha256, dv.capturado_em, a.tipo_mime, a.tamanho, a.nome_original,
       (EXISTS (SELECT 1 FROM classificacao.extracao e
                 WHERE e.documento_versao_id = dv.id AND e.capitulo_versao_id IS NULL
                   AND e.resultado = 'sucesso' AND e.texto_sha256 IS NOT NULL)
        OR {LEI_POR_CAPITULOS}) AS tem_texto
  FROM coleta.documento d
  JOIN coleta.documento_versao dv ON dv.documento_id = d.id
  LEFT JOIN nucleo.arquivo a ON a.sha256 = dv.sha256
 WHERE d.item_id = %(item)s"""


def versoes(con: psycopg.Connection, item_id: str) -> list[VersaoDocumento]:
    linhas = con.execute(
        f"{_VERSOES} ORDER BY dv.capturado_em DESC, dv.numero DESC, dv.id DESC", {"item": item_id}
    ).fetchall()
    return [
        VersaoDocumento(
            versao_id=r["versao_id"],
            numero=r["numero"],
            url=r["url"],
            sha256=r["sha256"],
            capturado_em=r["capturado_em"],
            tipo_mime=r["tipo_mime"],
            tamanho=r["tamanho"],
            href_original=href_original(item_id, r["versao_id"]),
            texto_href=texto_href(item_id, r["versao_id"]) if r["tem_texto"] else None,
        )
        for r in linhas
    ]


def versao_do_item(con: psycopg.Connection, item_id: str, versao_id: int) -> dict[str, Any] | None:
    """A versão só se for de um documento deste item (senão None → 404: nada de ler arquivo de outro item)."""
    return con.execute(f"{_VERSOES} AND dv.id = %(versao)s", {"item": item_id, "versao": versao_id}).fetchone()


def diagnostico(con: psycopg.Connection, item_id: str) -> DiagnosticoItem | None:
    """O diagnóstico vigente do item (005), com o estado da revisão (006); o link é a tela da revisão."""
    r = con.execute(
        """SELECT v.diagnostico_id, s.estado_revisao
             FROM diagnostico.vigente v JOIN diagnostico.situacao s ON s.pedido_id = v.pedido_id
            WHERE v.item_id = %s""",
        (item_id,),
    ).fetchone()
    if r is None:
        return None
    return DiagnosticoItem(str(r["diagnostico_id"]), r["estado_revisao"], f"/revisao/{r['diagnostico_id']}")


def origem(con: psycopg.Connection, item_id: str) -> OrigemItem:
    return OrigemItem(versoes=versoes(con, item_id), diagnostico=diagnostico(con, item_id))
