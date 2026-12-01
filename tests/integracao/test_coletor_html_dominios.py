"""Coletor HTML: links de outros domínios (ex.: "compartilhar no Facebook") não são seguidos, e robots.txt de
terceiro nunca suspende a fonte (incidente da Suframa, D001-17)."""

from painel.coleta import executor
from tests.integracao.coleta_aux import ambiente, consulta, fonte
from tests.servidor_falso import RespostaFalsa

_PDF = {"Content-Type": "application/pdf"}


def _pagina(terceiro: str) -> bytes:
    return (
        "<html><body><main><h1>Resoluções</h1>"
        + "<p>Texto da página de resoluções com conteúdo suficiente para passar do mínimo. </p>" * 4
        + '<a href="/arquivos/resolucao-1-2026.pdf">Resolução nº 1/2026</a>'
        + f'<a href="{terceiro}/sharer.php?u=x">Compartilhar no Facebook</a>'
        + '<a href="https://www.facebook.com/sharer.php?u=x">Facebook</a>'
        + "</main></body></html>"
    ).encode()


def _montar(servidor):
    fonte_srv = servidor()  # 127.0.0.1
    terceiro = servidor("localhost")  # outro host
    terceiro.definir("/robots.txt", "User-agent: *\nDisallow: /sharer.php\n")
    terceiro.definir("/arquivos/anexo-2026.pdf", RespostaFalsa(200, b"%PDF-1.7 anexo terceiro", _PDF))
    fonte_srv.definir("/robots.txt", "User-agent: *\nAllow: /\n")
    fonte_srv.definir("/resolucoes", _pagina(terceiro.base))
    fonte_srv.definir("/arquivos/resolucao-1-2026.pdf", RespostaFalsa(200, b"%PDF-1.7 resolucao 1", _PDF))
    return fonte_srv, terceiro


def _estado(banco) -> str:
    return consulta(banco, "SELECT estado FROM coleta.fonte_saude")[0]["estado"]


def test_link_externo_ignorado_sem_requisicao_e_anexo_do_mesmo_site_arquivado(banco, servidor, tmp_path):
    s, terceiro = _montar(servidor)
    fonte(banco, "suframa-teste", "html", s.url("/resolucoes"), parametros={"seletor_conteudo": "main"})
    r = executor.executar(ambiente(banco, tmp_path), "suframa-teste")
    assert (r.resultado, r.itens_novos) == ("sucesso", 1)
    assert terceiro.requisicoes == []  # nem robots.txt nem sharer.php
    assert _estado(banco) != "suspensa"
    urls = [d["url"] for d in consulta(banco, "SELECT url FROM coleta.documento")]
    assert urls == [s.url("/arquivos/resolucao-1-2026.pdf")]
    assert consulta(banco, "SELECT count(*) AS n FROM coleta.documento_versao WHERE sha256 IS NOT NULL")[0]["n"] == 1


def test_robots_de_terceiro_permitido_descarta_o_link_sem_suspender(banco, servidor, tmp_path):
    s, terceiro = _montar(servidor)
    pagina = _pagina(terceiro.base).replace(
        b"</main>", f'<a href="{terceiro.base}/arquivos/anexo-2026.pdf">Anexo oficial</a></main>'.encode()
    )
    s.definir("/resolucoes", pagina)
    params = {"seletor_conteudo": "main", "dominios_permitidos": ["localhost"]}
    fonte(banco, "suframa-teste", "html", s.url("/resolucoes"), parametros=params)
    r = executor.executar(ambiente(banco, tmp_path), "suframa-teste")
    assert r.resultado == "sucesso" and r.tipo_falha is None
    assert _estado(banco) != "suspensa"
    assert "/sharer.php?u=x" not in terceiro.caminhos()  # robots.txt de terceiro proíbe: nenhuma requisição
    urls = sorted(d["url"] for d in consulta(banco, "SELECT url FROM coleta.documento"))
    assert urls == sorted([s.url("/arquivos/resolucao-1-2026.pdf"), terceiro.url("/arquivos/anexo-2026.pdf")])
    tipos = {e["tipo"] for e in consulta(banco, "SELECT tipo FROM nucleo.evento")}
    assert "seguranca.acesso_bloqueado" not in tipos


def test_robots_do_proprio_site_continua_suspendendo(banco, servidor, tmp_path):
    s, _ = _montar(servidor)
    s.definir("/robots.txt", "User-agent: *\nDisallow: /arquivos/\n")
    fonte(banco, "suframa-teste", "html", s.url("/resolucoes"), parametros={"seletor_conteudo": "main"})
    r = executor.executar(ambiente(banco, tmp_path), "suframa-teste")
    assert r.tipo_falha == "robots"
    assert _estado(banco) == "suspensa"
