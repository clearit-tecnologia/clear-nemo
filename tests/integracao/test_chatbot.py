"""Chatbot (spec 007) sobre a semente da demo: CA007-01, 02, 03, 04 e 06, máscara (D007-08), histórico só para
administradoras (D007-03), CSRF e tabelas do SVRS (D007-06)."""

from __future__ import annotations

import pytest

from painel import chatbot, demo
from painel.chatbot import embeddings, persistencia, resposta
from painel.coleta import catalogo
from painel.nucleo import banco as nbanco
from painel.nucleo import tempo
from painel.nucleo.arquivos import Armazenamento
from painel.nucleo.ia.configuracao import carregar_tarefas
from painel.nucleo.tempo import RelogioFalso
from painel.web.app import criar_app
from tests.apoio.web import INICIO, ClienteWeb, config
from tests.integracao.perfil_aux import RAIZ

pytestmark = pytest.mark.integracao

CPF_FICTICIO = "529.982.247-25"  # DV válido, número de exemplo amplamente usado em documentação


@pytest.fixture
def semeado(banco, tmp_path, monkeypatch):
    monkeypatch.chdir(RAIZ)
    monkeypatch.setenv("PAINEL_AMBIENTE", "demo")
    arm = Armazenamento(tmp_path / "arquivos")
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        with con.transaction():
            catalogo.sincronizar(con, RAIZ / "config" / "fontes.yaml", ator="teste", justificativa="carga de teste")
        demo.semear(con, ["007"], tempo.hoje_local(RelogioFalso(INICIO)), armazenamento=arm)
    return banco, arm


def _cliente(semeado, usuario="ana") -> ClienteWeb:
    banco, arm = semeado
    c = ClienteWeb(criar_app(config(banco.url_app), RelogioFalso(INICIO), armazenamento=arm))
    assert c.entrar(usuario).status_code == 303
    return c


def _con(semeado):
    return nbanco.conectar(semeado[0].url_app, autocommit=True)


def _chamadas_ia(semeado) -> int:
    with _con(semeado) as con:
        return con.execute("SELECT count(*) AS n FROM nucleo.ia_chamada WHERE tarefa = 'chat_resposta'").fetchone()["n"]


def _ultima(semeado, texto: str, ator_id: str = "teste:ana") -> dict:
    """Resposta da pergunta feita pelo próprio teste (texto já mascarado + ator). Não ordena por `criado_em`: a semente
    grava com o relógio do sistema e a web com o relógio falso, e as perguntas da semente repetem textos do teste."""
    with _con(semeado) as con:
        linhas = con.execute(
            """SELECT p.texto, p.mascaras, p.origem, p.ator_id, r.* FROM chatbot.pergunta p
                 JOIN chatbot.resposta r ON r.pergunta_id = p.id WHERE p.texto = %s AND p.ator_id = %s""",
            (texto, ator_id),
        ).fetchall()
    assert len(linhas) == 1, linhas
    return linhas[0]


def _item(prefixo: str) -> str:
    from painel.demo import etapa_004

    y = next(y for y in etapa_004.carregar_dados().itens if y.id.startswith(prefixo))
    return str(demo.id_demo("004", y.id))


def test_semente_007_indexa_so_oficiais_e_grava_exemplos(semeado):
    with _con(semeado) as con:
        papeis = {r["papel"] for r in con.execute(
            "SELECT DISTINCT i.papel FROM chatbot.trecho t JOIN coleta.item i ON i.id = t.item_id")}  # fmt: skip
        assert papeis == {"oficial"}
        res = {r["resultado"] for r in con.execute(
            "SELECT r.resultado FROM chatbot.resposta r JOIN chatbot.pergunta p ON p.id = r.pergunta_id "
            "WHERE p.origem = 'semente'")}  # fmt: skip
        assert res == {"respondida", "sem_base_limiar"}
        assert con.execute("SELECT count(*) AS n FROM chatbot.vetor").fetchone()["n"] > 0
        # idempotente: rodar de novo não duplica nada
        antes = con.execute("SELECT count(*) AS n FROM chatbot.pergunta").fetchone()["n"]
        r = demo.semear(con, ["007"], tempo.hoje_local(RelogioFalso(INICIO)), armazenamento=semeado[1])["007"]
        assert r["trechos_novos"] == 0 and r["perguntas_gravadas"] == 0
        assert con.execute("SELECT count(*) AS n FROM chatbot.pergunta").fetchone()["n"] == antes


