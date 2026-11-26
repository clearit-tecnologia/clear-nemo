"""Casos apontados pela revisão de código de 25/11/2026 (ajustes da 001)."""

from datetime import UTC, date, datetime, timedelta

from painel.coleta import agendador, executor, persistencia, refiltragem, vigia
from painel.coleta.http import CACHE_ROBOTS
from painel.coleta.termos import Termos
from painel.nucleo import banco as nbanco
from painel.nucleo.tempo import RelogioFalso
from tests.integracao import inlabs_aux as ia
from tests.integracao.auxiliares import criar_captura, criar_fonte
from tests.integracao.coleta_aux import ambiente, consulta, fixture, fonte
from tests.servidor_falso import RespostaFalsa

PARAMS = {"seletor_conteudo": "main", "regra_chave": "ato", "filtro_link": r"\.pdf$"}
ONZE_SP = datetime(2026, 11, 25, 14, tzinfo=UTC)


def _cgibs(servidor, *respostas):
    s = servidor()
    s.definir("/robots.txt", "")
    s.definir("/resolucoes", *(respostas or (fixture("portais/cgibs_resolucoes_v1.html"),)))
    s.definir("/arquivos/resolucao-cgibs-4-2026.pdf", b"%PDF 4")
    s.definir("/arquivos/resolucao-cgibs-5-2026.pdf", b"%PDF 5")
    return s


def test_robots_fora_do_ar_sem_copia_nao_libera_na_segunda_execucao(banco, servidor, tmp_path):
    s = _cgibs(servidor)
    s.definir("/robots.txt", RespostaFalsa(503, "fora"))
    fonte(banco, "cgibs-resolucoes", "html", s.url("/resolucoes"), parametros=PARAMS)
    amb = ambiente(banco, tmp_path)
    for _ in range(2):
        CACHE_ROBOTS.limpar()
        assert executor.executar(amb, "cgibs-resolucoes").tipo_falha == "robots_indisponivel"
    assert "/resolucoes" not in s.caminhos()


def test_429_depois_da_retomada_conta_do_zero(banco, servidor, tmp_path):
    s = _cgibs(servidor, RespostaFalsa(429, "", {"Retry-After": "3600"}))
    fonte(banco, "cgibs-resolucoes", "html", s.url("/resolucoes"), parametros=PARAMS)
    amb = ambiente(banco, tmp_path)
    for _ in range(3):
        executor.executar(amb, "cgibs-resolucoes")
    with nbanco.conectar(banco.url_app) as con:
        persistencia.retomar(
            con, "cgibs-resolucoes", ator="kaike", justificativa="órgão liberou", agora=amb.relogio.agora()
        )
    executor.executar(amb, "cgibs-resolucoes")
    assert consulta(banco, "SELECT count(*) AS n FROM coleta.suspensao")[0]["n"] == 1


def test_retry_after_longo_adia_a_proxima_tentativa(banco, servidor, tmp_path):
    s = _cgibs(servidor, RespostaFalsa(429, "", {"Retry-After": "36000"}))  # 10 h
    fonte(banco, "cgibs-resolucoes", "html", s.url("/resolucoes"), parametros=PARAMS)
    amb = ambiente(banco, tmp_path)
    agendador.tique(amb)
    for horas in (1, 6, 9):
        amb.relogio.definir(ONZE_SP.replace(hour=12) + timedelta(hours=horas))
        with nbanco.conectar(banco.url_app) as con:
            assert agendador.vencidas(con, amb.relogio.agora()) == [], f"vencida após {horas} h"
    amb.relogio.definir(ONZE_SP.replace(hour=12) + timedelta(hours=10, minutes=1))
    with nbanco.conectar(banco.url_app) as con:
        assert agendador.vencidas(con, amb.relogio.agora()) == ["cgibs-resolucoes"]


