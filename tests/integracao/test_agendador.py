from datetime import timedelta
from textwrap import dedent

from painel.coleta import agendador, catalogo
from painel.nucleo import banco as nbanco
from tests.integracao.coleta_aux import ambiente, consulta, fixture

CATALOGO = dedent(
    """
    versao_formato: 1
    fontes:
      - codigo: cgibs-resolucoes
        nome: "CGIBS — Resoluções"
        url: {url}
        tipo: html
        papel: oficial
        frequencia: {{intervalo: {freq}}}
        ativa: true
        validada_em: 2026-11-20
        parametros: {{seletor_conteudo: main, regra_chave: ato, filtro_link: '\\.pdf$'}}
    """
)


def _servidor(servidor):
    s = servidor()
    s.definir("/robots.txt", "")
    s.definir("/resolucoes", fixture("portais/cgibs_resolucoes_v1.html"))
    s.definir("/arquivos/resolucao-cgibs-4-2026.pdf", b"%PDF 4")
    s.definir("/arquivos/resolucao-cgibs-5-2026.pdf", b"%PDF 5")
    return s


def _sincronizar(banco, tmp_path, url, freq, justificativa):
    caminho = tmp_path / "fontes.yaml"
    caminho.write_text(CATALOGO.format(url=url, freq=freq), encoding="utf-8")
    with nbanco.conectar(banco.url_app) as con:
        catalogo.sincronizar(con, caminho, ator="kaike", justificativa=justificativa)


def _capturas(banco):
    return consulta(banco, "SELECT count(*) AS n FROM coleta.captura")[0]["n"]


def test_coleta_agendada_a_cada_6h(banco, servidor, tmp_path):
    s = _servidor(servidor)
    _sincronizar(banco, tmp_path, s.url("/resolucoes"), "6h", "carga")
    amb = ambiente(banco, tmp_path)
    assert [r.resultado for r in agendador.tique(amb)] == ["sucesso"]
    amb.relogio.avancar(timedelta(hours=5, minutes=59))
    assert agendador.tique(amb) == []
    amb.relogio.avancar(timedelta(minutes=1))
    assert [r.resultado for r in agendador.tique(amb)] == ["sem_mudanca"]
    assert _capturas(banco) == 2
    assert consulta(banco, "SELECT processo FROM nucleo.batimento")[0]["processo"] == "coletor"


def test_mudanca_de_frequencia_vale_no_tique_seguinte(banco, servidor, tmp_path):
    s = _servidor(servidor)
    _sincronizar(banco, tmp_path, s.url("/resolucoes"), "6h", "carga")
    amb = ambiente(banco, tmp_path)
    agendador.tique(amb)
    amb.relogio.avancar(timedelta(hours=2))
    assert agendador.tique(amb) == []
    _sincronizar(banco, tmp_path, s.url("/resolucoes"), "2h", "fiscal pediu 2 h")
    assert len(agendador.tique(amb)) == 1
    aud = consulta(banco, "SELECT antes, depois FROM nucleo.auditoria WHERE operacao = 'alterar'")[0]
    assert (aud["antes"]["intervalo"], aud["depois"]["intervalo"]) == ("6:00:00", "2:00:00")


def test_segunda_instancia_falha_alto(banco, tmp_path):
    import pytest

    amb = ambiente(banco, tmp_path)
    with nbanco.conectar(banco.url_app, autocommit=True) as outra:
        outra.execute("SELECT pg_advisory_lock(%s)", (agendador.TRAVA_AGENDADOR,))
        with pytest.raises(agendador.OutraInstancia):
            agendador.executar_laco(amb, tique_s=0)


def test_coletor_alerta_vigia_parado(banco, tmp_path):
    amb = ambiente(banco, tmp_path)
    agendador.tique(amb)
    agendador.tique(amb)
    ev = consulta(banco, "SELECT payload FROM nucleo.evento WHERE tipo = 'coleta.processo_parado'")
    assert [e["payload"]["processo"] for e in ev] == ["vigia"]  # uma vez por episódio
