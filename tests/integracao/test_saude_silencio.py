"""D001-16: saúde do coletor (24 h), silêncio da fonte e quebra silenciosa."""

from datetime import UTC, datetime, timedelta

from painel.coleta import executor, vigia
from painel.nucleo import banco as nbanco
from painel.nucleo.tempo import RelogioFalso
from tests.integracao.auxiliares import criar_captura, criar_fonte
from tests.integracao.coleta_aux import ambiente, consulta, fixture, fonte

QUARTA_12H = datetime(2026, 11, 25, 15, tzinfo=UTC)  # 12:00 em SP


def _fonte_silencio(banco, *, esperada="1d", dias_uteis=True, suspenso_ate=None):
    params = {"publicacao_esperada": esperada, "dias_uteis": dias_uteis}
    if suspenso_ate:
        params["silencio_suspenso_ate"] = suspenso_ate
    with nbanco.transacao(banco.url_app) as con:
        fv = criar_fonte(con, "dou-inlabs", parametros=params, criado_em=QUARTA_12H - timedelta(days=30))
        con.execute(
            """INSERT INTO coleta.captura (fonte_versao_id, fonte_codigo, url, disparo, iniciada_em, capturada_em,
                 resultado, duracao_ms, hash_normalizado, itens_novos)
               VALUES (%s, 'dou-inlabs', 'https://x', 'agendado', %s, %s, 'sucesso', 1, %s, 3)""",
            (fv, QUARTA_12H, QUARTA_12H, "0" * 64),
        )
        return fv


def test_silencio_conta_so_dias_uteis_e_alerta_uma_vez(banco):
    fv = _fonte_silencio(banco)
    relogio = RelogioFalso(QUARTA_12H + timedelta(hours=29))
    with nbanco.transacao(banco.url_app) as con:  # a coleta segue funcionando, sem item novo
        criar_captura(con, fv, resultado="sem_mudanca", capturada_em=relogio.agora())
    assert vigia.verificar_silencio_url(banco.url_app, relogio.agora()) == []  # 29 h < 30 h
    relogio.avancar(timedelta(hours=2))
    assert vigia.verificar_silencio_url(banco.url_app, relogio.agora()) == ["dou-inlabs"]
    assert vigia.verificar_silencio_url(banco.url_app, relogio.agora()) == []  # um por episódio
    ev = consulta(banco, "SELECT categoria, payload FROM nucleo.evento WHERE tipo = 'coleta.fonte_em_silencio'")
    assert ev[0]["categoria"] == "operacional" and ev[0]["payload"]["limite_horas"] == 30.0


def test_fim_de_semana_nao_conta(banco):
    sexta = datetime(2026, 11, 27, 15, tzinfo=UTC)
    with nbanco.transacao(banco.url_app) as con:
        fv = criar_fonte(
            con,
            "dou-inlabs",
            parametros={"publicacao_esperada": "1d", "dias_uteis": True},
            criado_em=sexta - timedelta(days=30),
        )
        con.execute(
            """INSERT INTO coleta.captura (fonte_versao_id, fonte_codigo, url, disparo, iniciada_em, capturada_em,
                 resultado, duracao_ms, hash_normalizado, itens_novos)
               VALUES (%s, 'dou-inlabs', 'https://x', 'agendado', %s, %s, 'sucesso', 1, %s, 3)""",
            (fv, sexta, sexta, "0" * 64),
        )
        criar_captura(con, fv, resultado="sem_mudanca", capturada_em=sexta + timedelta(days=3))
    segunda_10h = datetime(2026, 11, 30, 13, tzinfo=UTC)  # 12 h úteis na sexta + 10 h na segunda
    assert vigia.verificar_silencio_url(banco.url_app, segunda_10h) == []


def test_silencio_suspenso_manualmente(banco):
    fv = _fonte_silencio(banco, suspenso_ate="2026-12-31")
    agora = QUARTA_12H + timedelta(days=5)
    with nbanco.transacao(banco.url_app) as con:
        criar_captura(con, fv, resultado="sem_mudanca", capturada_em=agora)
    assert vigia.verificar_silencio_url(banco.url_app, agora) == []


def test_quebra_silenciosa_lista_reduzida(banco, servidor, tmp_path):
    s = servidor()
    s.definir("/robots.txt", "")
    s.definir("/arquivos/resolucao-cgibs-4-2026.pdf", b"%PDF 4")
    s.definir("/arquivos/resolucao-cgibs-5-2026.pdf", b"%PDF 5")
    pagina = fixture("portais/cgibs_resolucoes_v1.html")
    variantes = [pagina, pagina.replace(b"</main>", b"<p>a</p></main>"), pagina.replace(b"</main>", b"<p>b</p></main>")]
    sem_links = pagina.replace(b"resolucao-cgibs-", b"x-").replace(b".pdf", b".htm")
    s.definir("/resolucoes", *variantes, sem_links)
    fonte(
        banco,
        "cgibs-resolucoes",
        "html",
        s.url("/resolucoes"),
        parametros={"seletor_conteudo": "main", "regra_chave": "ato", "filtro_link": r"\.pdf$"},
    )
    amb = ambiente(banco, tmp_path)
    for _ in range(3):
        assert executor.executar(amb, "cgibs-resolucoes").resultado in ("sucesso", "sem_mudanca")
    r = executor.executar(amb, "cgibs-resolucoes")
    assert (r.resultado, r.tipo_falha) == ("falha", "lista_reduzida")