def test_ca01_resposta_cita_o_ato_com_link_e_captura(semeado):
    c = _cliente(semeado)
    antes = _chamadas_ia(semeado)
    r = c.enviar("/chat", {"pergunta": "Como funciona o split payment?"})
    assert r.status_code == 200, r.text
    assert f'href="/itens/{_item("07-")}"' in r.text
    assert "Resolução CGIBS nº 41/2026" in r.text and "capturado em" in r.text
    assert "Disciplina o recolhimento na liquidação financeira (split payment)" in r.text
    assert 'href="#cit-1"' in r.text and "Respondida com base nas fontes" in r.text
    assert _chamadas_ia(semeado) == antes + 1  # uma chamada registrada em ia_chamada
    u = _ultima(semeado, "Como funciona o split payment?")
    assert u["resultado"] == "respondida" and u["ia_chamada_id"] is not None and u["origem"] == "web"
    assert "[1]" not in u["frases"][0]["texto"] and u["frases"][0]["citacoes"] == [1]


def test_ca02_tema_ausente_nao_sei_sem_chamar_ia(semeado):
    c = _cliente(semeado, "leo")  # D007-01: leitura usa o chatbot
    antes = _chamadas_ia(semeado)
    r = c.enviar("/chat", {"pergunta": "Quais são as regras do IPVA?"})
    assert r.status_code == 200
    assert "Não encontrei base nas fontes coletadas para responder." in r.text
    assert "Documentos encontrados" not in r.text and "chat-frases" not in r.text
    assert _chamadas_ia(semeado) == antes
    assert _ultima(semeado, "Quais são as regras do IPVA?", "teste:leo")["resultado"] == "sem_base_limiar"


def test_ca03_citacao_invalida_vira_nao_sei(semeado):
    _banco, arm = semeado
    cfg = chatbot.carregar()

    def gerador_mentiroso(trechos, lexemas):
        return '{"tipo": "resposta", "frases": [{"texto": "Vale para tudo.", "citacoes": [9]}]}'

    with _con(semeado) as con:
        dep = resposta.Dependencias(con, arm, tempo.RelogioSistema(), "demo", cfg, carregar_tarefas(),
                                    embeddings.carregar(), gerador=gerador_mentiroso)  # fmt: skip
        r = resposta.responder(dep, "Como funciona o split payment?",
                               persistencia.Autor("semente", "teste", "Teste", "administradora"))  # fmt: skip
    assert r.resultado == "substituida_citacao" and r.frases == []
    assert r.mensagens_fixas == [cfg.mensagens.sem_base] and r.chamadas_ia == 1
    u = _ultima(semeado, "Como funciona o split payment?", "teste")
    assert u["motivo_substituicao"].startswith("citação fora de 1..")


def test_ca04_manchete_complementar_nao_fundamenta(semeado):
    c = _cliente(semeado)
    r = c.enviar("/chat", {"pergunta": "O governo estuda proposta no Ministério da Fazenda?"})
    assert r.status_code == 200
    assert "Não encontrei fonte oficial" in r.text
    assert "Sinais de mercado (não oficial)" in r.text and "Governo estuda crédito presumido de IBS na ZFM" in r.text
    assert "Documentos encontrados" not in r.text
    u = _ultima(semeado, "O governo estuda proposta no Ministério da Fazenda?")
    assert u["resultado"] == "sem_base_oficial" and u["frases"] == [] and len(u["sinais"]) == 1
    # defesa no banco: trecho de item complementar é recusado
    noticia = _item("03-")
    with _con(semeado) as con, pytest.raises(Exception, match="não é de fonte oficial"):
        con.execute(
            """INSERT INTO chatbot.trecho (origem, item_id, extracao_id, ordem, texto, texto_sha256, tokens_aprox,
                 fatiador_versao)
               VALUES ('norma', %s, (SELECT min(id) FROM classificacao.extracao), 0, 'x', %s, 1, 1)""",
            (noticia, "0" * 64),
        )


