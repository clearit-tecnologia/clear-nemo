from painel.coleta import executor
from tests.integracao.coleta_aux import ambiente, consulta, fixture, fonte

VAZIO = b'<?xml version="1.0"?><rss version="2.0"><channel><title>x</title></channel></rss>'


def _montar(servidor):
    s = servidor()
    s.definir("/robots.txt", "")
    s.definir("/rss", fixture("portais/contabeis_rss.xml"))
    return s


def test_manchete_complementar_sem_arquivo_e_pendente_de_ato_oficial(banco, servidor, tmp_path):
    s = _montar(servidor)
    fonte(banco, "contabeis-rss", "rss", s.url("/rss"), papel="complementar")
    amb = ambiente(banco, tmp_path)
    r = executor.executar(amb, "contabeis-rss")
    assert (r.resultado, r.itens_novos) == ("sucesso", 2)
    itens = consulta(banco, "SELECT * FROM coleta.item ORDER BY titulo")
    assert {(i["papel"], i["natureza"]) for i in itens} == {("complementar", "manchete")}
    assert itens[0]["chave_referida"] == "resolucao-cgibs:7/2026"
    assert itens[0]["publicado_em"].isoformat() == "2026-11-24T17:30:00+00:00"
    assert consulta(banco, "SELECT count(*) AS n FROM nucleo.arquivo")[0]["n"] == 0
    assert not (tmp_path / "originais").exists() or not any((tmp_path / "originais").rglob("*"))
    pend = consulta(banco, "SELECT count(*) AS n FROM coleta.item_pendente_ato_oficial")[0]["n"]
    assert pend == 2
    ocorrencias = consulta(banco, "SELECT metadados FROM coleta.ocorrencia")
    assert all("description" not in str(o["metadados"]) for o in ocorrencias)


def test_feed_vazio_depois_de_historico_com_itens_e_falha(banco, servidor, tmp_path):
    s = _montar(servidor)
    fonte(banco, "contabeis-rss", "rss", s.url("/rss"), papel="complementar")
    amb = ambiente(banco, tmp_path)
    executor.executar(amb, "contabeis-rss")
    s.definir("/rss", VAZIO)
    r = executor.executar(amb, "contabeis-rss")
    assert (r.resultado, r.tipo_falha) == ("falha", "feed_vazio")


def test_feed_vazio_sem_historico_nao_e_falha(banco, servidor, tmp_path):
    s = _montar(servidor)
    s.definir("/rss", VAZIO)
    fonte(banco, "contabeis-rss", "rss", s.url("/rss"), papel="complementar")
    assert executor.executar(ambiente(banco, tmp_path), "contabeis-rss").resultado == "sucesso"


def test_xml_com_entidade_externa_nao_e_resolvido(banco, servidor, tmp_path):
    s = _montar(servidor)
    s.definir(
        "/rss",
        b'<?xml version="1.0"?><!DOCTYPE r [<!ENTITY x SYSTEM "file:///etc/passwd">]>'
        b'<rss version="2.0"><channel><item><title>&x;</title>'
        b"<link>https://a.com/1</link></item></channel></rss>",
    )
    fonte(banco, "contabeis-rss", "rss", s.url("/rss"), papel="complementar")
    executor.executar(ambiente(banco, tmp_path), "contabeis-rss")
    titulos = [i["titulo"] for i in consulta(banco, "SELECT titulo FROM coleta.item")]
    assert all("root:" not in t for t in titulos)


def test_manchete_ligada_quando_ato_oficial_chega(banco, servidor, tmp_path):
    from tests.servidor_falso import RespostaFalsa

    s = _montar(servidor)
    fonte(banco, "contabeis-rss", "rss", s.url("/rss"), papel="complementar")
    amb = ambiente(banco, tmp_path)
    executor.executar(amb, "contabeis-rss")
    s.definir(
        "/resolucoes",
        "<html><body><main>"
        + "Resoluções do comitê gestor " * 10
        + '<a href="/r7.pdf">Resolução CGIBS nº 7/2026</a></main></body></html>',
    )
    s.definir("/r7.pdf", RespostaFalsa(200, b"%PDF r7", {"Content-Type": "application/pdf"}))
    fonte(
        banco,
        "cgibs-resolucoes",
        "html",
        s.url("/resolucoes"),
        parametros={"seletor_conteudo": "main", "regra_chave": "ato"},
    )
    executor.executar(amb, "cgibs-resolucoes")
    vinc = consulta(banco, "SELECT motivo FROM coleta.vinculo")
    assert [v["motivo"] for v in vinc] == ["mesma_chave"]
    pend = consulta(banco, "SELECT titulo FROM coleta.item_pendente_ato_oficial")
    assert [p["titulo"] for p in pend] == ["Prazo do eSocial é prorrogado"]
