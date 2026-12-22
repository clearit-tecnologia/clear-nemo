"""Coletor HTML nas listas de legislação da Suframa (decretos e leis), liberadas para o Planalto e o DOU em 22/12/2026.

Fixtures: tabelas reais (`table.plain`: Número | Publicação | Descrição) arquivadas em 21/12/2026 no painel_homolog3,
reduzidas a poucas linhas que cobrem cada tipo de link. O link de cada linha traz só o número ("12.955", " 227" com o
"LC" fora do link) e aponta para planalto.gov.br (com e sem www, http, caixa variável, âncora) ou para in.gov.br (DOU).
Os parâmetros vêm do catálogo (config/fontes.yaml), sem alteração: a rede é simulada por um transporte httpx que
responde pelos hosts reais (nenhuma requisição sai da máquina) e registra cada pedido.
"""

from __future__ import annotations

import dataclasses
from datetime import date, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest

from painel.coleta import catalogo, executor, persistencia
from painel.coleta.parametros import ParametrosHtml
from painel.nucleo import banco as nbanco
from tests.integracao.coleta_aux import CONTATO, ambiente, consulta, fixture, fonte

CATALOGO = Path(__file__).resolve().parents[2] / "config" / "fontes.yaml"
BRASILIA = ZoneInfo("America/Sao_Paulo")
SUFRAMA = "https://www.gov.br/suframa/pt-br/acesso-a-informacao/legislacao"
PLANALTO = "https://www.planalto.gov.br/ccivil_03"
LC214 = f"{PLANALTO}/leis/lcp/lcp214.htm"


def _parametros(codigo: str) -> dict:
    _, efetivos = catalogo.carregar(CATALOGO)
    return efetivos[codigo]


class _Web:
    """gov.br (lista), Planalto (http e sem www redirecionam para https://www) e in.gov.br (não pode ser pedido)."""

    def __init__(self) -> None:
        self.paginas = {
            "/suframa/pt-br/acesso-a-informacao/legislacao/decretos": fixture("portais/suframa_decretos_lista.html"),
            "/suframa/pt-br/acesso-a-informacao/legislacao/leis": fixture("portais/suframa_leis_lista.html"),
        }
        self.pedidos: list[httpx.Request] = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.pedidos.append(req)
        host, caminho = req.url.host, req.url.path
        if host.endswith("in.gov.br"):
            return httpx.Response(599)  # o teste confere que nunca chega aqui
        if caminho == "/robots.txt":
            liberado = httpx.Response(200, text="User-agent: *\nAllow: /\n")
            return liberado if host == "www.gov.br" else httpx.Response(404)  # Planalto: 404 (validação de 20/12)
        if host == "www.gov.br":
            return httpx.Response(200, content=self.paginas[caminho], headers={"Content-Type": "text/html"})
        if req.url.scheme == "http" or host == "planalto.gov.br":
            destino = f"https://www.planalto.gov.br{req.url.raw_path.decode()}"
            return httpx.Response(301, headers={"Location": destino})
        corpo = f"<html><head><title>{caminho}</title></head><body><p>Texto do ato em {caminho}</p></body></html>"
        return httpx.Response(200, content=corpo.encode("cp1252"), headers={"Content-Type": "text/html"})

    def documentos(self) -> list[str]:
        """URLs pedidas fora a lista e o robots.txt."""
        return [str(r.url) for r in self.pedidos if r.url.path != "/robots.txt" and r.url.host != "www.gov.br"]


def _ambiente(banco, tmp_path, web: _Web):
    return dataclasses.replace(ambiente(banco, tmp_path), transporte=httpx.MockTransport(web))


def _conferir(obtidos: dict[str, tuple], esperados: dict[str, tuple]) -> None:
    assert set(obtidos) == set(esperados)
    for url, (inicio, chave, dia) in esperados.items():
        titulo, chave_obtida, dia_obtido = obtidos[url]
        assert titulo.startswith(inicio), (url, titulo)
        assert (chave_obtida, dia_obtido) == (chave, dia), url


def _itens(banco, codigo: str) -> dict[str, tuple]:
    linhas = consulta(
        banco,
        """SELECT o.url, i.titulo, i.chave_canonica, i.publicado_em, i.linha_de_base FROM coleta.ocorrencia o
             JOIN coleta.item i ON i.id = o.item_id WHERE o.fonte_codigo = %s""",
        codigo,
    )
    return {
        r["url"]: (
            r["titulo"],
            None if (r["chave_canonica"] or "sha256:").startswith("sha256:") else r["chave_canonica"],
            r["publicado_em"].astimezone(BRASILIA).date() if r["publicado_em"] else None,
        )
        for r in linhas
    }