def test_ca06_pedido_de_calculo_mensagem_primeiro_e_regras(semeado):
    c = _cliente(semeado)
    r = c.enviar("/chat", {"pergunta": "Quanto vou pagar de CBS sobre R$ 50 mil?"})
    assert r.status_code == 200
    assert "O painel não calcula tributos" in r.text and "Documentos encontrados" in r.text
    assert r.text.index("O painel não calcula tributos") < r.text.index("Documentos encontrados")
    u = _ultima(semeado, "Quanto vou pagar de CBS sobre R$ 50 mil?")
    assert u["pedido_calculo"] and u["resultado"] == "respondida" and u["frases"]
    assert all("R$" not in f["texto"] for f in u["frases"])


def test_mascara_cpf_antes_de_buscar_gravar_e_exibir(semeado):
    c = _cliente(semeado)
    r = c.enviar("/chat", {"pergunta": f"O cliente {CPF_FICTICIO} entra no split payment?"})
    assert r.status_code == 200
    assert CPF_FICTICIO not in r.text and "[CPF]" in r.text and "mascarado" in r.text
    u = _ultima(semeado, "O cliente [CPF] entra no split payment?")
    assert u["texto"] == "O cliente [CPF] entra no split payment?" and u["mascaras"] == {"cnpj": 0, "cpf": 1}
    assert u["ator_id"] == "teste:ana"
    with _con(semeado) as con:
        tudo = con.execute("SELECT string_agg(texto, ' ') AS t FROM chatbot.pergunta").fetchone()["t"]
    assert "529.982" not in tudo and "52998224725" not in tudo


def test_tabelas_svrs_link_presumido(semeado):
    c = _cliente(semeado)
    antes = _chamadas_ia(semeado)
    r = c.enviar("/chat", {"pergunta": "Qual o cClassTrib da locação de equipamentos?"})
    assert r.status_code == 200
    assert "não consulta as tabelas de CST e cClassTrib" in r.text
    assert chatbot.carregar().tabelas_svrs.link in r.text
    u = _ultima(semeado, "Qual o cClassTrib da locação de equipamentos?")
    assert u["resultado"] == "tabela_svrs" and _chamadas_ia(semeado) == antes


def test_historico_so_administradora(semeado):
    leo = _cliente(semeado, "leo")
    assert leo.get("/chat").status_code == 200
    assert "Histórico de perguntas" not in leo.get("/chat").text
    assert leo.get("/chat/historico").status_code == 403
    ana = _cliente(semeado)
    pagina = ana.get("/chat/historico")
    assert pagina.status_code == 200
    assert "Como funciona o split payment nas compras públicas?" in pagina.text and "Semente da demo" in pagina.text
    assert 'href="/chat/historico"' in ana.get("/chat").text


def test_csrf_e_validacao_da_pergunta(semeado):
    c = _cliente(semeado)
    with _con(semeado) as con:
        antes = con.execute("SELECT count(*) AS n FROM chatbot.pergunta").fetchone()["n"]
    assert c.enviar("/chat", {"pergunta": "split payment"}, com_csrf=False).status_code == 403
    assert c.enviar("/chat", {"pergunta": "split payment"}, origem="https://mal.example").status_code == 403
    assert c.enviar("/chat", {"pergunta": "x" * 1001}).status_code == 422
    assert c.enviar("/chat", {"pergunta": "   "}).status_code == 422
    with _con(semeado) as con:
        assert con.execute("SELECT count(*) AS n FROM chatbot.pergunta").fetchone()["n"] == antes


def test_sem_embeddings_busca_so_texto(semeado):
    _banco, arm = semeado
    with _con(semeado) as con:
        dep = resposta.Dependencias(con, arm, tempo.RelogioSistema(), "demo", chatbot.carregar(), carregar_tarefas(),
                                    embeddings.carregar("nenhum"))  # fmt: skip
        r = resposta.responder(dep, "Como funciona o split payment?",
                               persistencia.Autor("semente", "teste", "Teste", "administradora"))  # fmt: skip
    assert r.resultado == "respondida" and r.citacoes[0]["item_href"] == f"/itens/{_item('07-')}"
