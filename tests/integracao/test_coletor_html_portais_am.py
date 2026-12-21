"""Coletor HTML nos portais da Sefaz-AM e da Suframa (homologação de 20/12/2026, aba Governo do feed).

Antes: na Sefaz-AM todo link do `body` virava item (Fale Conosco, Mapa do Site, /submenu/..., Carta de Serviços,
a home); na Suframa ainda passavam links fora dos contêineres conhecidos; e nenhum item HTML tinha data. Agora:
`incluir_link` (lista de permissão de URL) deixa só as notícias/atos e `seletor_data` / a página do ato dão o
`publicado_em` (sem fuso = `fuso_data`; só data = meia-noite).
"""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from painel.coleta import executor
from tests.integracao.coleta_aux import ambiente, consulta, fixture, fonte
from tests.servidor_falso import RespostaFalsa

MANAUS = ZoneInfo("America/Manaus")
BRASILIA = ZoneInfo("America/Sao_Paulo")

SEFAZ = "/noticias"
SUFRAMA = "/suframa/pt-br/assuntos/noticias"
ATOS = "/suframa/pt-br/composicao/cas/resolucoes-do-cas"

LISTA_ATOS = f"""<html><head><title>Resoluções do CAS</title></head><body><div id="content">
<h1 class="documentFirstHeading">Resoluções do CAS</h1>
<div class="social-links"><a href="{ATOS}" title="Copiar para área de transferência">Copiar</a></div>
<div id="content-core"><p>Resoluções aprovadas pelo Conselho de Administração, em ordem decrescente de data de
publicação, com a íntegra de cada ato e os anexos técnicos correspondentes.</p><ul>
<li><a href="{ATOS}/resolucao-9-2026">Resolução nº 9, de 3 de março de 2026</a></li>
<li><a href="/suframa/pt-br/arquivos/cas/resolucao-8-2026.pdf">Resolução nº 8, de 2 de fevereiro de 2026</a></li>
<li><a href="/suframa/pt-br/institucional/quem-e-quem">Quem é quem</a></li>
<li><a href="/suframa/pt-br/canais_atendimento/ouvidoria">Ouvidoria</a></li>
<li><a href="https://www.planalto.gov.br/ccivil_03/decreto/d9999.htm">Decreto 9.999</a></li>
</ul></div></div></body></html>"""


def _itens(banco) -> dict[str, dict]:
    linhas = consulta(
        banco,
        """SELECT o.url, i.titulo, i.publicado_em, o.publicado_em AS ocorrencia_em FROM coleta.ocorrencia o
             JOIN coleta.item i ON i.id = o.item_id""",
    )
    return {"/" + r["url"].split("/", 3)[3]: r for r in linhas}


def _captura(banco) -> dict:
    return consulta(banco, "SELECT publicado_em, metadados FROM coleta.captura ORDER BY id DESC LIMIT 1")[0]


def test_sefaz_am_so_noticias_com_data_da_lista(banco, servidor, tmp_path):
    s = servidor()
    s.definir("/robots.txt", "User-agent: *\nAllow: /\n")
    s.definir(SEFAZ, fixture("portais/sefaz_am_lista.html"))
    fonte(banco, "sefaz-am-noticias", "html", s.url(SEFAZ) + "?page=0", parametros={"seletor_conteudo": "body",
          "baixar_anexos": False, "incluir_link": r"/noticias/\d+/?$", "seletor_data": "time",
          "fuso_data": "America/Manaus"})  # fmt: skip
    assert executor.executar(ambiente(banco, tmp_path), "sefaz-am-noticias").resultado == "sucesso"
    itens = _itens(banco)
    assert set(itens) == {"/noticias/90003", "/noticias/90002", "/noticias/90001"}  # nada de menu/rodapé/atalhos
    assert itens["/noticias/90003"]["titulo"] == "Sefaz-AM divulga calendário de adaptação à Reforma Tributária"
    assert {u: i["publicado_em"] for u, i in itens.items()} == {
        "/noticias/90003": datetime(2026, 12, 17, tzinfo=MANAUS),
        "/noticias/90002": datetime(2026, 12, 4, tzinfo=MANAUS),
        "/noticias/90001": datetime(2026, 11, 28, tzinfo=MANAUS),
    }
    assert all(i["ocorrencia_em"] == i["publicado_em"] for i in itens.values())
    cap = _captura(banco)
    assert cap["publicado_em"] == datetime(2026, 12, 17, tzinfo=MANAUS)  # a mais recente da lista, como no rss
    # quebra silenciosa: a contagem continua sobre todos os links do mesmo site (histórico comparável)
    assert cap["metadados"]["total_candidatos"] > 10
    pedidos = [q.caminho for q in s.requisicoes]
    assert not any(c.startswith(("/fale-conosco", "/submenu", "/noticias/9")) for c in pedidos)  # baixar_anexos=False


