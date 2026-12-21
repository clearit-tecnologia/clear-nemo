"""Coletor HTML nas listas do CGIBS (validação de 20/12/2026, docs/validacao-fontes.md).

Fixtures: HTML público de https://cgibs.gov.br capturado em 20/12/2026 e reduzido (parte dos painéis). Os parâmetros
vêm do próprio catálogo (config/fontes.yaml), para o teste quebrar se o seletor do catálogo deixar de servir.
Portal Matriz (PROCERGS), sem <main>: cada ato é um painel de acordeão em `.artigo__texto`, com o PDF em
/upload/arquivos/ e a linha "Publicada e disponibilizada no site do CGIBS em dd/mm/aaaa". Desde 21/12/2026 o painel é
o item da lista (`seletor_item: ".panel"`): título oficial do `.panel-title` (sem o "<small>(.pdf ...)</small>"),
chave de ato por ele e data do próprio painel.
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from painel.coleta import catalogo, executor
from tests.integracao.coleta_aux import ambiente, consulta, fixture, fonte
from tests.servidor_falso import RespostaFalsa

CATALOGO = Path(__file__).resolve().parents[2] / "config" / "fontes.yaml"
MANAUS = ZoneInfo("America/Manaus")
_HREF = re.compile(rb'href="(/upload/arquivos/[^"]+)"')


def _parametros(codigo: str) -> dict:
    _, efetivos = catalogo.carregar(CATALOGO)
    return efetivos[codigo]


def _montar(servidor, caminho: str, pagina: str):
    s = servidor()
    s.definir("/robots.txt", "User-agent: *\nAllow: /\n")
    html = fixture(f"portais/{pagina}")
    s.definir(caminho, html)
    for href in {h.decode() for h in _HREF.findall(html)}:
        tipo = "application/zip" if href.endswith(".zip") else "application/pdf"
        s.definir(href, RespostaFalsa(200, f"%PDF-1.4 {href}".encode(), {"Content-Type": tipo}))
    return s


def _itens(banco) -> dict[str, dict]:
    linhas = consulta(
        banco,
        """SELECT o.url, i.titulo, i.chave_canonica, i.publicado_em FROM coleta.ocorrencia o
             JOIN coleta.item i ON i.id = o.item_id""",
    )
    return {r["url"].rsplit("/", 1)[1]: r for r in linhas}


def _dia(item: dict) -> date | None:
    return item["publicado_em"].astimezone(MANAUS).date() if item["publicado_em"] else None


def test_resolucoes_cgibs_so_atos_com_titulo_chave_e_data(banco, servidor, tmp_path):
    s = _montar(servidor, "/resolucoes", "cgibs_resolucoes_lista.html")
    fonte(banco, "cgibs-resolucoes", "html", s.url("/resolucoes"), parametros=_parametros("cgibs-resolucoes"))
    r = executor.executar(ambiente(banco, tmp_path), "cgibs-resolucoes")
    assert (r.resultado, r.itens_novos) == ("sucesso", 15)
    itens = _itens(banco)
    assert len(itens) == 15  # a Resolução nº 1 aparece em dois painéis com o mesmo PDF: um item só
    assert all(i["publicado_em"] is not None for i in itens.values())
    # navegação, breadcrumb, "Termos de Uso" e PROCERGS ficam fora: só os PDFs dos atos foram pedidos
    pedidos = {q.caminho for q in s.requisicoes} - {"/robots.txt", "/resolucoes"}
    assert pedidos and all(c.startswith("/upload/arquivos/") for c in pedidos)

    r1 = itens["27102250-resoluc-a-o-csibs-n-1-de-23-de-fevereiro-de-2026-assinatura.pdf"]
    assert (r1["titulo"], r1["chave_canonica"], _dia(r1)) == (
        "RESOLUÇÃO CGIBS Nº 1, DE 23 DE FEVEREIRO DE 2026",  # `.panel-title` (o link dizia "de 2026")
        "resolucao-cgibs:1/2026",
        date(2026, 2, 25),  # "Publicada e disponibilizada no site do CGIBS em 25/02/2026"
    )
    r6 = itens["30084927-res-cgibs-n-6-30-abr-2026-regulamenta-o-ibs.pdf"]
    assert (r6["titulo"], r6["chave_canonica"], _dia(r6)) == (
        "RESOLUÇÃO CGIBS Nº 6, DE 30 DE ABRIL DE 2026",  # o `.panel-title`; o texto do link trazia "- Regulamento ..."
        "resolucao-cgibs:6/2026",
        date(2026, 4, 30),
    )
    r7 = itens["15121804-19123917-2026-05-18-min-resoluc-ao-diretrizes-orc-amento-cg-ct-tes-alterada-versa-o3-2-l.pdf"]
    assert (r7["chave_canonica"], _dia(r7)) == ("resolucao-cgibs:7/2026", date(2026, 6, 15))  # republicada
    r12 = itens["20110450-resolucao-cgibs-n-12-de-17-de-julho-de-2026-diretrizes-para-elaboracao-do-orcamento-do"
                "-cgibs-2027.pdf"]  # fmt: skip
    assert r12["chave_canonica"] == "resolucao-cgibs:12/2026"
    r24 = itens["02165955-resolucao-cgibs-n-24-2026.pdf"]  # link "Resolucao CGIBS n 24 2026 (.pdf 502,80 KBytes)"
    assert (r24["titulo"], r24["chave_canonica"], _dia(r24)) == (
        "RESOLUÇÃO CGIBS Nº 24, DE 02 DE DEZEMBRO DE 2026",
        "resolucao-cgibs:24/2026",
        date(2026, 12, 2),
    )
    assert all(i["chave_canonica"].startswith("resolucao-cgibs:") for i in itens.values())
    assert not any("KBytes" in i["titulo"] for i in itens.values())


TC = "ATO TÉCNICO CONJUNTO RFB/SUFIS/CGIBS/DIRETORIA-EXECUTIVA"
CHAVE_TC = "ato-tecnico-conjunto-rfb-sufis-cgibs-diretoria-executiva"


@pytest.mark.parametrize(
    ("codigo", "caminho", "pagina", "esperado"),
    [
        (
            "cgibs-atos-conjuntos",
            "/atos-conjuntos",
            "cgibs_atos_conjuntos_lista.html",
            {  # arquivo: (título, chave, data do painel)
                "09104120-ato-conjunto-rfb-cgibs-n-1-de-22-de-dezembro-de-2025.pdf": (
                    "ATO CONJUNTO RFB/CGIBS Nº 1, DE 22 DE DEZEMBRO DE 2025",
                    "ato-conjunto-rfb-cgibs:1/2025",
                    date(2025, 12, 23),  # "Publicado somente no DOU em 23/12/2025"
                ),
                "03111600-ato-conjunto-rfb-e-cibs-2827-05-29-assinado.pdf": (
                    "ATO CONJUNTO RFB/CGIBS Nº 2, DE 27 DE MAIO DE 2026",
                    "ato-conjunto-rfb-cgibs:2/2026",
                    date(2026, 6, 3),
                ),
                "31091735-20260730-16h30-ato-conjunto-rfb-cgibs-na-c2-ba-4-260731-090909.pdf": (
                    "ATO CONJUNTO RFB/CGIBS Nº 4, DE 30 DE JULHO DE 2026",
                    "ato-conjunto-rfb-cgibs:4/2026",
                    date(2026, 7, 31),
                ),
                "28193542-ade-rfb-cgibs-n-6-28-8-2026-com-paragrafo-unico-assinado.pdf": (
                    "ATO CONJUNTO RFB/CGIBS Nº 6, DE 28 DE AGOSTO DE 2026",
                    "ato-conjunto-rfb-cgibs:6/2026",
                    date(2026, 8, 28),
                ),
                "17142125-ato-conjunto-rfb-cgibs-18-15-12-dou-1.pdf": (
                    "ATO CONJUNTO RFB/CGIBS Nº 18, DE 15 DE DEZEMBRO DE 2026",
                    "ato-conjunto-rfb-cgibs:18/2026",
                    date(2026, 12, 17),
                ),
            },
        ),
        (
            "cgibs-atos-tecnicos-conjuntos",
            "/atos-tecnicos-conjuntos",
            "cgibs_atos_tecnicos_conjuntos_lista.html",
            {
                "01153321-am-ato-tecnico-conjunto-rfb-e-cgibs-ratificacao-nts-dfes-revisao-assinado.pdf": (
                    "ATO TÉCNICO CONJUNTO RFB/CGIBS Nº 1, DE 31 DE JULHO DE 2026",
                    "ato-tecnico-conjunto-rfb-cgibs:1/2026",
                    date(2026, 8, 1),
                ),
                "24185346-20260821-ato-tecnico-conjunto-n-2-assinado-cgibs.pdf": (
                    "ATO TÉCNICO CONJUNTO RFB/CGIBS Nº 2, DE 21 DE AGOSTO DE 2026",
                    "ato-tecnico-conjunto-rfb-cgibs:2/2026",
                    date(2026, 8, 24),
                ),
                # painel com o ato e o ZIP das notas técnicas: o 1º documento é o ato (título e chave do painel); o
                # ZIP leva "título — texto do link", a mesma data e nenhuma chave de ato (não se funde com o PDF)
                "01174325-ato-tecnico-conjunto-13-2026-dfes-nfse-dere.pdf": (
                    f"{TC} Nº 13, DE 30 DE NOVEMBRO DE 2026",
                    f"{CHAVE_TC}:13/2026",
                    date(2026, 12, 2),
                ),
                "03140428-acesse-as-nts-do-ato-tecnico-conjunto-13-2026-cgibs-rfb-dfes-nfse.zip": (
                    f"{TC} Nº 13, DE 30 DE NOVEMBRO DE 2026 — Acesse as NTS do Ato Tecnico Conjunto 13 2026 CGIBS RFB"
                    " DFes NFSe",
                    None,
                    date(2026, 12, 2),
                ),
                "05073640-ato-tecnico-conjunto-atc-14.pdf": (
                    f"{TC} Nº 14, DE 03 DE DEZEMBRO DE 2026",
                    f"{CHAVE_TC}:14/2026",
                    date(2026, 12, 5),
                ),
                "05073729-acesse-as-nts-do-ato-tecnico-conjunto-14-2026-cgibs.zip": (
                    f"{TC} Nº 14, DE 03 DE DEZEMBRO DE 2026 — Acesse as NTS do Ato Tecnico Conjunto 14 2026 CGIBS",
                    None,
                    date(2026, 12, 5),
                ),
            },
        ),
    ],
)
def test_atos_cgibs_titulo_chave_e_data_por_painel(banco, servidor, tmp_path, codigo, caminho, pagina, esperado):
    """Ativas desde 21/12/2026: o texto do link é o nome do arquivo, mas o título oficial está no `.panel-title`."""
    s = _montar(servidor, caminho, pagina)
    fonte(banco, codigo, "html", s.url(caminho), parametros=_parametros(codigo))
    r = executor.executar(ambiente(banco, tmp_path), codigo)
    assert (r.resultado, r.itens_novos) == ("sucesso", len(esperado))
    obtido = {
        u: (i["titulo"], None if i["chave_canonica"].startswith("sha256:") else i["chave_canonica"], _dia(i))
        for u, i in _itens(banco).items()
    }
    assert obtido == esperado


def test_comunicados_cgibs_lista_por_javascript_e_conteudo_curto(banco, servidor, tmp_path):
    """A lista de comunicados (e a de documentos técnicos) vem de um serviço chamado por JavaScript: o HTML da
    página traz `.artigo__texto` vazio, e o coletor falha em vez de registrar uma lista vazia."""
    s = _montar(servidor, "/comunicados-oficiais", "cgibs_comunicados_lista.html")
    fonte(banco, "cgibs-comunicados", "html", s.url("/comunicados-oficiais"),
          parametros=_parametros("cgibs-comunicados"))  # fmt: skip
    r = executor.executar(ambiente(banco, tmp_path), "cgibs-comunicados")
    assert (r.resultado, r.tipo_falha) == ("falha", "conteudo_curto")
