"""Fluxo da 002 de ponta a ponta: coleta → eventos → extração → classificação por regras (sem LLM)."""

import json

from painel.coleta import executor
from tests.fixtures.pdf.gerador import pdf_imagem, pdf_texto
from tests.integracao.classificacao_aux import contexto, processar_tudo
from tests.integracao.coleta_aux import ambiente, consulta, fonte
from tests.servidor_falso import RespostaFalsa

PAGINA = (
    "<html><body><main>"
    + "Resoluções do Comitê Gestor do IBS publicadas no portal. " * 6
    + '<a href="/r5.pdf">Resolução CGIBS nº 5/2026</a></main></body></html>'
)


def _coletar(banco, servidor, tmp_path, pdf_bytes):
    s = servidor()
    s.definir("/robots.txt", "")
    s.definir("/resolucoes", PAGINA)
    s.definir("/r5.pdf", RespostaFalsa(200, pdf_bytes, {"Content-Type": "application/pdf"}))
    fonte(
        banco,
        "cgibs-resolucoes",
        "html",
        s.url("/resolucoes"),
        parametros={"seletor_conteudo": "main", "regra_chave": "ato"},
    )
    amb = ambiente(banco, tmp_path)
    executor.executar(amb, "cgibs-resolucoes")
    return amb


def test_pdf_com_vigencia_vira_classificacao_por_regra(banco, servidor, tmp_path):
    pdf = pdf_texto(
        tmp_path / "r5.pdf",
        [
            "RESOLUÇÃO CGIBS Nº 5, DE 12 DE MARÇO DE 2026. Dispõe sobre o split payment do IBS e da CBS.",
            "Art. 10. Esta Resolução entra em vigor em 1º de janeiro de 2027.",
        ],
    ).read_bytes()
    amb = _coletar(banco, servidor, tmp_path, pdf)
    ctx = contexto(banco, amb)
    processar_tudo(ctx)
    c = consulta(banco, "SELECT * FROM classificacao.vigente")[0]
    assert (c["tipo"], c["vigencia_estado"], c["origem"]) == ("resolucao", "identificada", "automatica")
    assert set(c["tributos"]) == {"IBS", "CBS"} and c["temas"] == ["split_payment"]
    assert c["linha_de_base"] is True  # primeira coleta da fonte (D001-14)
    datas = consulta(banco, "SELECT tipo_data, data, trecho, pagina, origem FROM classificacao.data")
    assert [(d["tipo_data"], d["data"].isoformat(), d["pagina"], d["origem"]) for d in datas] == [
        ("vigencia", "2027-01-01", 2, "regra")
    ]
    assert "entra em vigor" in datas[0]["trecho"]
    tipos = [e["tipo"] for e in consulta(banco, "SELECT tipo FROM nucleo.evento ORDER BY id")]
    assert "classificacao.texto_extraido" in tipos and "classificacao.concluida" in tipos
    ext = consulta(banco, "SELECT metodo, texto_sha256 FROM classificacao.extracao")[0]
    assert ext["metodo"] == "pdf_texto"
    assert json.loads(amb.armazenamento.abrir(ext["texto_sha256"]))["paginas"][1]["n"] == 2


def test_pdf_so_imagem_sem_ocr_gera_falha_alertada(banco, servidor, tmp_path):
    from painel.classificacao.extracao.pdf import LimitesPdf

    pdf = pdf_imagem(tmp_path / "r5.pdf", ["Esta Resolução entra em vigor em 1º de janeiro de 2027."]).read_bytes()
    amb = _coletar(banco, servidor, tmp_path, pdf)
    processar_tudo(contexto(banco, amb, limites_pdf=LimitesPdf(ocr_ligado=False)))
    ext = consulta(banco, "SELECT resultado, tipo_falha FROM classificacao.extracao")[0]
    assert (ext["resultado"], ext["tipo_falha"]) == ("falha", "texto_nao_extraivel")  # CA002-13
    ev = consulta(banco, "SELECT categoria FROM nucleo.evento WHERE tipo = 'classificacao.extracao_falhou'")
    assert ev[0]["categoria"] == "conteudo"
    assert consulta(banco, "SELECT count(*) AS n FROM classificacao.classificacao")[0]["n"] == 0
    sit = consulta(banco, "SELECT situacao FROM classificacao.item_situacao WHERE situacao <> 'aguardando'")
    assert [s["situacao"] for s in sit] == ["extracao_falhou"]


def test_manchete_classificada_so_por_regra(banco, servidor, tmp_path):
    from tests.integracao.coleta_aux import fixture

    s = servidor()
    s.definir("/robots.txt", "")
    s.definir("/rss", fixture("portais/contabeis_rss.xml"))
    fonte(banco, "contabeis-rss", "rss", s.url("/rss"), papel="complementar")
    amb = ambiente(banco, tmp_path)
    executor.executar(amb, "contabeis-rss")
    processar_tudo(contexto(banco, amb, ia=object()))  # IA "ligada": mesmo assim complementar não vai ao LLM
    cls = consulta(banco, "SELECT tipo, vigencia_estado FROM classificacao.vigente")
    assert {(c["tipo"], c["vigencia_estado"]) for c in cls} == {("noticia", "nao_aplicavel")}
    assert consulta(banco, "SELECT count(*) AS n FROM nucleo.trabalho WHERE fila = 'ia'")[0]["n"] == 0


def test_sem_perfil_fiscal_classificacao_espera_sem_perder_o_trabalho(banco, servidor, tmp_path):
    from tests.integracao.coleta_aux import fixture

    s = servidor()
    s.definir("/robots.txt", "")
    s.definir("/rss", fixture("portais/contabeis_rss.xml"))
    fonte(banco, "contabeis-rss", "rss", s.url("/rss"), papel="complementar")
    amb = ambiente(banco, tmp_path)
    executor.executar(amb, "contabeis-rss")
    ctx = contexto(banco, amb)
    del ctx.servicos["perfil"]
    processar_tudo(ctx)
    trab = consulta(banco, "SELECT estado, tentativas, ultima_causa FROM nucleo.trabalho")
    assert trab and all(
        (x["estado"], x["tentativas"], x["ultima_causa"]) == ("pendente", 0, "perfil_ausente") for x in trab
    )
    # quando o perfil chega, o trabalho segue normalmente
    from datetime import timedelta

    from tests.integracao.classificacao_aux import PERFIL

    ctx.servicos["perfil"] = PERFIL
    amb.relogio.avancar(timedelta(hours=2))
    processar_tudo(ctx)
    assert consulta(banco, "SELECT count(*) AS n FROM classificacao.classificacao")[0]["n"] == 2
