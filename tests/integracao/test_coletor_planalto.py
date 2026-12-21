from painel.coleta import executor, normalizacao
from painel.coleta.coletores.planalto_capitulos import segmentar, texto_vigente
from painel.coleta.parametros import ParametrosPlanalto
from tests.integracao.coleta_aux import ambiente, consulta, fixture, fonte


def test_segmentacao_por_caminho_livro_titulo_capitulo():
    soup = normalizacao.limpar_html(normalizacao.html_para_soup(fixture("planalto/lc214_v1.html")))
    caps = segmentar(texto_vigente(soup.body), ParametrosPlanalto())
    assert [c.rotulo for c in caps] == [
        "LIVRO I > TÍTULO I > CAPÍTULO I",
        "LIVRO I > TÍTULO I > CAPÍTULO II",
        "LIVRO I > TÍTULO II > CAPÍTULO I",
        "LIVRO II > TÍTULO I > CAPÍTULO I",
    ]
    assert [c.trilha for c in caps] == ["geral", "geral", "geral", "zona_franca"]


def test_so_o_capitulo_alterado_gera_item_na_trilha_zona_franca(banco, servidor, tmp_path):
    s = servidor()
    s.definir("/lcp214.htm", fixture("planalto/lc214_v1.html"))
    fonte(
        banco,
        "planalto-lc214",
        "planalto_capitulos",
        s.url("/lcp214.htm"),
        trilha="zona_franca",
        parametros={"minimo_caracteres": 100},
    )
    amb = ambiente(banco, tmp_path)
    r1 = executor.executar(amb, "planalto-lc214")
    assert r1.resultado == "sucesso"
    assert consulta(banco, "SELECT natureza, chave_canonica FROM coleta.item") == [
        {"natureza": "documento", "chave_canonica": "lei-complementar:214/2025"}
    ]
    r = executor.executar(amb, "planalto-lc214")
    assert r.itens_novos == 0  # o original mudou (nova versão arquivada), mas nenhum capítulo vigente mudou
    assert (
        consulta(banco, "SELECT count(*) AS n FROM nucleo.evento WHERE tipo = 'coleta.capitulo_alterado'")[0]["n"] == 0
    )

    s.definir("/lcp214.htm", fixture("planalto/lc214_v2.html"))
    r3 = executor.executar(amb, "planalto-lc214")
    assert r3.itens_novos == 1
    item = consulta(banco, "SELECT * FROM coleta.item WHERE natureza = 'alteracao_capitulo'")[0]
    assert item["trilha"] == "zona_franca" and "DA ZONA FRANCA DE MANAUS" in item["titulo"]
    par = consulta(
        banco,
        """SELECT a.texto_sha256 AS antes, n.texto_sha256 AS depois FROM coleta.item_capitulo ic
                             JOIN coleta.capitulo_versao a ON a.id = ic.capitulo_anterior_id
                             JOIN coleta.capitulo_versao n ON n.id = ic.capitulo_novo_id""",
    )[0]
    antes = amb.armazenamento.abrir(par["antes"]).decode()
    depois = amb.armazenamento.abrir(par["depois"]).decode()
    assert "na forma do regulamento" in depois and "na forma do regulamento" not in antes
    ev = consulta(banco, "SELECT payload FROM nucleo.evento WHERE tipo = 'coleta.capitulo_alterado'")
    assert len(ev) == 1 and ev[0]["payload"]["trilha"] == "zona_franca"


def test_mudanca_so_em_texto_tachado_nao_gera_item(banco, servidor, tmp_path):
    s = servidor()
    s.definir("/lcp214.htm", fixture("planalto/lc214_v1.html"))
    fonte(banco, "planalto-lc214", "planalto_capitulos", s.url("/lcp214.htm"), parametros={"minimo_caracteres": 100})
    amb = ambiente(banco, tmp_path)
    executor.executar(amb, "planalto-lc214")
    s.definir("/lcp214.htm", fixture("planalto/lc214_v1.html").replace(b"revogado", b"revogado em 2026"))
    r = executor.executar(amb, "planalto-lc214")
    assert r.itens_novos == 0  # o original mudou (nova versão arquivada), mas nenhum capítulo vigente mudou
    assert (
        consulta(banco, "SELECT count(*) AS n FROM nucleo.evento WHERE tipo = 'coleta.capitulo_alterado'")[0]["n"] == 0
    )
