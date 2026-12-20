import hashlib
import json

from painel.coleta import executor
from tests.integracao.coleta_aux import ambiente, consulta, fixture, fonte
from tests.servidor_falso import RespostaFalsa

PARAMS = {"seletor_conteudo": "main", "regra_chave": "ato", "filtro_link": r"\.pdf$"}


def _montar(servidor, pagina="portais/cgibs_resolucoes_v1.html"):
    s = servidor()
    s.definir("/robots.txt", "User-agent: *\nAllow: /\n")
    s.definir("/resolucoes", fixture(pagina))
    for n in (4, 5, 6):
        s.definir(
            f"/arquivos/resolucao-cgibs-{n}-2026.pdf",
            RespostaFalsa(200, f"%PDF-1.7 resolucao {n}".encode(), {"Content-Type": "application/pdf"}),
        )
    return s


def test_registro_da_captura_e_arquivamento_com_hash(banco, servidor, tmp_path):
    s = _montar(servidor)
    fonte(banco, "cgibs-resolucoes", "html", s.url("/resolucoes"), parametros=PARAMS)
    amb = ambiente(banco, tmp_path)
    r = executor.executar(amb, "cgibs-resolucoes")
    assert (r.resultado, r.itens_novos) == ("sucesso", 2)
    cap = consulta(banco, "SELECT * FROM coleta.captura")[0]
    assert cap["url"] == s.url("/resolucoes") and cap["hash_normalizado"] and cap["capturada_em"]
    assert cap["conteudo_sha256"]  # página da fonte oficial arquivada
    itens = consulta(
        banco,
        """SELECT i.chave_canonica, i.linha_de_base, dv.sha256, dv.numero
                               FROM coleta.item i JOIN coleta.documento d ON d.item_id = i.id
                               JOIN coleta.documento_versao dv ON dv.documento_id = d.id ORDER BY 1""",
    )
    assert [i["chave_canonica"] for i in itens] == ["resolucao-cgibs:4/2026", "resolucao-cgibs:5/2026"]
    for i in itens:
        caminho = amb.armazenamento.caminho(i["sha256"])
        assert hashlib.sha256(caminho.read_bytes()).hexdigest() == i["sha256"]
        assert i["numero"] == 1 and i["linha_de_base"] is True


def test_sem_mudanca_e_link_novo(banco, servidor, tmp_path):
    s = _montar(servidor)
    fonte(banco, "cgibs-resolucoes", "html", s.url("/resolucoes"), parametros=PARAMS)
    amb = ambiente(banco, tmp_path)
    executor.executar(amb, "cgibs-resolucoes")
    r2 = executor.executar(amb, "cgibs-resolucoes")
    assert (r2.resultado, r2.itens_novos) == ("sem_mudanca", 0)
    s.definir("/resolucoes", fixture("portais/cgibs_resolucoes_v2.html"))
    r3 = executor.executar(amb, "cgibs-resolucoes")
    assert (r3.resultado, r3.itens_novos) == ("sucesso", 1)
    novo = consulta(banco, "SELECT * FROM coleta.item WHERE chave_canonica = 'resolucao-cgibs:6/2026'")[0]
    assert novo["linha_de_base"] is False
    criados = consulta(banco, "SELECT count(*) AS n FROM nucleo.evento WHERE tipo = 'coleta.item_criado'")[0]["n"]
    assert criados == 3


def test_horario_de_acesso_no_rodape_nao_gera_falso_positivo(banco, servidor, tmp_path):
    s = _montar(servidor)
    fonte(banco, "cgibs-resolucoes", "html", s.url("/resolucoes"), parametros=PARAMS)
    amb = ambiente(banco, tmp_path)
    executor.executar(amb, "cgibs-resolucoes")
    s.definir("/resolucoes", fixture("portais/cgibs_resolucoes_v1.html").replace(b"10:31", b"17:45"))
    assert executor.executar(amb, "cgibs-resolucoes").resultado == "sem_mudanca"


def test_nova_versao_do_pdf_na_mesma_url(banco, servidor, tmp_path):
    s = _montar(servidor)
    fonte(banco, "cgibs-resolucoes", "html", s.url("/resolucoes"), parametros=PARAMS)
    amb = ambiente(banco, tmp_path)
    executor.executar(amb, "cgibs-resolucoes")
    v1 = consulta(
        banco,
        "SELECT sha256 FROM coleta.documento_versao dv JOIN coleta.documento d ON d.id = "
        "dv.documento_id WHERE d.url LIKE '%%-5-2026.pdf'",
    )[0]["sha256"]
    s.definir(
        "/arquivos/resolucao-cgibs-5-2026.pdf",
        RespostaFalsa(200, b"%PDF-1.7 resolucao 5 RETIFICADA", {"Content-Type": "application/pdf"}),
    )
    amb.relogio.avancar(__import__("datetime").timedelta(hours=25))
    r = executor.executar(amb, "cgibs-resolucoes")
    assert r.resultado == "sucesso" and r.itens_novos == 0
    versoes = consulta(
        banco,
        "SELECT dv.numero, dv.sha256 FROM coleta.documento_versao dv JOIN coleta.documento d "
        "ON d.id = dv.documento_id WHERE d.url LIKE '%%-5-2026.pdf' ORDER BY numero",
    )
    assert [v["numero"] for v in versoes] == [1, 2] and versoes[0]["sha256"] == v1
    assert amb.armazenamento.verificar(v1)  # versão 1 intacta
    ev = consulta(
        banco,
        "SELECT payload FROM nucleo.evento WHERE tipo = 'coleta.documento_nova_versao' "
        "AND payload->>'sha256_anterior' IS NOT NULL",
    )
    assert len(ev) == 1
    assert ev[0]["payload"]["sha256_anterior"] == v1 and ev[0]["payload"]["sha256"] == versoes[1]["sha256"]