DOU_12955 = "http://pesquisa.in.gov.br/imprensa/jsp/visualiza/index.jsp?data=30/04/2026&jornal=515&pagina=2"
DECRETOS = {  # URL do link (sem âncora): (início do título, chave, data da coluna Publicação)
    DOU_12955: (  # título inteiro: o DOU antigo não diz o tipo; na lista de decretos, a regra do visualizador diz
        "Decreto nº 12.955 — Regulamenta a Contribuição Social sobre Bens e Serviços - CBS e dá outras providências.",
        "decreto:12955/2026",
        date(2026, 4, 30),
    ),
    f"{PLANALTO}/_ato2023-2026/2023/decreto/d11623.htm": (
        "Decreto nº 11.623 — Dispõe sobre o Conselho Nacional de Turismo.",
        "decreto:11623/2023",
        date(2023, 8, 1),
    ),
    "https://planalto.gov.br/ccivil_03/_ato2023-2026/2023/decreto/d11435.htm": (
        "Decreto nº 11.435 — Regulamenta a Lei Complementar nº 134,",
        "decreto:11435/2023",  # não a LC 134 citada na descrição
        date(2023, 3, 10),
    ),
    f"{PLANALTO}/_Ato2019-2022/2020/Decreto/D10592.htm": (
        "Decreto nº 10.592 — Regulamenta a Lei nº 11.952,",
        "decreto:10592/2020",
        date(2020, 12, 24),
    ),
    f"{PLANALTO}/_Ato2007-2010/2009/Decreto/D6759.htm": (
        "Decreto nº 6.759 — Regulamenta a administração das atividades aduaneiras",
        "decreto:6759/2009",  # âncora #art820 fora da URL
        date(2009, 2, 5),
    ),
    "http://www.planalto.gov.br/ccivil_03/_ato2004-2006/2006/decreto/d5906.htm": (
        "Decreto nº 5.906 — Regulamenta o art. 4º da Lei nº 11.077,",
        "decreto:5906/2006",
        date(2006, 9, 27),
    ),
    f"{PLANALTO}/dnn/anterior%20a%202000/1995/dnn3581.htm": (
        "Decreto não numerado — Dispõe sobre os pedidos de vista",
        None,  # "Sem número": sem chave (não se inventa)
        date(1995, 12, 8),
    ),
    f"{PLANALTO}/decreto-lei/del1435.htm": (
        "Decreto-Lei nº 1.435 — Altera a redação dos artigos 7º do Decreto-lei nº 288,",
        "decreto-lei:1435/1975",
        date(1975, 12, 16),
    ),
    f"{PLANALTO}/atos/decretos/1967/d61244.html": (
        "Decreto nº 61.244 — Regulamenta o Decreto-Lei nº 288,",
        "decreto:61244/1967",
        date(1967, 8, 28),
    ),
    "http://www.planalto.gov.br/ccivil_03/decreto-lei/del0288.htm": (
        "Decreto-Lei nº 288 — Altera as disposições da Lei nº 3.173",
        "decreto-lei:288/1967",  # não "lei:288/1967"
        date(1967, 2, 28),
    ),
}

