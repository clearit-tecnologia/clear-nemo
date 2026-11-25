"""D001-17: bloqueio x falha, suspensão automática e retomada manual."""

from datetime import UTC, datetime

import pytest

from painel.coleta import agendador, executor, persistencia
from painel.nucleo import banco as nbanco
from tests.integracao.coleta_aux import ambiente, consulta, fixture, fonte
from tests.servidor_falso import RespostaFalsa

PARAMS = {"seletor_conteudo": "main", "regra_chave": "ato", "filtro_link": r"\.pdf$"}


def _montar(servidor, *respostas):
    s = servidor()
    s.definir("/robots.txt", "User-agent: *\nAllow: /\n")
    s.definir("/resolucoes", *(respostas or (fixture("portais/cgibs_resolucoes_v1.html"),)))
    s.definir("/arquivos/resolucao-cgibs-4-2026.pdf", b"%PDF 4")
    s.definir("/arquivos/resolucao-cgibs-5-2026.pdf", b"%PDF 5")
    return s


def _eventos(banco):
    return [e["tipo"] for e in consulta(banco, "SELECT tipo FROM nucleo.evento ORDER BY id")]


@pytest.mark.parametrize("status", [401, 403, 451])
def test_status_de_bloqueio_suspende_a_fonte(banco, servidor, tmp_path, status):
    s = _montar(servidor, RespostaFalsa(status, "<html><body>Acesso negado ao robô</body></html>"))
    fonte(banco, "cgibs-resolucoes", "html", s.url("/resolucoes"), parametros=PARAMS)
    amb = ambiente(banco, tmp_path)
    r = executor.executar(amb, "cgibs-resolucoes")
    assert r.tipo_falha == "acesso_negado"
    assert _eventos(banco) == ["coleta.falha", "seguranca.acesso_bloqueado"]
    ev = consulta(banco, "SELECT payload FROM nucleo.evento WHERE tipo = 'seguranca.acesso_bloqueado'")[0]["payload"]
    assert ev["status"] == status and ev["fonte_suspensa"] is True and "Acesso negado" in ev["trecho"]
    assert consulta(banco, "SELECT estado FROM coleta.fonte_saude")[0]["estado"] == "suspensa"
    # suspensa: o agendador não executa e a coleta manual é recusada
    assert agendador.tique(amb) == []
    with pytest.raises(executor.FonteSuspensa):
        executor.executar(amb, "cgibs-resolucoes", disparo="manual")


def test_retomada_manual_com_justificativa(banco, servidor, tmp_path):
    s = _montar(servidor, RespostaFalsa(403, "negado"), fixture("portais/cgibs_resolucoes_v1.html"))
    fonte(banco, "cgibs-resolucoes", "html", s.url("/resolucoes"), parametros=PARAMS)
    amb = ambiente(banco, tmp_path)
    executor.executar(amb, "cgibs-resolucoes")
    with nbanco.conectar(banco.url_app) as con:
        with pytest.raises(ValueError):
            persistencia.retomar(
                con, "cgibs-resolucoes", ator="kaike", justificativa=" ", agora=datetime(2026, 11, 26, tzinfo=UTC)
            )
        persistencia.retomar(
            con,
            "cgibs-resolucoes",
            ator="kaike",
            justificativa="IP liberado pelo órgão",
            agora=datetime(2026, 11, 26, tzinfo=UTC),
        )
    assert executor.executar(amb, "cgibs-resolucoes").resultado == "sucesso"
    aud = consulta(banco, "SELECT operacao, justificativa FROM nucleo.auditoria")
    assert aud == [{"operacao": "retomar", "justificativa": "IP liberado pelo órgão"}]


def test_429_isolado_e_falha_e_na_terceira_seguida_vira_bloqueio(banco, servidor, tmp_path):
    s = _montar(servidor, RespostaFalsa(429, "devagar", {"Retry-After": "3600"}))
    fonte(banco, "cgibs-resolucoes", "html", s.url("/resolucoes"), parametros=PARAMS)
    amb = ambiente(banco, tmp_path)
    for _ in range(2):
        assert executor.executar(amb, "cgibs-resolucoes").tipo_falha == "limite_taxa"
    assert "seguranca.acesso_bloqueado" not in _eventos(banco)
    assert s.caminhos().count("/resolucoes") == 2  # Retry-After longo: não insiste na mesma execução
    executor.executar(amb, "cgibs-resolucoes")
    assert _eventos(banco).count("seguranca.acesso_bloqueado") == 1
    assert consulta(banco, "SELECT estado FROM coleta.fonte_saude")[0]["estado"] == "suspensa"