def test_do2_ausente_nao_descarta_a_do1(banco, servidor, tmp_path):
    s = ia.montar(servidor, "2026-11-25", "resolucao_cgibs_5.xml")
    s.rotas.pop("/index.php?p=2026-11-25&dl=2026-11-25-DO2.zip")  # DO2 ainda não saiu (404)
    fonte(banco, "dou-inlabs", "inlabs", s.base, parametros={"url_base": s.base}, intervalo="1 hour")
    amb = ambiente(banco, tmp_path, relogio=RelogioFalso(ONZE_SP), segredos=ia.segredos())
    r = executor.executar(amb, "dou-inlabs")
    assert (r.resultado, r.itens_novos) == ("sucesso", 1)
    s.definir("/index.php?p=2026-11-25&dl=2026-11-25-DO2.zip", ia.zip_de())
    amb.relogio.avancar(timedelta(hours=1))
    executor.executar(amb, "dou-inlabs")
    secoes = {e["secao"] for e in consulta(banco, "SELECT secao FROM coleta.inlabs_edicao")}
    assert {"DO1", "DO2", "DO3"} <= secoes


def test_extra_publicada_tarde_e_lida_na_manha_seguinte(banco, servidor, tmp_path):
    s = ia.montar(servidor, "2026-11-25", "portaria_irrelevante.xml")
    fonte(banco, "dou-inlabs", "inlabs", s.base, parametros={"url_base": s.base}, intervalo="1 hour")
    amb = ambiente(
        banco,
        tmp_path,
        relogio=RelogioFalso(datetime(2026, 11, 26, 0, tzinfo=UTC)),  # 21h SP
        segredos=ia.segredos(),
    )
    executor.executar(amb, "dou-inlabs")
    # extra de 25/11 sai às 23h de SP; o dia vira; às 08h de 26/11 ela ainda é procurada
    s.definir("/index.php?p=2026-11-25&dl=2026-11-25-DO1E.zip", ia.zip_de("resolucao_cgibs_5.xml"))
    amb.relogio.definir(datetime(2026, 11, 26, 11, tzinfo=UTC))
    executor.executar(amb, "dou-inlabs")
    assert (
        consulta(banco, "SELECT count(*) AS n FROM coleta.item WHERE chave_canonica = 'resolucao-cgibs:5/2026'")[0]["n"]
        == 1
    )


def test_silencio_do_dou_mede_a_edicao_e_nao_o_filtro(banco, servidor, tmp_path):
    s = ia.montar(servidor, "2026-11-25", "portaria_irrelevante.xml")  # edição sai, nada passa no filtro
    fonte(
        banco,
        "dou-inlabs",
        "inlabs",
        s.base,
        intervalo="1 hour",
        parametros={"url_base": s.base, "publicacao_esperada": "1d", "dias_uteis": True},
        criado_em=ONZE_SP - timedelta(days=10),
    )
    amb = ambiente(banco, tmp_path, relogio=RelogioFalso(ONZE_SP), segredos=ia.segredos())
    executor.executar(amb, "dou-inlabs")
    assert vigia.verificar_silencio_url(banco.url_app, ONZE_SP + timedelta(hours=20)) == []


def test_fim_da_suspensao_manual_reinicia_a_contagem(banco):
    with nbanco.transacao(banco.url_app) as con:
        fv = criar_fonte(
            con,
            "suframa-noticias",
            criado_em=datetime(2026, 6, 1, tzinfo=UTC),
            parametros={"publicacao_esperada": "3d", "silencio_suspenso_ate": "2026-10-31"},
        )
        con.execute(
            """INSERT INTO coleta.captura (fonte_versao_id, fonte_codigo, url, disparo, iniciada_em, capturada_em,
                 resultado, duracao_ms, hash_normalizado, itens_novos)
               VALUES (%s, 'suframa-noticias', 'https://x', 'agendado', %s, %s, 'sucesso', 1, %s, 2)""",
            (fv, datetime(2026, 6, 20, tzinfo=UTC), datetime(2026, 6, 20, tzinfo=UTC), "0" * 64),
        )
        criar_captura(con, fv, resultado="sem_mudanca", capturada_em=datetime(2026, 11, 1, 12, tzinfo=UTC))
    assert vigia.verificar_silencio_url(banco.url_app, datetime(2026, 11, 1, 12, tzinfo=UTC)) == []
    assert vigia.verificar_silencio_url(banco.url_app, datetime(2026, 11, 5, 12, tzinfo=UTC)) == ["suframa-noticias"]


