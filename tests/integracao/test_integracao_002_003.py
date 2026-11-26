"""003-T14: a classificação (002) usa o Perfil Fiscal real (LeitorPerfil) e grava a versão do perfil."""

from pathlib import Path

from painel.coleta import executor
from painel.nucleo import banco as nbanco
from painel.referencia import semente
from painel.referencia.perfil import LeitorPerfil
from tests.fixtures.pdf.gerador import pdf_texto
from tests.integracao.classificacao_aux import contexto, processar_tudo
from tests.integracao.coleta_aux import ambiente, consulta, fonte
from tests.servidor_falso import RespostaFalsa

RAIZ = Path(__file__).resolve().parents[2]


def test_classificacao_com_perfil_real(banco, servidor, tmp_path):
    with nbanco.conectar(banco.url_app) as con:
        semente.semear(con, raiz=RAIZ / "config")
    pdf = pdf_texto(
        tmp_path / "r.pdf",
        [
            "RESOLUÇÃO CGIBS Nº 9, DE 1º DE JUNHO DE 2026. Regulamenta o split payment do IBS e da CBS.",
            "Art. 3º Esta Resolução entra em vigor em 1º de janeiro de 2027.",
        ],
    ).read_bytes()
    s = servidor()
    s.definir("/robots.txt", "")
    s.definir(
        "/res",
        "<html><body><main>"
        + "Resoluções do Comitê Gestor do IBS no portal. " * 6
        + '<a href="/r9.pdf">Resolução CGIBS nº 9/2026</a></main></body></html>',
    )
    s.definir("/r9.pdf", RespostaFalsa(200, pdf, {"Content-Type": "application/pdf"}))
    fonte(
        banco, "cgibs-resolucoes", "html", s.url("/res"), parametros={"seletor_conteudo": "main", "regra_chave": "ato"}
    )
    amb = ambiente(banco, tmp_path)
    executor.executar(amb, "cgibs-resolucoes")

    def perfil_vigente():
        with nbanco.conectar(banco.url_app) as con:
            return LeitorPerfil().vigente(con).para_regras()

    processar_tudo(contexto(banco, amb, perfil=perfil_vigente))
    c = consulta(banco, "SELECT temas, perfil_versao, vigencia_estado FROM classificacao.vigente")[0]
    assert "split_payment" in c["temas"] and c["perfil_versao"].startswith("perfil-0/")
    assert c["vigencia_estado"] == "identificada"