def test_get_condicional_com_etag(banco, servidor, tmp_path):
    s = _montar(servidor)
    s.definir(
        "/arquivos/resolucao-cgibs-4-2026.pdf",
        RespostaFalsa(200, b"%PDF r4", {"Content-Type": "application/pdf", "ETag": '"v1"'}),
        RespostaFalsa(304, b"", {"ETag": '"v1"'}),
    )
    fonte(banco, "cgibs-resolucoes", "html", s.url("/resolucoes"), parametros=PARAMS)
    amb = ambiente(banco, tmp_path)
    executor.executar(amb, "cgibs-resolucoes")
    assert executor.executar(amb, "cgibs-resolucoes").resultado == "sem_mudanca"
    condicionais = [r for r in s.requisicoes if r.cabecalhos.get("If-None-Match") == '"v1"']
    assert len(condicionais) == 1


def test_seletor_ausente_e_falha(banco, servidor, tmp_path):
    s = _montar(servidor)
    s.definir("/resolucoes", b"<html><body><div>layout novo " + b"x" * 500 + b"</div></body></html>")
    fonte(banco, "cgibs-resolucoes", "html", s.url("/resolucoes"), parametros=PARAMS)
    r = executor.executar(ambiente(banco, tmp_path), "cgibs-resolucoes")
    assert (r.resultado, r.tipo_falha) == ("falha", "seletor_ausente")
    ev = consulta(banco, "SELECT payload FROM nucleo.evento WHERE tipo = 'coleta.falha'")[0]["payload"]
    assert "layout novo" not in json.dumps(ev)
    assert consulta(banco, "SELECT estado FROM coleta.fonte_saude")[0]["estado"] == "com_falha"


def test_conteudo_curto_e_falha(banco, servidor, tmp_path):
    s = _montar(servidor)
    s.definir("/resolucoes", b"<html><body><main>" + b"a" * 50 + b"</main></body></html>")
    fonte(banco, "cgibs-resolucoes", "html", s.url("/resolucoes"), parametros=PARAMS)
    r = executor.executar(ambiente(banco, tmp_path), "cgibs-resolucoes")
    assert (r.resultado, r.tipo_falha) == ("falha", "conteudo_curto")


def test_robots_proibe_gera_falha_e_evento_de_seguranca(banco, servidor, tmp_path):
    s = _montar(servidor)
    s.definir("/robots.txt", "User-agent: *\nDisallow: /resol*\n")
    fonte(banco, "cgibs-resolucoes", "html", s.url("/resolucoes"), parametros=PARAMS)
    r = executor.executar(ambiente(banco, tmp_path), "cgibs-resolucoes")
    assert r.tipo_falha == "robots"
    assert "/resolucoes" not in s.caminhos()
    tipos = {e["tipo"] for e in consulta(banco, "SELECT tipo FROM nucleo.evento")}
    assert tipos == {"coleta.falha", "seguranca.acesso_bloqueado"}


def test_portal_nfe_utf8_sem_charset_gera_chave_de_nt(banco, servidor, tmp_path, monkeypatch):
    """Homologação 20/12/2026: UTF-8 sem charset no cabeçalho nem no <meta> virava "TĂŠcnica" e chave sha256."""
    import bs4.dammit

    monkeypatch.setattr(bs4.dammit, "_chardet_dammit", lambda _s: "iso-8859-2")  # o palpite errado do portal
    pagina = (
        b"<html><head><title>Notas T\xc3\xa9cnicas</title></head><body><div id='conteudoDinamico'><ul>"
        b"<li><a href='/arquivos/nt-2025-002-v140.pdf'>"
        b"Nota T\xc3\xa9cnica 2025.002 v.1.40 - Publicada em 20/05/2026</a>"
        b"<li><a href='/arquivos/nt-2025-002-v100.pdf'>"
        b"Nota T\xc3\xa9cnica 2025.002.v.1.00 - Publicada em 28/03/2025</a>"
        b"</ul></div></body></html>"
    )
    s = servidor()
    s.definir("/robots.txt", "User-agent: *\nAllow: /\n")
    s.definir("/notas", RespostaFalsa(200, pagina, {"Content-Type": "text/html"}))
    for v in ("v140", "v100"):
        s.definir(
            f"/arquivos/nt-2025-002-{v}.pdf",
            RespostaFalsa(200, f"%PDF-1.7 nt {v}".encode(), {"Content-Type": "application/pdf"}),
        )
    params = {
        "seletor_conteudo": "#conteudoDinamico",
        "filtro_link": r"\.pdf$",
        "regra_chave": "nota_tecnica_nfe",
        "minimo_caracteres": 50,
    }
    fonte(banco, "nfe-notas-tecnicas", "html", s.url("/notas"), parametros=params)
    r = executor.executar(ambiente(banco, tmp_path), "nfe-notas-tecnicas")
    assert (r.resultado, r.itens_novos) == ("sucesso", 2)
    itens = consulta(banco, "SELECT chave_canonica, titulo FROM coleta.item ORDER BY 1")
    assert [i["chave_canonica"] for i in itens] == ["nt-nfe:2025.002:v1.00", "nt-nfe:2025.002:v1.40"]
    assert all("Técnica" in i["titulo"] for i in itens)