DOU_LC227 = "http://pesquisa.in.gov.br/imprensa/jsp/visualiza/index.jsp?data=14/01/2026&jornal=515&pagina=1"
DOU_13969 = "http://www.in.gov.br/web/dou/-/lei-n-13.969-de-26-de-dezembro-de-2019-235661555"
LEIS = {  # URL: (início do título, chave, data)
    DOU_LC227: ("Lei Complementar nº 227 — Institui o Comitê Gestor", "lei-complementar:227/2026", date(2026, 1, 14)),
    f"{PLANALTO}/_ato2023-2026/2025/lei/L15273.htm": (
        "Lei nº 15.273 — Altera a Lei nº 8.256",
        "lei:15273/2025",
        date(2025, 11, 27),
    ),
    LC214: ("Lei Complementar nº 214 — Institui o Imposto sobre Bens", "lei-complementar:214/2025", date(2025, 1, 16)),
    DOU_13969: ("Lei nº 13.969 — Dispõe sobre a política industrial", "lei:13969/2019", date(2019, 12, 27)),
    f"{PLANALTO}/constituicao/Emendas/Emc/emc83.htm": (
        "Emenda Constitucional nº 83 — Acrescenta o art. 92-A",
        "emenda-constitucional:83/2014",
        date(2014, 8, 5),
    ),
    f"{PLANALTO}/constituicao/Emendas/Emc/emc42.htm": (
        "Emenda Constitucional nº 42 — Acrescenta o art. 92 ",
        "emenda-constitucional:42/2003",
        date(2003, 12, 19),
    ),
    f"{PLANALTO}/leis/lcp/lcp134.htm": (
        "Lei Complementar nº 134 — Dispõe sobre a composição",
        "lei-complementar:134/2010",
        date(2010, 1, 14),
    ),
    "http://www.planalto.gov.br/ccivil_03/LEIS/L8387.htm": (
        "Lei nº 8.387 — Dá nova redação",
        "lei:8387/1991",
        date(1991, 12, 30),
    ),
    "http://www.planalto.gov.br/ccivil_03/Decreto-Lei/Del1435.htm": (
        "Decreto-Lei nº 1.435 — Altera a redação",
        "decreto-lei:1435/1975",
        date(1975, 12, 16),
    ),
    f"{PLANALTO}/LEIS/1950-1969/L3173.htm": (
        "Lei nº 3.173 — Lei que cria a Zona Franca de Manaus",
        "lei:3173/1957",
        date(1957, 6, 6),
    ),
}


def test_catalogo_libera_planalto_e_dou_com_ua_compativel():
    for codigo in ("suframa-decretos", "suframa-leis"):
        p = ParametrosHtml.model_validate(_parametros(codigo))
        assert p.dominios_permitidos == ["planalto.gov.br", "in.gov.br"]
        assert p.formato_ua == "navegador_compativel"  # PRESUMIDO(ti-d001-planalto-ua), como no planalto-lc214
        assert p.fuso_data == "America/Sao_Paulo"


def test_decretos_titulo_com_tipo_data_e_chave(banco, tmp_path):
    web = _Web()
    fonte(banco, "suframa-decretos", "html", f"{SUFRAMA}/decretos", parametros=_parametros("suframa-decretos"))
    r = executor.executar(_ambiente(banco, tmp_path, web), "suframa-decretos")
    assert (r.resultado, r.itens_novos) == ("sucesso", len(DECRETOS))
    _conferir(_itens(banco, "suframa-decretos"), DECRETOS)
    # só os atos do Planalto foram pedidos (http e sem www seguem o redirecionamento); nada de in.gov.br, nada das
    # redes sociais, nada da própria página ("Copiar para área de transferência")
    pedidos = web.documentos()
    assert not any("in.gov.br" in u or "facebook" in u or "whatsapp" in u for u in pedidos)
    baixados = {u for u in DECRETOS if u != DOU_12955}
    redirecionados = {u for u in baixados if u.startswith("http://") or "//planalto.gov.br" in u}
    assert len(pedidos) == len(baixados) + len(redirecionados)
    assert set(pedidos) >= baixados
    # formato de UA compatível em toda requisição da fonte, com identificação e contato
    assert all(
        q.headers["user-agent"].startswith("Mozilla/5.0 (compatible; PainelTributarioClearIT/")
        and CONTATO in q.headers["user-agent"]
        for q in web.pedidos
    )
    docs = consulta(banco, "SELECT url FROM coleta.documento")
    assert {d["url"] for d in docs} == baixados  # o DOU entra só com título, data e chave da tabela


def test_leis_tipos_misturados_sem_constituicao(banco, tmp_path):
    web = _Web()
    fonte(banco, "suframa-leis", "html", f"{SUFRAMA}/leis", parametros=_parametros("suframa-leis"))
    r = executor.executar(_ambiente(banco, tmp_path, web), "suframa-leis")
    assert (r.resultado, r.itens_novos) == ("sucesso", len(LEIS))
    _conferir(_itens(banco, "suframa-leis"), LEIS)  # Constituição inteira (constituicao.htm#adct) fora
    pedidos = web.documentos()
    assert not any("in.gov.br" in u or "constituicao.htm" in u or "lcp214" in u for u in pedidos)
    assert all(q.headers["user-agent"].startswith("Mozilla/5.0 (compatible; ") for q in web.pedidos)