def test_429_com_retry_after_curto_espera_e_tenta_de_novo(banco, servidor, tmp_path):
    s = _montar(servidor, RespostaFalsa(429, "", {"Retry-After": "5"}), fixture("portais/cgibs_resolucoes_v1.html"))
    fonte(banco, "cgibs-resolucoes", "html", s.url("/resolucoes"), parametros=PARAMS)
    esperas = []
    amb = ambiente(banco, tmp_path)
    amb.dormir = esperas.append
    assert executor.executar(amb, "cgibs-resolucoes").resultado == "sucesso"
    assert 5 in esperas


def test_5xx_e_falha_sem_evento_de_seguranca(banco, servidor, tmp_path):
    s = _montar(servidor, RespostaFalsa(503, "fora"))
    fonte(banco, "cgibs-resolucoes", "html", s.url("/resolucoes"), parametros=PARAMS)
    r = executor.executar(ambiente(banco, tmp_path), "cgibs-resolucoes")
    assert r.tipo_falha == "http"
    assert _eventos(banco) == ["coleta.falha"]
    assert consulta(banco, "SELECT estado FROM coleta.fonte_saude")[0]["estado"] == "com_falha"


def test_pagina_de_desafio_com_200_e_bloqueio(banco, servidor, tmp_path):
    s = _montar(servidor, '<html><body><div class="g-recaptcha"></div>Verifique se você é humano</body></html>')
    fonte(banco, "cgibs-resolucoes", "html", s.url("/resolucoes"), parametros=PARAMS)
    r = executor.executar(ambiente(banco, tmp_path), "cgibs-resolucoes")
    assert r.tipo_falha == "bloqueio_desafio"
    assert "seguranca.acesso_bloqueado" in _eventos(banco)


def test_redirecionamento_para_login_e_bloqueio(banco, servidor, tmp_path):
    s = _montar(servidor, RespostaFalsa(302, "", {"Location": "/login?volta=/resolucoes"}))
    s.definir("/login", "<html><body>Entre com sua conta</body></html>")
    fonte(banco, "cgibs-resolucoes", "html", s.url("/resolucoes"), parametros=PARAMS)
    r = executor.executar(ambiente(banco, tmp_path), "cgibs-resolucoes")
    assert r.tipo_falha == "login_exigido"
    assert "/login" not in [c.split("?")[0] for c in s.caminhos()]


def test_robots_fora_do_ar_usa_copia_e_apos_24h_vira_bloqueio(banco, servidor, tmp_path):
    from painel.coleta.http import CACHE_ROBOTS

    s = _montar(servidor)
    fonte(banco, "cgibs-resolucoes", "html", s.url("/resolucoes"), parametros=PARAMS)
    amb = ambiente(banco, tmp_path)
    assert executor.executar(amb, "cgibs-resolucoes").resultado == "sucesso"  # guarda a cópia
    s.definir("/robots.txt", RespostaFalsa(503, "fora"))
    CACHE_ROBOTS.limpar()
    assert executor.executar(amb, "cgibs-resolucoes").resultado == "sem_mudanca"  # usa a cópia
    with nbanco.conectar(banco.url_admin) as con:
        con.execute("UPDATE coleta.robots_copia SET falha_desde = now() - interval '25 hours'")
        con.commit()
    CACHE_ROBOTS.limpar()
    r = executor.executar(amb, "cgibs-resolucoes")
    assert (r.tipo_falha, consulta(banco, "SELECT estado FROM coleta.fonte_saude")[0]["estado"]) == (
        "robots_indisponivel",
        "suspensa",
    )


def test_robots_fora_do_ar_sem_copia_e_falha_sem_bloqueio(banco, servidor, tmp_path):
    s = _montar(servidor)
    s.definir("/robots.txt", RespostaFalsa(503, "fora"))
    fonte(banco, "cgibs-resolucoes", "html", s.url("/resolucoes"), parametros=PARAMS)
    r = executor.executar(ambiente(banco, tmp_path), "cgibs-resolucoes")
    assert r.tipo_falha == "robots_indisponivel"
    assert _eventos(banco) == ["coleta.falha"]
    assert "/resolucoes" not in s.caminhos()
