import json
import logging

from painel.coleta import executor
from tests.integracao.coleta_aux import ambiente, consulta, fixture, fonte


def test_log_json_e_metricas_refletem_sucesso_e_falha(banco, servidor, tmp_path, caplog):
    s = servidor()
    s.definir("/robots.txt", "")
    s.definir("/resolucoes", fixture("portais/cgibs_resolucoes_v1.html"))
    s.definir("/arquivos/resolucao-cgibs-4-2026.pdf", b"%PDF 4")
    s.definir("/arquivos/resolucao-cgibs-5-2026.pdf", b"%PDF 5")
    s.definir("/quebrada", b"<html><body>sem main</body></html>")
    fonte(
        banco,
        "cgibs-resolucoes",
        "html",
        s.url("/resolucoes"),
        parametros={"seletor_conteudo": "main", "regra_chave": "ato", "filtro_link": r"\.pdf$"},
    )
    fonte(banco, "nfe-notas-tecnicas", "html", s.url("/quebrada"), parametros={"seletor_conteudo": "main"})
    amb = ambiente(banco, tmp_path)
    from painel.nucleo.logs import FormatadorJson

    with caplog.at_level(logging.INFO, logger="painel.coleta.executor"):
        executor.executar_varias(amb, ["cgibs-resolucoes", "nfe-notas-tecnicas"])
    linhas = [json.loads(FormatadorJson().format(r)) for r in caplog.records if r.name == "painel.coleta.executor"]
    assert len(linhas) == 2
    for linha in linhas:
        assert {"fonte", "url", "duracao_ms", "resultado", "itens_novos"} <= set(linha)
    assert [(lin["fonte"], lin["resultado"], lin["itens_novos"]) for lin in linhas] == [
        ("cgibs-resolucoes", "sucesso", 2),
        ("nfe-notas-tecnicas", "falha", 0),
    ]

    metricas = {
        m["fonte_codigo"]: m
        for m in consulta(banco, "SELECT * FROM coleta.metricas_em(%s) WHERE janela = '24h'", amb.relogio.agora())
    }
    assert (metricas["cgibs-resolucoes"]["sucessos"], metricas["cgibs-resolucoes"]["itens_novos"]) == (1, 2)
    assert metricas["nfe-notas-tecnicas"]["falhas"] == 1
    assert metricas["nfe-notas-tecnicas"]["falhas_por_tipo"] == {"seletor_ausente": 1}

    saude = {
        r["codigo"]: r["estado"] for r in consulta(banco, "SELECT * FROM coleta.saude_em(%s)", amb.relogio.agora())
    }
    assert saude == {"cgibs-resolucoes": "ok", "nfe-notas-tecnicas": "com_falha"}
    geral = consulta(banco, "SELECT * FROM coleta.ultima_atualizacao")[0]
    assert geral["ha_fonte_com_falha"] is True