def test_lc214_da_lista_de_leis_entra_no_item_do_planalto_lc214(banco, tmp_path):
    """A LC 214 é da fonte planalto-lc214 (texto compilado por capítulo): a lista de leis só acrescenta a ocorrência
    ao mesmo item, pela chave, sem baixar de novo os 5,4 MB nem criar versão do documento fora daquela fonte."""
    web = _Web()
    lc214_v1 = fixture("planalto/lc214_v1.html")
    original = web.__call__

    def planalto(req: httpx.Request) -> httpx.Response:
        if str(req.url) == LC214:
            web.pedidos.append(req)
            return httpx.Response(200, content=lc214_v1, headers={"Content-Type": "text/html"})
        return original(req)

    amb = dataclasses.replace(ambiente(banco, tmp_path), transporte=httpx.MockTransport(planalto))
    fonte(banco, "planalto-lc214", "planalto_capitulos", LC214, trilha="zona_franca",
          parametros={**_parametros("planalto-lc214"), "minimo_caracteres": 100})  # fmt: skip
    assert executor.executar(amb, "planalto-lc214").resultado == "sucesso"
    fonte(banco, "suframa-leis", "html", f"{SUFRAMA}/leis", parametros=_parametros("suframa-leis"))
    assert executor.executar(amb, "suframa-leis").resultado == "sucesso"

    lc = consulta(banco, "SELECT id FROM coleta.item WHERE chave_canonica = 'lei-complementar:214/2025'")
    assert len(lc) == 1
    fontes = consulta(
        banco, "SELECT fonte_codigo FROM coleta.ocorrencia WHERE item_id = %s ORDER BY fonte_codigo", lc[0]["id"]
    )
    assert [f["fonte_codigo"] for f in fontes] == ["planalto-lc214", "suframa-leis"]
    assert [str(q.url) for q in web.pedidos].count(LC214) == 1  # só o planalto-lc214 baixou
    versoes = consulta(
        banco,
        """SELECT c.fonte_codigo FROM coleta.documento_versao dv JOIN coleta.documento d ON d.id = dv.documento_id
             JOIN coleta.captura c ON c.id = dv.captura_id WHERE d.url = %s""",
        LC214,
    )
    assert [v["fonte_codigo"] for v in versoes] == ["planalto-lc214"]
    eventos = consulta(banco, "SELECT payload FROM nucleo.evento WHERE tipo = 'coleta.ocorrencia_adicionada'")
    assert [e["payload"]["fonte_codigo"] for e in eventos] == ["suframa-leis"]


# Parâmetros de 21/12/2026 (só o site da Suframa): a 1ª captura no painel_homolog3 saiu com 0 itens, linha de base.
ANTIGOS = {
    "seletor_conteudo": "#content",
    "regra_chave": "ato",
    "incluir_link": r"^https://www\.gov\.br/suframa/pt-br/(?:acesso-a-informacao/legislacao/decretos/[^?#]+"
    r"|[^?#]+\.(?:pdf|xml|zip)(?:/(?:view|@@download/file))?)$",
    "fuso_data": "America/Sao_Paulo",
}


