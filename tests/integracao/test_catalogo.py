from datetime import timedelta
from textwrap import dedent

import pytest

from painel.coleta import catalogo
from painel.nucleo import banco as nbanco

BASE = dedent(
    """
    versao_formato: 1
    padroes: {minimo_caracteres: 200, timeout_s: 30, tamanho_max_mb: 100}
    dominios_proibidos: [in.gov.br, www.in.gov.br]
    fontes:
      - codigo: cgibs-resolucoes
        nome: "CGIBS — Resoluções"
        url: https://cgibs.gov.br/resolucoes
        tipo: html
        papel: oficial
        frequencia: {intervalo: 6h}
        ativa: true
        validada_em: 2026-11-20
        parametros: {seletor_conteudo: main, regra_chave: resolucao_cgibs}
      - codigo: contabeis-rss
        nome: "Portal Contábeis — RSS"
        url: https://www.contabeis.com.br/rss
        tipo: rss
        papel: complementar
        frequencia: {diaria_apos: "06:30"}
    """
)


def _escrever(tmp_path, texto):
    caminho = tmp_path / "fontes.yaml"
    caminho.write_text(texto, encoding="utf-8")
    return caminho


def test_sincronizacao_sem_justificativa_e_recusada(banco, tmp_path):
    with (
        nbanco.conectar(banco.url_app) as con,
        pytest.raises(catalogo.CatalogoInvalido, match="justificativa"),
    ):
        catalogo.sincronizar(con, _escrever(tmp_path, BASE), ator="kaike", justificativa="  ")


def test_dominio_proibido_e_recusado(banco, tmp_path):
    texto = BASE.replace("https://cgibs.gov.br/resolucoes", "https://www.in.gov.br/web/dou")
    with nbanco.conectar(banco.url_app) as con:
        with pytest.raises(catalogo.CatalogoInvalido, match="domínio proibido"):
            catalogo.sincronizar(con, _escrever(tmp_path, texto), ator="kaike", justificativa="carga")
        assert con.execute("SELECT count(*) AS n FROM coleta.fonte_versao").fetchone()["n"] == 0


def test_inlabs_nao_e_confundido_com_dominio_proibido(tmp_path):
    texto = BASE.replace("https://cgibs.gov.br/resolucoes", "https://inlabs.in.gov.br")
    catalogo.carregar(_escrever(tmp_path, texto))


def test_mudanca_de_frequencia_gera_versao_e_auditoria(banco, tmp_path):
    with nbanco.conectar(banco.url_app) as con:
        r1 = catalogo.sincronizar(con, _escrever(tmp_path, BASE), ator="kaike", justificativa="carga inicial")
        assert sorted(r1["criadas"]) == ["cgibs-resolucoes", "contabeis-rss"]
        r2 = catalogo.sincronizar(con, _escrever(tmp_path, BASE), ator="kaike", justificativa="nada mudou")
        assert sorted(r2["sem_mudanca"]) == ["cgibs-resolucoes", "contabeis-rss"]
        r3 = catalogo.sincronizar(
            con,
            _escrever(tmp_path, BASE.replace("intervalo: 6h", "intervalo: 2h")),
            ator="kaike",
            justificativa="fiscal pediu 2 h",
        )
        assert r3["alteradas"] == ["cgibs-resolucoes"]
        vig = con.execute("SELECT * FROM coleta.fonte_vigente WHERE fonte_codigo = 'cgibs-resolucoes'").fetchone()
        assert (vig["numero"], vig["intervalo"]) == (2, timedelta(hours=2))
        aud = con.execute(
            "SELECT * FROM nucleo.auditoria WHERE entidade_id = 'cgibs-resolucoes' ORDER BY id"
        ).fetchall()
        assert [a["operacao"] for a in aud] == ["criar", "alterar"]
        assert aud[1]["antes"]["intervalo"] == "6:00:00" and aud[1]["depois"]["intervalo"] == "2:00:00"
        assert aud[1]["justificativa"] == "fiscal pediu 2 h" and aud[1]["ator"] == "kaike"
        assert vig["parametros"]["minimo_caracteres"] == 200  # padrão aplicado


