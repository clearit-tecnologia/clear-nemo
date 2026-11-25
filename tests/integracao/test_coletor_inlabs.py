import json
import logging
from datetime import UTC, datetime, timedelta

from painel.coleta import executor
from painel.nucleo.tempo import RelogioFalso
from tests.integracao import inlabs_aux as ia
from tests.integracao.coleta_aux import ambiente, consulta, fonte
from tests.servidor_falso import RespostaFalsa

ONZE_SP = datetime(2026, 11, 25, 14, tzinfo=UTC)  # 11:00 em São Paulo (quarta-feira)


def _fonte(banco, s):
    fonte(banco, "dou-inlabs", "inlabs", s.base, parametros={"url_base": s.base}, intervalo="1 hour")


def test_materias_selecionadas_viram_itens_com_xml_arquivado(banco, servidor, tmp_path):
    s = ia.montar(servidor, "2026-11-25", "resolucao_cgibs_5.xml", "portaria_irrelevante.xml")
    _fonte(banco, s)
    amb = ambiente(banco, tmp_path, relogio=RelogioFalso(ONZE_SP), segredos=ia.segredos())
    r = executor.executar(amb, "dou-inlabs")
    assert (r.resultado, r.itens_novos) == ("sucesso", 1)
    item = consulta(
        banco,
        "SELECT i.*, d.url AS doc_url, dv.sha256 FROM coleta.item i "
        "JOIN coleta.documento d ON d.item_id = i.id "
        "JOIN coleta.documento_versao dv ON dv.documento_id = d.id",
    )[0]
    assert item["chave_canonica"] == "resolucao-cgibs:5/2026"
    assert item["doc_url"] == "inlabs://2026-11-25/DO1/resolucao_cgibs_5.xml"
    assert amb.armazenamento.verificar(item["sha256"])
    # edição já processada: nenhuma requisição nova
    antes = len(s.requisicoes)
    assert executor.executar(amb, "dou-inlabs").resultado == "sem_mudanca"
    assert len(s.requisicoes) == antes


def test_mesma_resolucao_do_cgibs_e_do_dou_vira_um_item(banco, servidor, tmp_path):
    s = ia.montar(servidor, "2026-11-25", "resolucao_cgibs_5.xml")
    s.definir(
        "/resolucoes",
        "<html><body><main>"
        + "Resoluções do Comitê Gestor do IBS. " * 8
        + '<a href="/r5.pdf">Resolução CGIBS nº 5/2026</a></main></body></html>',
    )
    s.definir("/r5.pdf", RespostaFalsa(200, b"%PDF r5", {"Content-Type": "application/pdf"}))
    fonte(
        banco,
        "cgibs-resolucoes",
        "html",
        s.url("/resolucoes"),
        parametros={"seletor_conteudo": "main", "regra_chave": "ato"},
    )
    _fonte(banco, s)
    amb = ambiente(banco, tmp_path, relogio=RelogioFalso(ONZE_SP), segredos=ia.segredos())
    executor.executar(amb, "cgibs-resolucoes")
    r = executor.executar(amb, "dou-inlabs")
    assert r.itens_novos == 0
    assert consulta(banco, "SELECT count(*) AS n FROM coleta.item")[0]["n"] == 1
    oc = consulta(banco, "SELECT fonte_codigo FROM coleta.ocorrencia ORDER BY id")
    assert [o["fonte_codigo"] for o in oc] == ["cgibs-resolucoes", "dou-inlabs"]
    assert (
        consulta(banco, "SELECT count(*) AS n FROM nucleo.evento WHERE tipo = 'coleta.ocorrencia_adicionada'")[0]["n"]
        == 1
    )


def test_credencial_ausente_e_recusada_sem_vazar_senha(banco, servidor, tmp_path, caplog):
    s = ia.montar(servidor, "2026-11-25", "resolucao_cgibs_5.xml", login_ok=False)
    _fonte(banco, s)
    with caplog.at_level(logging.DEBUG):
        r1 = executor.executar(
            ambiente(banco, tmp_path, relogio=RelogioFalso(ONZE_SP), segredos=ia.segredos(email=None, senha=None)),
            "dou-inlabs",
        )
        r2 = executor.executar(
            ambiente(banco, tmp_path, relogio=RelogioFalso(ONZE_SP), segredos=ia.segredos()), "dou-inlabs"
        )
    assert r1.tipo_falha == "credencial_ausente"
    assert r2.tipo_falha == "credencial_recusada"
    assert [c for c in s.caminhos() if c == "/logar.php"] == ["/logar.php"]  # login não repetido
    tipos = [e["tipo"] for e in consulta(banco, "SELECT tipo FROM nucleo.evento ORDER BY id")]
    assert tipos == [
        "coleta.falha",
        "seguranca.credencial_ausente",
        "coleta.falha",
        "seguranca.credencial_recusada",
        "seguranca.acesso_bloqueado",  # login recusado suspende a fonte (D001-17)
    ]
    from painel.nucleo.logs import FormatadorJson

    registros = "\n".join(FormatadorJson().format(r) for r in caplog.records)
    detalhes = " ".join(c["detalhe"] or "" for c in consulta(banco, "SELECT detalhe FROM coleta.captura"))
    payloads = json.dumps([e["payload"] for e in consulta(banco, "SELECT payload FROM nucleo.evento")])
    for texto in (registros, detalhes, payloads):
        assert ia.SENHA not in texto


def test_zip_ausente_antes_e_depois_do_prazo(banco, servidor, tmp_path):
    s = ia.montar(servidor, "2026-11-25")
    _fonte(banco, s)
    relogio = RelogioFalso(datetime(2026, 11, 25, 10, tzinfo=UTC))  # 07:00 em SP
    amb = ambiente(banco, tmp_path, relogio=relogio, segredos=ia.segredos())
    assert executor.executar(amb, "dou-inlabs").resultado == "sucesso"
    relogio.avancar(timedelta(hours=4))  # 11:00 em SP
    r = executor.executar(amb, "dou-inlabs")
    assert (r.resultado, r.tipo_falha) == ("falha", "zip_ausente")


def test_zip_invalido(banco, servidor, tmp_path):
    s = ia.montar(servidor, "2026-11-25")
    s.definir(
        "/index.php?p=2026-11-25&dl=2026-11-25-DO1.zip",
        RespostaFalsa(200, b"PK\x03\x04 corrompido", {"Content-Type": "application/zip"}),
    )
    _fonte(banco, s)
    amb = ambiente(banco, tmp_path, relogio=RelogioFalso(ONZE_SP), segredos=ia.segredos())
    assert executor.executar(amb, "dou-inlabs").tipo_falha == "zip_invalido"