@pytest.mark.parametrize("refazer", [False, True])
def test_mudanca_de_parametros_exige_refazer_linha_de_base(banco, tmp_path, refazer):
    """A linha de base é por fonte (1ª captura com sucesso ou `painel fontes refazer-linha-de-base`), não por versão
    dos parâmetros. Sem refazer, a página igual não é reavaliada e, quando a Suframa mudar a tabela, os atos antigos
    entrariam como novidade; com o comando antes da coleta, todos entram como linha de base, sem alerta em massa."""
    web = _Web()
    amb = _ambiente(banco, tmp_path, web)
    fonte(banco, "suframa-decretos", "html", f"{SUFRAMA}/decretos", parametros=ANTIGOS)
    r0 = executor.executar(amb, "suframa-decretos")
    assert (r0.resultado, r0.itens_novos) == ("sucesso", 0)
    fonte(
        banco,
        "suframa-decretos",
        "html",
        f"{SUFRAMA}/decretos",
        parametros=_parametros("suframa-decretos"),
        numero=2,
        criado_em=amb.relogio.agora(),
    )  # fmt: skip  (sincronização do catálogo de 22/12)
    amb.relogio.avancar(timedelta(hours=6))
    if refazer:
        with nbanco.conectar(banco.url_app) as con:
            persistencia.refazer_linha_de_base(
                con, "suframa-decretos", ator="teste", justificativa="Planalto/DOU liberados", agora=amb.relogio.agora()
            )
        amb.relogio.avancar(timedelta(minutes=1))
    r1 = executor.executar(amb, "suframa-decretos")
    if not refazer:
        assert (r1.resultado, r1.itens_novos) == ("sem_mudanca", 0)  # página igual: nenhum link reavaliado
        tabela = web.paginas["/suframa/pt-br/acesso-a-informacao/legislacao/decretos"]
        web.paginas["/suframa/pt-br/acesso-a-informacao/legislacao/decretos"] = tabela.replace(
            b"30/04/2026 08h23", b"23/12/2026 10h00"
        )  # qualquer edição da página ("Atualizado em")
        amb.relogio.avancar(timedelta(hours=6))
        r2 = executor.executar(amb, "suframa-decretos")
        assert r2.itens_novos == len(DECRETOS)
        base = consulta(banco, "SELECT DISTINCT linha_de_base FROM coleta.item")
        assert base == [{"linha_de_base": False}]  # o risco: ~60 atos antigos como novidade no feed
        return
    assert (r1.resultado, r1.itens_novos) == ("sucesso", len(DECRETOS))
    assert consulta(banco, "SELECT DISTINCT linha_de_base FROM coleta.item") == [{"linha_de_base": True}]
    conc = consulta(
        banco, "SELECT payload FROM nucleo.evento WHERE tipo = 'coleta.linha_de_base_concluida' ORDER BY id"
    )
    assert [(c["payload"]["itens"], c["payload"]["refeita"]) for c in conc] == [(0, False), (len(DECRETOS), True)]


def test_parametros_de_modelo_validados_na_sincronizacao():
    base = {"seletor_conteudo": "#content"}
    with pytest.raises(ValueError, match="campo desconhecido"):
        ParametrosHtml.model_validate(base | {"modelo_titulo": ["{tipo} {orgao}"]})
    with pytest.raises(ValueError, match="sem `url` nem `texto`"):
        ParametrosHtml.model_validate(base | {"tipos_ato": [{"tipo": "Lei"}]})
    with pytest.raises(ValueError, match="expressão regular inválida"):
        ParametrosHtml.model_validate(base | {"nao_baixar_link": "("})


class _WebComLinkQuebrado(_Web):
    """O Planalto responde 404 para um ato da lista (captura real de 22/12/2026: dnn3581.htm)."""

    def __init__(self, quebrado: str) -> None:
        super().__init__()
        self.quebrado = quebrado

    def __call__(self, req: httpx.Request) -> httpx.Response:
        if req.url.host == "www.planalto.gov.br" and self.quebrado in req.url.path:
            self.pedidos.append(req)
            return httpx.Response(404, text="Not Found")
        return super().__call__(req)


def test_link_quebrado_do_planalto_nao_derruba_a_fonte(banco, tmp_path):
    web = _WebComLinkQuebrado("d11623.htm")
    fonte(banco, "suframa-decretos", "html", f"{SUFRAMA}/decretos", parametros=_parametros("suframa-decretos"))
    r = executor.executar(_ambiente(banco, tmp_path, web), "suframa-decretos")
    assert (r.resultado, r.itens_novos) == ("sucesso", len(DECRETOS))
    quebrado = f"{PLANALTO}/_ato2023-2026/2023/decreto/d11623.htm"
    _conferir(_itens(banco, "suframa-decretos"), DECRETOS)  # o ato do link quebrado fica com o que a lista diz
    docs = {d["url"] for d in consulta(banco, "SELECT url FROM coleta.documento")}
    assert quebrado not in docs and docs  # sem documento só para ele


def test_404_no_proprio_site_continua_falha(banco, tmp_path):
    web = _Web()
    web.paginas = {}  # a lista da Suframa some: falha da fonte, não item sem documento

    def lista_some(req: httpx.Request) -> httpx.Response:
        if req.url.host == "www.gov.br" and req.url.path != "/robots.txt":
            return httpx.Response(404)
        return _Web.__call__(web, req)

    fonte(banco, "suframa-decretos", "html", f"{SUFRAMA}/decretos", parametros=_parametros("suframa-decretos"))
    amb = dataclasses.replace(ambiente(banco, tmp_path), transporte=httpx.MockTransport(lista_some))
    r = executor.executar(amb, "suframa-decretos")
    assert r.resultado == "falha"
