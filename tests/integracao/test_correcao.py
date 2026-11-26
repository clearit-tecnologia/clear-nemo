"""CA002-08, CA002-20 (D002-15: trecho da norma obrigatório) e CA002-06 (fila de revisão)."""

from datetime import date

import psycopg
import pytest

from painel.classificacao import correcao
from painel.coleta import executor
from painel.nucleo import banco as nbanco
from tests.fixtures.pdf.gerador import pdf_texto
from tests.integracao.classificacao_aux import contexto, processar_tudo
from tests.integracao.coleta_aux import ambiente, consulta, fonte
from tests.servidor_falso import RespostaFalsa

TRECHO = "O cadastro deverá observar o calendário divulgado pelo Comitê Gestor em 04/01/2027"


def _item_sem_vigencia(banco, servidor, tmp_path):
    pdf = pdf_texto(
        tmp_path / "r5.pdf",
        [
            "RESOLUÇÃO CGIBS Nº 5, DE 12 DE MARÇO DE 2026. Dispõe sobre o cadastro do IBS.",
            TRECHO + ".",
        ],
    ).read_bytes()
    s = servidor()
    s.definir("/robots.txt", "")
    s.definir(
        "/resolucoes",
        "<html><body><main>"
        + "Resoluções do Comitê Gestor do IBS no portal. " * 6
        + '<a href="/r5.pdf">Resolução CGIBS nº 5/2026</a></main></body></html>',
    )
    s.definir("/r5.pdf", RespostaFalsa(200, pdf, {"Content-Type": "application/pdf"}))
    fonte(banco, "cgibs-resolucoes", "html", s.url("/resolucoes"), parametros={"seletor_conteudo": "main"})
    amb = ambiente(banco, tmp_path)
    executor.executar(amb, "cgibs-resolucoes")
    processar_tudo(contexto(banco, amb))
    item = consulta(banco, "SELECT item_id::text AS id FROM classificacao.vigente")[0]["id"]
    return amb, item


def test_vigencia_nao_identificada_vai_para_a_fila_e_correcao_cria_versao(banco, servidor, tmp_path):
    amb, item = _item_sem_vigencia(banco, servidor, tmp_path)
    fila_rev = consulta(banco, "SELECT motivo FROM classificacao.fila_revisao")
    assert [f["motivo"] for f in fila_rev] == ["vigencia_nao_identificada"]  # CA002-06
    with nbanco.conectar(banco.url_app) as con:
        _cid, numero = correcao.corrigir(
            con,
            amb.armazenamento,
            item,
            ator="bianca",
            justificativa="vigência conforme calendário",
            datas=[correcao.DataInformada("vigencia", date(2027, 1, 4), TRECHO)],
        )
    assert numero == 2
    versoes = consulta(
        banco,
        "SELECT numero, origem, anterior_id IS NOT NULL AS tem_anterior "
        "FROM classificacao.classificacao ORDER BY numero",
    )
    assert [(v["numero"], v["origem"], v["tem_anterior"]) for v in versoes] == [
        (1, "automatica", False),
        (2, "humano", True),
    ]
    assert consulta(banco, "SELECT count(*) AS n FROM classificacao.fila_revisao")[0]["n"] == 0
    aud = consulta(banco, "SELECT antes, depois, justificativa FROM nucleo.auditoria")[0]
    assert aud["antes"]["numero"] == 1 and aud["depois"]["datas"][0]["data"] == "2027-01-04"
    with nbanco.conectar(banco.url_app) as con, pytest.raises(psycopg.errors.InsufficientPrivilege):
        con.execute("UPDATE classificacao.classificacao SET origem = 'humano'")


@pytest.mark.parametrize(
    ("trecho", "mensagem"),
    [
        ("", "trecho da norma"),
        ("Esta Resolução entra em vigor em 04/01/2027", "não está no texto"),
        ("observar o calendário divulgado pelo Comitê Gestor em 04/01/2027", None),
    ],
)
def test_trecho_obrigatorio_e_conferido(banco, servidor, tmp_path, trecho, mensagem):
    amb, item = _item_sem_vigencia(banco, servidor, tmp_path)
    with nbanco.conectar(banco.url_app) as con:
        if mensagem is None:
            with pytest.raises(correcao.CorrecaoInvalida, match="não aparece no trecho"):
                correcao.corrigir(
                    con,
                    amb.armazenamento,
                    item,
                    ator="bianca",
                    justificativa="x",
                    datas=[correcao.DataInformada("vigencia", date(2027, 2, 1), trecho)],
                )
        else:
            with pytest.raises(correcao.CorrecaoInvalida, match=mensagem):
                correcao.corrigir(
                    con,
                    amb.armazenamento,
                    item,
                    ator="bianca",
                    justificativa="x",
                    datas=[correcao.DataInformada("vigencia", date(2027, 1, 4), trecho)],
                )
    assert consulta(banco, "SELECT count(*) AS n FROM classificacao.classificacao")[0]["n"] == 1


def test_sem_justificativa_recusa(banco, servidor, tmp_path):
    amb, item = _item_sem_vigencia(banco, servidor, tmp_path)
    with nbanco.conectar(banco.url_app) as con, pytest.raises(correcao.CorrecaoInvalida, match="justificativa"):
        correcao.corrigir(con, amb.armazenamento, item, ator="bianca", justificativa=" ", tipo="resolucao")
