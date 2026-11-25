import json
import logging
from datetime import UTC, datetime

from painel.coleta import executor
from painel.coleta.contrato import Anexo, Candidato, FalhaColeta, ResultadoColeta
from painel.coleta.normalizacao import hash_texto
from painel.nucleo import banco as nbanco
from painel.nucleo.arquivos import Armazenamento
from painel.nucleo.tempo import RelogioFalso
from tests.integracao.auxiliares import criar_fonte

TEXTO_PAGINA = "Texto da norma que nunca pode ir para evento operacional " * 5


class ColetorTeste:
    tipo = "html"
    Parametros = None

    def __init__(self, comportamento):
        self.comportamento = comportamento

    def coletar(self, fonte, ctx):
        return self.comportamento(fonte, ctx)


def amb(banco, tmp_path, comportamento, relogio=None):
    return executor.Ambiente(
        url_banco=banco.url_app,
        armazenamento=Armazenamento(tmp_path),
        contato="c@x",
        relogio=relogio or RelogioFalso(datetime(2026, 11, 25, 12, tzinfo=UTC)),
        coletores={"html": ColetorTeste(comportamento)},
        intervalo_dominio_s=0,
        dormir=lambda s: None,
    )


def _sucesso(fonte, ctx):
    return ResultadoColeta(
        hash_normalizado=hash_texto("a"),
        url=fonte.url,
        candidatos=[
            Candidato(
                url=fonte.url + "/r5.pdf",
                titulo="Resolução CGIBS nº 5/2026",
                natureza="documento",
                chave_canonica="resolucao-cgibs:5/2026",
                anexo=Anexo(url=fonte.url + "/r5.pdf", conteudo=b"%PDF r5"),
            )
        ],
    )


def test_falha_de_uma_fonte_nao_interrompe_as_outras(banco, tmp_path):
    with nbanco.transacao(banco.url_app) as con:
        criar_fonte(con, "fonte-a", url="https://a.gov.br/x")
        criar_fonte(con, "fonte-b", url="https://b.gov.br/x")

    def comportamento(fonte, ctx):
        if fonte.codigo == "fonte-a":
            raise KeyError(TEXTO_PAGINA)  # erro inesperado
        return _sucesso(fonte, ctx)

    res = executor.executar_varias(amb(banco, tmp_path, comportamento), ["fonte-a", "fonte-b"])
    assert [(r.fonte, r.resultado, r.tipo_falha) for r in res] == [
        ("fonte-a", "falha", "erro_interno"),
        ("fonte-b", "sucesso", None),
    ]
    with nbanco.conectar(banco.url_app) as con:
        assert con.execute("SELECT count(*) AS n FROM coleta.item").fetchone()["n"] == 1
        estados = {r["codigo"]: r["estado"] for r in con.execute("SELECT * FROM coleta.fonte_saude")}
    assert estados["fonte-a"] == "com_falha"


def test_conteudo_curto_e_falha_e_payload_sem_texto_da_pagina(banco, tmp_path, caplog):
    with nbanco.transacao(banco.url_app) as con:
        criar_fonte(con)

    def comportamento(fonte, ctx):
        raise FalhaColeta("conteudo_curto", "conteúdo com 50 caracteres (mínimo 200)")

    with caplog.at_level(logging.INFO):
        r = executor.executar(amb(banco, tmp_path, comportamento), "cgibs-resolucoes")
    assert (r.resultado, r.tipo_falha) == ("falha", "conteudo_curto")
    with nbanco.conectar(banco.url_app) as con:
        cap = con.execute("SELECT * FROM coleta.captura").fetchone()
        ev = con.execute("SELECT * FROM nucleo.evento WHERE tipo = 'coleta.falha'").fetchone()
    assert cap["resultado"] == "falha" and cap["hash_normalizado"] is None
    assert ev["categoria"] == "operacional" and ev["chave_agrupamento"] == "falha:cgibs-resolucoes"
    assert set(ev["payload"]) == {
        "fonte_codigo",
        "fonte_nome",
        "url",
        "tipo_falha",
        "tentativas",
        "ocorrido_em",
        "ultimo_sucesso_em",
        "captura_id",
    }


def test_erro_interno_nao_vaza_texto_da_pagina(banco, tmp_path):
    with nbanco.transacao(banco.url_app) as con:
        criar_fonte(con)

    def comportamento(fonte, ctx):
        raise ValueError(TEXTO_PAGINA)

    executor.executar(amb(banco, tmp_path, comportamento), "cgibs-resolucoes")
    with nbanco.conectar(banco.url_app) as con:
        cap = con.execute("SELECT detalhe FROM coleta.captura").fetchone()
        payloads = [json.dumps(e["payload"]) for e in con.execute("SELECT payload FROM nucleo.evento")]
    assert "Texto da norma" not in cap["detalhe"]
    assert all("Texto da norma" not in p for p in payloads)


def test_sem_mudanca_e_normalizacao(banco, tmp_path):
    with nbanco.transacao(banco.url_app) as con:
        criar_fonte(con)
    estado = {"falhar": False}

    def comportamento(fonte, ctx):
        if estado["falhar"]:
            raise FalhaColeta("http", "HTTP 500")
        return _sucesso(fonte, ctx)

    a = amb(banco, tmp_path, comportamento)
    assert executor.executar(a, "cgibs-resolucoes").resultado == "sucesso"
    assert executor.executar(a, "cgibs-resolucoes").resultado == "sem_mudanca"
    estado["falhar"] = True
    executor.executar(a, "cgibs-resolucoes")
    executor.executar(a, "cgibs-resolucoes")
    estado["falhar"] = False
    assert executor.executar(a, "cgibs-resolucoes").resultado == "sem_mudanca"
    with nbanco.conectar(banco.url_app) as con:
        tipos = [e["tipo"] for e in con.execute("SELECT tipo FROM nucleo.evento ORDER BY id")]
        base = con.execute("SELECT linha_de_base FROM coleta.item").fetchone()["linha_de_base"]
    assert tipos == [
        "coleta.item_criado",
        "coleta.documento_nova_versao",
        "coleta.linha_de_base_concluida",
        "coleta.falha",
        "coleta.falha",
        "coleta.fonte_normalizada",
    ]
    assert base is True  # primeira coleta da fonte = linha de base (D001-14)


def test_execucao_dupla_e_ignorada(banco, tmp_path):
    with nbanco.transacao(banco.url_app) as con:
        criar_fonte(con)
    a = amb(banco, tmp_path, _sucesso)
    with nbanco.conectar(banco.url_app, autocommit=True) as outro:
        outro.execute("SELECT pg_advisory_lock(%s, hashtext('cgibs-resolucoes'))", (executor.TRAVA_FONTE,))
        assert executor.executar(a, "cgibs-resolucoes") is None
