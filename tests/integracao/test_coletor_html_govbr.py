"""Coletor HTML no Plone do gov.br (homologação de 20/12/2026, fontes da Suframa).

Antes: o botão "Copiar para área de transferência" (link para a própria página) e as tags (`@@search`) viravam
itens com título "link para Copiar para área de transferência" e "CAS", e o texto extraído começava pelo menu de
acessibilidade. Agora: só links de documento, título pelo texto útil do link, `title` do link, `<h1>` ou `<title>`
da página do ato; extração pelo conteúdo principal; `reextrair-html` refaz o texto antigo só para o chatbot.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest

from painel.classificacao import tarefas
from painel.classificacao.extracao import documento
from painel.coleta import executor
from painel.nucleo import banco as nbanco
from tests.integracao.classificacao_aux import contexto, processar_tudo
from tests.integracao.coleta_aux import ambiente, consulta, fixture, fonte
from tests.servidor_falso import RespostaFalsa

LISTA = "/orgao/pt-br/legislacao/decretos"
NOTICIAS = "/orgao/pt-br/assuntos/noticias"


def _montar(servidor):
    s = servidor()
    s.definir("/robots.txt", "User-agent: *\nAllow: /\n")
    s.definir(LISTA, fixture("portais/govbr_plone_lista.html"))
    s.definir(f"{LISTA}/decreto-1-2026", fixture("portais/govbr_plone_documento.html"))
    s.definir(
        f"{LISTA}/nota-explicativa",
        "<html><head><title>Nota explicativa sobre os decretos — Órgão de Exemplo</title></head><body><main>"
        + "<p>Os decretos listados regulamentam a atuação do órgão na área incentivada.</p></main></body></html>",
    )
    s.definir(
        "/orgao/pt-br/arquivos/decreto-2-2026.pdf",
        RespostaFalsa(200, b"%PDF-1.7 decreto 2", {"Content-Type": "application/pdf"}),
    )
    s.definir(NOTICIAS, fixture("portais/govbr_plone_noticias.html"))
    return s


def _itens(banco) -> dict[str, dict]:
    linhas = consulta(
        banco,
        """SELECT o.url, i.titulo, i.chave_canonica, o.titulo_na_fonte FROM coleta.ocorrencia o
             JOIN coleta.item i ON i.id = o.item_id""",
    )
    return {r["url"].split("/orgao/pt-br/", 1)[1]: r for r in linhas}


def test_lista_govbr_so_documentos_com_titulo_util(banco, servidor, tmp_path):
    s = _montar(servidor)
    fonte(banco, "suframa-decretos", "html", s.url(LISTA), parametros={"seletor_conteudo": "#content",
          "regra_chave": "ato"})  # fmt: skip
    r = executor.executar(ambiente(banco, tmp_path), "suframa-decretos")
    assert r.resultado == "sucesso"
    itens = _itens(banco)
    assert set(itens) == {
        "legislacao/decretos/decreto-1-2026",
        "arquivos/decreto-2-2026.pdf",
        "legislacao/decretos/nota-explicativa",
    }  # sem a própria página ("Copiar"), tags (@@search) nem paginação
    d1 = itens["legislacao/decretos/decreto-1-2026"]
    assert (d1["titulo"], d1["chave_canonica"]) == ("Decreto nº 1, de 2 de janeiro de 2026", "decreto:1/2026")
    d2 = itens["arquivos/decreto-2-2026.pdf"]  # "Baixar" é genérico: vale o title do link
    assert (d2["titulo"], d2["chave_canonica"]) == ("Decreto nº 2, de 9 de janeiro de 2026", "decreto:2/2026")
    assert itens["legislacao/decretos/nota-explicativa"]["titulo"] == "Nota explicativa sobre os decretos"
    assert all("Copiar" not in i["titulo"] for i in itens.values())
    pedidos = [q.caminho for q in s.requisicoes]
    assert not any("@@search" in c or "b_start" in c for c in pedidos)  # nem chegou a pedir
    # quebra silenciosa: a contagem segue sobre todos os links do mesmo site (histórico comparável)
    cap = consulta(banco, "SELECT metadados FROM coleta.captura")[0]["metadados"]
    assert cap["total_candidatos"] == 7


def test_noticias_govbr_sem_tags_nem_paginacao(banco, servidor, tmp_path):
    s = _montar(servidor)
    fonte(banco, "suframa-noticias", "html", s.url(NOTICIAS), parametros={"seletor_conteudo": "#content",
          "regra_chave": "ato", "baixar_anexos": False, "minimo_caracteres": 100})  # fmt: skip
    assert executor.executar(ambiente(banco, tmp_path), "suframa-noticias").resultado == "sucesso"
    titulos = sorted(i["titulo"] for i in _itens(banco).values())
    assert titulos == [
        "Conselho aprova projetos industriais com investimentos estimados em R$ 1 bilhão",
        "Órgão promove seminário sobre a regulamentação da Reforma Tributária",
    ]


def _texto(amb, sha: str) -> str:
    return json.loads(amb.armazenamento.abrir(sha))["paginas"][0]["texto"]


def _extracoes(banco):
    return consulta(
        banco,
        """SELECT e.id, e.extrator_versao, e.texto_sha256, d.url FROM classificacao.extracao e
             JOIN coleta.documento_versao dv ON dv.id = e.documento_versao_id
             JOIN coleta.documento d ON d.id = dv.documento_id
            WHERE d.url LIKE '%%decreto-1-2026' ORDER BY e.id""",
    )


def test_extracao_usa_seletor_da_fonte(banco, servidor, tmp_path):
    s = _montar(servidor)
    fonte(banco, "suframa-decretos", "html", s.url(LISTA), parametros={"seletor_conteudo": "#content",
          "regra_chave": "ato", "seletor_documento": "#parent-fieldname-text"})  # fmt: skip
    amb = ambiente(banco, tmp_path)
    executor.executar(amb, "suframa-decretos")
    processar_tudo(contexto(banco, amb))
    (ext,) = _extracoes(banco)
    assert ext["extrator_versao"] == documento.VERSAO
    assert _texto(amb, ext["texto_sha256"]).startswith("Art. 1º Este Decreto")


def test_reextrair_html_refaz_texto_antigo_so_para_o_chatbot(banco, servidor, tmp_path, monkeypatch):
    s = _montar(servidor)
    fonte(banco, "suframa-decretos", "html", s.url(LISTA), parametros={"seletor_conteudo": "#content",
          "regra_chave": "ato"})  # fmt: skip
    amb = ambiente(banco, tmp_path)
    ctx = contexto(banco, amb)
    executor.executar(amb, "suframa-decretos")
    with monkeypatch.context() as m:  # base antiga: extraída pela versão 1 do extrator
        m.setattr(documento, "VERSAO", "painel-doc 1")
        processar_tudo(ctx)
    (antiga,) = _extracoes(banco)
    assert antiga["extrator_versao"] == "painel-doc 1"
    regras_antes = consulta(banco, "SELECT count(*) AS n FROM nucleo.trabalho WHERE tipo LIKE 'classificacao.cla%%'")
    agora = amb.relogio.agora()

    with nbanco.conectar(banco.url_app) as con:
        simulado = tarefas.reextrair_documentos_html(con, ator="teste", justificativa="limpeza gov.br", agora=agora,
                                                     fontes=["suframa-decretos"], simular=True)  # fmt: skip
    assert len(simulado) == 2 and not any(r["trabalho_novo"] for r in simulado)  # página do ato e nota (PDF fora)
    assert (
        consulta(banco, "SELECT count(*) AS n FROM nucleo.trabalho WHERE chave LIKE 'extrair:rehtml:%%'")[0]["n"] == 0
    )

    with nbanco.conectar(banco.url_app) as con:
        resumo = tarefas.reextrair_documentos_html(con, ator="teste", justificativa="limpeza gov.br", agora=agora,
                                                   fontes=["suframa-decretos"])  # fmt: skip
        assert all(r["trabalho_novo"] for r in resumo) and len(resumo) == 2
        de_novo = tarefas.reextrair_documentos_html(con, ator="teste", justificativa="de novo", agora=agora)
        assert not any(r["trabalho_novo"] for r in de_novo)  # idempotente enquanto na fila
    processar_tudo(ctx)

    antiga2, nova = _extracoes(banco)
    assert antiga2["id"] == antiga["id"] and nova["extrator_versao"] == documento.VERSAO
    texto = _texto(amb, nova["texto_sha256"])
    assert texto.startswith("Decreto nº 1, de 2 de janeiro de 2026") and "Ir para" not in texto
    # só indexação: nenhuma classificação nova
    assert consulta(banco, "SELECT count(*) AS n FROM nucleo.trabalho WHERE tipo LIKE 'classificacao.cla%%'") == (
        regras_antes
    )
    with nbanco.conectar(banco.url_app) as con:
        assert tarefas.reextrair_documentos_html(con, ator="teste", justificativa="de novo", agora=agora) == []
    aud = consulta(banco, "SELECT entidade_id, justificativa FROM nucleo.auditoria WHERE operacao = 'reextrair_html'")
    assert [a["entidade_id"] for a in aud] == ["suframa-decretos", "*", "*"]


def test_reextrair_html_exige_justificativa_e_fonte_conhecida(banco):
    agora = datetime(2026, 12, 20, 12, tzinfo=UTC)
    with nbanco.conectar(banco.url_app) as con:
        with pytest.raises(ValueError, match="justificativa"):
            tarefas.reextrair_documentos_html(con, ator="teste", justificativa=" ", agora=agora)
        with pytest.raises(ValueError, match="desconhecida"):
            tarefas.reextrair_documentos_html(con, ator="teste", justificativa="x", agora=agora, fontes=["nao-existe"])