def test_fonte_removida_vira_versao_inativa(banco, tmp_path):
    so_rss = (
        BASE.split("  - codigo: contabeis-rss")[0].split("fontes:")[0]
        + "fontes:\n  - codigo: contabeis-rss"
        + BASE.split("  - codigo: contabeis-rss")[1]
    )
    with nbanco.conectar(banco.url_app) as con:
        catalogo.sincronizar(con, _escrever(tmp_path, BASE), ator="kaike", justificativa="carga")
        r = catalogo.sincronizar(con, _escrever(tmp_path, so_rss), ator="kaike", justificativa="sai do escopo")
        assert r["desativadas"] == ["cgibs-resolucoes"]
        vig = con.execute("SELECT * FROM coleta.fonte_vigente WHERE fonte_codigo = 'cgibs-resolucoes'").fetchone()
        assert vig["ativa"] is False and vig["numero"] == 2


def test_erros_agregados_e_nada_aplicado(banco, tmp_path):
    texto = BASE.replace("seletor_conteudo: main", "seletor_conteudo: ''").replace(
        'frequencia: {diaria_apos: "06:30"}', "frequencia: {}"
    )
    with nbanco.conectar(banco.url_app) as con:
        with pytest.raises(catalogo.CatalogoInvalido) as erro:
            catalogo.sincronizar(con, _escrever(tmp_path, texto), ator="kaike", justificativa="carga")
        assert con.execute("SELECT count(*) AS n FROM coleta.fonte").fetchone()["n"] == 0
    assert "exatamente um" in str(erro.value)


def test_ativa_sem_validacao_e_recusada(tmp_path):
    with pytest.raises(catalogo.CatalogoInvalido, match="validada_em"):
        catalogo.carregar(_escrever(tmp_path, BASE.replace("validada_em: 2026-11-20", "validada_em: null")))


def test_horario_sem_aspas_e_recusado(tmp_path):
    with pytest.raises(catalogo.CatalogoInvalido, match="aspas"):
        catalogo.carregar(_escrever(tmp_path, BASE.replace('"06:30"', "6:30")))


def test_sincronizacao_respeita_frequencia_e_ativacao_da_interface(banco, tmp_path):
    with nbanco.conectar(banco.url_app) as con:
        catalogo.sincronizar(con, _escrever(tmp_path, BASE), ator="kaike", justificativa="carga")
        vig = con.execute("SELECT * FROM coleta.fonte_vigente WHERE fonte_codigo = 'cgibs-resolucoes'").fetchone()
        pela_tela = catalogo._estado(vig) | {"intervalo": "2:00:00", "ativa": False}
        catalogo.registrar_versao(
            con,
            "cgibs-resolucoes",
            pela_tela,
            ator="bianca",
            justificativa="pausa durante a migração do portal",
            origem="interface",
        )
        # a equipe ClearAI muda o seletor no YAML (e o YAML ainda diz 6 h e ativa)
        r = catalogo.sincronizar(
            con,
            _escrever(tmp_path, BASE.replace("seletor_conteudo: main", "seletor_conteudo: '#conteudo'")),
            ator="kaike",
            justificativa="seletor novo",
        )
        assert r["alteradas"] == ["cgibs-resolucoes"]
        vig = con.execute("SELECT * FROM coleta.fonte_vigente WHERE fonte_codigo = 'cgibs-resolucoes'").fetchone()
    assert vig["parametros"]["seletor_conteudo"] == "#conteudo"
    assert (vig["intervalo"], vig["ativa"]) == (timedelta(hours=2), False)


def test_mudanca_posterior_no_yaml_volta_a_valer(banco, tmp_path):
    with nbanco.conectar(banco.url_app) as con:
        catalogo.sincronizar(con, _escrever(tmp_path, BASE), ator="kaike", justificativa="carga")
        vig = con.execute("SELECT * FROM coleta.fonte_vigente WHERE fonte_codigo = 'cgibs-resolucoes'").fetchone()
        catalogo.registrar_versao(
            con,
            "cgibs-resolucoes",
            catalogo._estado(vig) | {"intervalo": "2:00:00"},
            ator="bianca",
            justificativa="mais frequente",
            origem="interface",
        )
        # YAML igual ao que já tinha aplicado: a tela prevalece
        r = catalogo.sincronizar(con, _escrever(tmp_path, BASE), ator="kaike", justificativa="nada")
        assert r["preservadas_interface"] == ["cgibs-resolucoes"]
        # a equipe muda a frequência no YAML depois: o YAML volta a valer
        catalogo.sincronizar(
            con,
            _escrever(tmp_path, BASE.replace("intervalo: 6h", "intervalo: 3h")),
            ator="kaike",
            justificativa="pedido do fiscal por e-mail",
        )
        vig = con.execute("SELECT * FROM coleta.fonte_vigente WHERE fonte_codigo = 'cgibs-resolucoes'").fetchone()
    assert vig["intervalo"] == timedelta(hours=3)