def test_refiltragem_nao_mascara_fonte_em_falha(banco, servidor, tmp_path):
    s = ia.montar(servidor, "2026-11-25", "resolucao_cgibs_5.xml")
    fonte(banco, "dou-inlabs", "inlabs", s.base, parametros={"url_base": s.base}, intervalo="1 hour")
    amb = ambiente(banco, tmp_path, relogio=RelogioFalso(ONZE_SP), segredos=ia.segredos())
    executor.executar(amb, "dou-inlabs")
    s.definir("/logar.php", RespostaFalsa(503, "fora"))
    amb.relogio.avancar(timedelta(days=1))
    assert executor.executar(amb, "dou-inlabs").resultado == "falha"
    refiltragem.refiltrar(amb, "dou-inlabs", date(2026, 11, 1), date(2026, 11, 30), ator="bianca", justificativa="x")
    estado = consulta(banco, "SELECT estado FROM coleta.saude_em(%s)", amb.relogio.agora())[0]["estado"]
    assert estado == "com_falha"
    tipos = [e["tipo"] for e in consulta(banco, "SELECT tipo FROM nucleo.evento")]
    assert "coleta.fonte_normalizada" not in tipos


def test_refazer_no_planalto_nao_gera_alteracao_de_capitulo(banco, servidor, tmp_path):
    s = servidor()
    s.definir("/lcp214.htm", fixture("planalto/lc214_v1.html"))
    fonte(banco, "planalto-lc214", "planalto_capitulos", s.url("/lcp214.htm"), parametros={"minimo_caracteres": 100})
    amb = ambiente(banco, tmp_path)
    executor.executar(amb, "planalto-lc214")
    s.definir("/lcp214.htm", fixture("planalto/lc214_v2.html"))
    with nbanco.conectar(banco.url_app) as con:
        persistencia.refazer_linha_de_base(
            con,
            "planalto-lc214",
            ator="kaike",
            justificativa="layout",
            agora=amb.relogio.agora() + timedelta(minutes=1),
        )
    amb.relogio.avancar(timedelta(minutes=2))
    executor.executar(amb, "planalto-lc214")
    assert consulta(banco, "SELECT count(*) AS n FROM coleta.item WHERE natureza = 'alteracao_capitulo'")[0]["n"] == 0


def test_variacoes_de_numero_na_citacao_de_lei():
    t = Termos(["Lei Complementar nº 214", "LC 214"])
    for texto in (
        "Lei Complementar n° 214",
        "Lei Complementar nº. 214",
        "LC nº 214/2025",
        "Lei Complementar no 214",
        "lei complementar número 214",
    ):
        assert t.casa(texto), texto
    assert not t.casa("Lei Complementar nº 2140")


def test_redirecionamento_para_acesso_a_informacao_nao_e_login(banco, servidor, tmp_path):
    s = _cgibs(servidor, RespostaFalsa(301, "", {"Location": "/acesso-a-informacao/resolucoes"}))
    s.definir("/acesso-a-informacao/resolucoes", fixture("portais/cgibs_resolucoes_v1.html"))
    fonte(banco, "cgibs-resolucoes", "html", s.url("/resolucoes"), parametros=PARAMS)
    assert executor.executar(ambiente(banco, tmp_path), "cgibs-resolucoes").resultado == "sucesso"