def test_suframa_noticias_so_a_noticia_com_data(banco, servidor, tmp_path):
    s = servidor()
    s.definir("/robots.txt", "User-agent: *\nAllow: /\n")
    s.definir(SUFRAMA, fixture("portais/suframa_noticias_lista.html"))
    fonte(banco, "suframa-noticias", "html", s.url(SUFRAMA), parametros={"seletor_conteudo": "#content",
          "baixar_anexos": False, "regra_chave": "ato", "minimo_caracteres": 100,
          "incluir_link": r"/suframa/pt-br/assuntos/noticias/[^/?#]+/?$", "seletor_data": ".data",
          "fuso_data": "America/Sao_Paulo"})  # fmt: skip
    assert executor.executar(ambiente(banco, tmp_path), "suframa-noticias").resultado == "sucesso"
    itens = _itens(banco)
    base = f"{SUFRAMA}/"
    assert set(itens) == {
        base + "comite-fecha-o-ano-com-credenciamentos",
        base + "cas-atualiza-normas-para-a-reforma-tributaria",
    }  # sem tags ("ZFM", "Sibéria"), paginação ("6", "Próximo"), "Mais notícias", eventos nem a própria lista
    assert sorted(i["titulo"] for i in itens.values()) == [
        "CAS atualiza normas de análise de projetos industriais para a Reforma Tributária",
        "Comitê fecha o ano com credenciamentos e atualizações de normativos",
    ]
    assert itens[base + "comite-fecha-o-ano-com-credenciamentos"]["publicado_em"] == datetime(
        2026, 12, 17, tzinfo=BRASILIA
    )
    assert itens[base + "cas-atualiza-normas-para-a-reforma-tributaria"]["publicado_em"] == datetime(
        2026, 12, 15, tzinfo=BRASILIA
    )


def test_suframa_atos_so_documentos_com_data_da_pagina(banco, servidor, tmp_path):
    s = servidor()
    s.definir("/robots.txt", "User-agent: *\nAllow: /\n")
    s.definir(ATOS, LISTA_ATOS)
    s.definir(f"{ATOS}/resolucao-9-2026", fixture("portais/suframa_ato_pagina.html"))
    s.definir(
        "/suframa/pt-br/arquivos/cas/resolucao-8-2026.pdf",
        RespostaFalsa(200, b"%PDF-1.7 resolucao 8", {"Content-Type": "application/pdf"}),
    )
    fonte(banco, "suframa-resolucoes-cas", "html", s.url(ATOS), parametros={"seletor_conteudo": "#content",
          "regra_chave": "ato", "minimo_caracteres": 100, "fuso_data": "America/Sao_Paulo",
          "incluir_link": rf"{ATOS}/[^?#]+$|/suframa/pt-br/[^?#]+\.(?:pdf|xml|zip)$"})  # fmt: skip
    assert executor.executar(ambiente(banco, tmp_path), "suframa-resolucoes-cas").resultado == "sucesso"
    itens = _itens(banco)
    assert set(itens) == {f"{ATOS}/resolucao-9-2026", "/suframa/pt-br/arquivos/cas/resolucao-8-2026.pdf"}
    pagina = itens[f"{ATOS}/resolucao-9-2026"]
    # "Publicado em 03/03/2026 16h16" (não o "Atualizado em"), horário de Brasília
    assert pagina["publicado_em"] == datetime(2026, 3, 3, 16, 16, tzinfo=BRASILIA)
    assert itens["/suframa/pt-br/arquivos/cas/resolucao-8-2026.pdf"]["publicado_em"] is None  # PDF: sem data
    pedidos = [q.caminho for q in s.requisicoes]
    assert not any("quem-e-quem" in c or "ouvidoria" in c for c in pedidos)  # nem chegou a pedir
