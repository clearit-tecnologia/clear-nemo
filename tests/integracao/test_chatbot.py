"""Chatbot (spec 007) sobre a semente da demo: CA007-01, 02, 03, 04, 05, 06, 15 e 16, máscara (D007-08, D007-18),
histórico próprio e global (D007-03, D007-12), CSRF, tabelas do SVRS (D007-06) e prompt v2.

As telas Jinja2 saíram em 18/12/2026 (ADR-100): os testes leem a API (`/api/chat/...`); `/chat` e `/chat/historico`
só redirecionam para o React."""

from __future__ import annotations

import hashlib
import json

import pytest

from painel import chatbot, demo
from painel.chatbot import busca, embeddings, fatiador, indice, intencao, persistencia, resposta
from painel.coleta import catalogo
from painel.nucleo import banco as nbanco
from painel.nucleo import tempo
from painel.nucleo.arquivos import Armazenamento
from painel.nucleo.ia.artefatos import RECURSOS_IA
from painel.nucleo.ia.configuracao import carregar_tarefas
from painel.nucleo.tempo import RelogioFalso
from painel.referencia.fontes import FonteIndisponivel
from painel.web.api import esquemas
from painel.web.app import criar_app
from tests.apoio.web import INICIO, URL_BASE, ClienteWeb, config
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
    assert c.entrar(usuario).status_code == 200
    return c


def _con(semeado):
    return nbanco.conectar(semeado[0].url_app, autocommit=True)


def _perguntar(c: ClienteWeb, pergunta: str, *, csrf: bool = True, origem: str = URL_BASE):
    cabecalhos = {"Origin": origem} | ({"X-CSRF-Token": c.csrf_token} if csrf else {})
    return c.post("/api/chat/perguntas", json={"pergunta": pergunta}, headers=cabecalhos)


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
    r = _perguntar(c, "Como funciona o split payment?")
    assert r.status_code == 200, r.text
    resp = r.json()["resposta"]
    cit = resp["citacoes"][0]
    assert cit["n"] == 1 and cit["item_href"] == f"/itens/{_item('07-')}"
    assert "Resolução CGIBS nº 41/2026" in cit["titulo"] and cit["capturado_em"]
    assert "Disciplina o recolhimento na liquidação financeira (split payment)" in cit["trecho"]
    assert resp["frases"][0]["citacoes"] == [1] and resp["resultado"] == "respondida"
    # PRESUMIDO(fis-d007-texto-href): "Ler o texto" — o texto arquivado da extração citada, no visualizador da 008
    with _con(semeado) as con:
        ext = con.execute("SELECT DISTINCT extracao_id FROM chatbot.trecho_buscavel WHERE item_id = %s",
                          (_item("07-"),)).fetchall()  # fmt: skip
    assert [cit["texto_href"]] == [f"/itens/{_item('07-')}/texto?extracao={e['extracao_id']}" for e in ext]
    texto = c.get("/api" + cit["texto_href"])
    assert texto.status_code == 200, texto.text
    assert texto.json()["extracao_id"] == ext[0]["extracao_id"]
    assert _chamadas_ia(semeado) == antes + 1  # uma chamada registrada em ia_chamada
    u = _ultima(semeado, "Como funciona o split payment?")
    assert u["resultado"] == "respondida" and u["ia_chamada_id"] is not None and u["origem"] == "web"
    assert "[1]" not in u["frases"][0]["texto"] and u["frases"][0]["citacoes"] == [1]


def test_ca02_tema_ausente_nao_sei_sem_chamar_ia(semeado):
    c = _cliente(semeado, "leo")  # D007-01: leitura usa o chatbot
    antes = _chamadas_ia(semeado)
    r = _perguntar(c, "Quais são as regras do IPVA?")
    assert r.status_code == 200
    resp = r.json()["resposta"]
    assert resp["mensagens_fixas"] == ["Não encontrei base nas fontes coletadas para responder."]
    assert resp["citacoes"] == [] and resp["frases"] == []
    assert _chamadas_ia(semeado) == antes
    assert _ultima(semeado, "Quais são as regras do IPVA?", "teste:leo")["resultado"] == "sem_base_limiar"


def test_ca03_citacao_invalida_vira_nao_sei(semeado):
    _banco, arm = semeado
    cfg = chatbot.carregar()

    def gerador_mentiroso(trechos, lexemas):
        return '{"frases": [{"texto": "Vale para tudo.", "citacoes": [9]}], "tipo": "resposta"}'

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
    """D007-02 (15/12/2026): a manchete complementar não é indexada, exibida nem usada; sem base oficial, "não sei"."""
    c = _cliente(semeado)
    antes = _chamadas_ia(semeado)
    r = _perguntar(c, "O governo estuda proposta no Ministério da Fazenda?")
    assert r.status_code == 200
    resp = r.json()["resposta"]
    assert resp["mensagens_fixas"] == ["Não encontrei base nas fontes coletadas para responder."]
    assert "sinais" not in resp and "Governo estuda crédito presumido de IBS na ZFM" not in r.text
    assert resp["citacoes"] == []
    u = _ultima(semeado, "O governo estuda proposta no Ministério da Fazenda?")
    assert u["resultado"] == "sem_base_limiar" and u["frases"] == [] and u["sinais"] == []
    assert _chamadas_ia(semeado) == antes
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
    r = _perguntar(c, "Quanto vou pagar de CBS sobre R$ 50 mil?")
    assert r.status_code == 200
    resp = r.json()["resposta"]
    assert resp["mensagens_fixas"][0].startswith("O painel não calcula tributos") and resp["citacoes"]
    u = _ultima(semeado, "Quanto vou pagar de CBS sobre R$ 50 mil?")
    assert u["pedido_calculo"] and u["resultado"] == "respondida" and u["frases"]
    assert all("R$" not in f["texto"] for f in u["frases"])


def test_mascara_cpf_antes_de_buscar_gravar_e_exibir(semeado):
    c = _cliente(semeado)
    r = _perguntar(c, f"O cliente {CPF_FICTICIO} entra no split payment?")
    assert r.status_code == 200
    assert CPF_FICTICIO not in r.text and r.json()["pergunta"] == "O cliente [CPF] entra no split payment?"
    assert r.json()["mascaras"]["cpf"] == 1
    u = _ultima(semeado, "O cliente [CPF] entra no split payment?")
    assert u["texto"] == "O cliente [CPF] entra no split payment?"
    assert u["mascaras"] == {"cnpj": 0, "cpf": 1, "cliente_publico": 0, "cliente_privado": 0, "fornecedor": 0}
    assert u["ator_id"] == "teste:ana"
    with _con(semeado) as con:
        tudo = con.execute("SELECT string_agg(texto, ' ') AS t FROM chatbot.pergunta").fetchone()["t"]
    assert "529.982" not in tudo and "52998224725" not in tudo


def test_tabelas_svrs_link_presumido(semeado):
    c = _cliente(semeado)
    antes = _chamadas_ia(semeado)
    r = _perguntar(c, "Qual o cClassTrib da locação de equipamentos?")
    assert r.status_code == 200
    resp = r.json()["resposta"]
    assert any("não consulta as tabelas de CST e cClassTrib" in m for m in resp["mensagens_fixas"])
    assert resp["link_svrs"] == chatbot.carregar().tabelas_svrs.link
    u = _ultima(semeado, "Qual o cClassTrib da locação de equipamentos?")
    assert u["resultado"] == "tabela_svrs" and _chamadas_ia(semeado) == antes


def test_historico_proprio_para_todas_e_global_so_administradora(semeado):
    """D007-03/D007-12: cada pessoa vê só o próprio histórico; o global (auditoria) é das administradoras."""
    leo = _cliente(semeado, "leo")
    assert _perguntar(leo, "Pergunta do Leo sobre o split payment?").status_code == 200
    pagina = leo.get("/api/chat/historico")
    assert pagina.status_code == 200 and pagina.json()["escopo"] == "proprio"
    perguntas = [x["pergunta"] for x in pagina.json()["linhas"]]
    assert "Pergunta do Leo sobre o split payment?" in perguntas
    assert "Como funciona o split payment nas compras públicas?" not in perguntas  # pergunta da semente
    assert leo.get("/api/chat/historico?escopo=global").status_code == 403
    ana = _cliente(semeado)
    assert "Pergunta do Leo" not in ana.get("/api/chat/historico").text
    glob = ana.get("/api/chat/historico?escopo=global")
    assert glob.status_code == 200
    linhas = {x["pergunta"]: x for x in glob.json()["linhas"]}
    assert linhas["Como funciona o split payment nas compras públicas?"]["ator_nome"] == "Semente da demo"
    assert "Pergunta do Leo sobre o split payment?" in linhas
    with _con(semeado) as con:
        proprio = persistencia.historico(con, escopo="proprio", ator_id="teste:leo")
        assert proprio.escopo == "proprio" and [x["pergunta"] for x in proprio.linhas] == [
            "Pergunta do Leo sobre o split payment?"
        ]
        linha = proprio.linhas[0]
        assert linha["fontes"] and all("trecho" not in f for f in linha["fontes"])
        assert {f["n"] for f in linha["fontes"]} >= {n for fr in linha["frases"] for n in fr["citacoes"]}
        assert linha["config_sha256"] == chatbot.carregar().sha256 and linha["prompt_versao"] == 4
        assert persistencia.historico(con, escopo="global").escopo == "global"


def test_enderecos_antigos_redirecionam_ao_react_com_a_consulta(semeado):
    """ADR-100 (18/12/2026): `/chat` e `/chat/historico` só levam ao React, com a consulta, exigindo sessão."""
    leo = _cliente(semeado, "leo")
    pid = "6a1f3c2e-8d4b-4f7a-9c1e-2b5d7e9f0a13"
    casos = {
        "/chat": "/app/chat",
        f"/chat?pergunta={pid}": f"/app/chat?pergunta={pid}",
        "/chat?escopo=global": "/app/chat?escopo=global",
        "/chat/historico": "/app/chat?historico=1",
        "/chat/historico?escopo=global": "/app/chat?historico=1&escopo=global",
        "/chat/historico?escopo=global&pagina=2": "/app/chat?historico=1&escopo=global&pagina=2",
        "/chat/historico?historico=0&escopo=proprio": "/app/chat?historico=1&escopo=proprio",
    }
    for origem, destino in casos.items():
        r = leo.get(origem)
        assert (r.status_code, r.headers["location"]) == (303, destino), origem
    anonima = ClienteWeb(leo.app)
    for origem in ("/chat", "/chat/historico"):
        r = anonima.get(origem)
        assert r.status_code == 303 and r.headers["location"].startswith("/app/entrar?destino="), origem


def test_pergunta_gravada_por_id_so_para_a_dona(semeado):
    """`GET /api/chat/perguntas/{id}`: a dona relê pergunta, resposta, citações (com o trecho) e resultado; para as
    demais, inclusive administradoras, 404 (a auditoria usa o histórico global)."""
    leo = _cliente(semeado, "leo")
    feita = _perguntar(leo, f"O cliente {CPF_FICTICIO} entra no split payment?")
    assert feita.status_code == 200, feita.text
    pid = _ultima(semeado, "O cliente [CPF] entra no split payment?", "teste:leo")["pergunta_id"]

    r = leo.get(f"/api/chat/perguntas/{pid}")
    assert r.status_code == 200, r.text
    g = esquemas.PerguntaGravada.model_validate(r.json())
    assert g.pergunta_id == pid and g.pergunta == "O cliente [CPF] entra no split payment?"
    assert g.mascaras.cpf == 1 and CPF_FICTICIO not in r.text
    assert g.resposta.resultado == "respondida" and g.resposta.frases and g.resposta.citacoes
    assert all(c.trecho for c in g.resposta.citacoes)
    assert all(c.texto_href and c.texto_href.startswith(c.item_href + "/texto?extracao=")
               for c in g.resposta.citacoes if c.origem == "norma")  # fmt: skip
    assert r.json()["resposta"] == feita.json()["resposta"]  # a mesma resposta que a pergunta devolveu
    assert g.aviso_independente == feita.json()["aviso_independente"]

    ana = _cliente(semeado)  # administradora: também 404
    assert ana.get(f"/api/chat/perguntas/{pid}").status_code == 404
    assert leo.get("/api/chat/perguntas/00000000-0000-0000-0000-000000000000").status_code == 404
    assert leo.get("/api/chat/perguntas/nao-e-uuid").status_code == 404


def test_csrf_e_validacao_da_pergunta(semeado):
    c = _cliente(semeado)
    with _con(semeado) as con:
        antes = con.execute("SELECT count(*) AS n FROM chatbot.pergunta").fetchone()["n"]
    assert _perguntar(c, "split payment", csrf=False).status_code == 403
    assert _perguntar(c, "split payment", origem="https://mal.example").status_code == 403
    assert _perguntar(c, "x" * 1001).status_code == 422
    assert _perguntar(c, "   ").status_code == 422
    assert c.enviar("/chat", {"pergunta": "split payment"}).status_code == 405  # o formulário Jinja2 saiu (ADR-100)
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


def _responder(con, arm, pergunta: str, ator: str = "teste", **extra) -> resposta.RespostaChat:
    dep = resposta.Dependencias(con, arm, tempo.RelogioSistema(), "demo", chatbot.carregar(), carregar_tarefas(),
                                embeddings.carregar(), **extra)  # fmt: skip
    return resposta.responder(dep, pergunta, persistencia.Autor("semente", ator, "Teste", "administradora"))


def test_prompt_v4_e_schema_v2_registrados_com_anteriores_intactas(semeado):
    c = _cliente(semeado)
    assert _perguntar(c, "Como funciona o split payment?").status_code == 200
    with _con(semeado) as con:
        usado = con.execute(
            """SELECT a.versao FROM nucleo.ia_chamada c JOIN nucleo.ia_artefato a ON a.id = c.prompt_id
                WHERE c.tarefa = 'chat_resposta' ORDER BY c.id DESC LIMIT 1"""
        ).fetchone()
        schema = con.execute(
            """SELECT a.versao FROM nucleo.ia_chamada c JOIN nucleo.ia_artefato a ON a.id = c.schema_id
                WHERE c.tarefa = 'chat_resposta' ORDER BY c.id DESC LIMIT 1"""
        ).fetchone()
        linhas = con.execute(
            "SELECT tipo, versao, sha256 FROM nucleo.ia_artefato WHERE nome = 'chat_resposta'"
        ).fetchall()
    registrados = {(r["tipo"], r["versao"]): r["sha256"] for r in linhas}
    assert (usado["versao"], schema["versao"]) == (4, 2)
    assert set(registrados) == {("prompt", n) for n in (1, 2, 3, 4)} | {("schema", 1), ("schema", 2)}
    esperado = {("prompt", n): RECURSOS_IA / "prompts" / "chat_resposta" / f"v{n}.txt" for n in (1, 2, 3, 4)}
    esperado |= {("schema", n): RECURSOS_IA / "schemas" / "chat_resposta" / f"v{n}.json" for n in (1, 2)}
    assert registrados == {k: hashlib.sha256(a.read_bytes()).hexdigest() for k, a in esperado.items()}


# ---- CA007-16 e CA007-01: só a versão vigente é citada, com versão, hash, link e captura -----------------------

V120 = (
    "Art. 1 O prazo de transmissão do evento de cancelamento da nota fiscal fictícia é de 24 horas.\n"
    "Art. 2 O leiaute do grupo de crédito presumido fictício segue o anexo técnico."
)
V130 = (
    "Art. 1 O prazo de transmissão do evento de cancelamento da nota fiscal fictícia é de 168 horas.\n"
    "Art. 2 O leiaute do grupo de crédito presumido fictício segue o anexo técnico."
)


class _Coleta:
    """Grava itens, documentos, versões, capítulos e extrações do jeito que a coleta (001) e a extração (002) fazem,
    e indexa as extrações no chatbot."""

    def __init__(self, con, arm) -> None:
        self.con, self.arm = con, arm
        self.cfg, self.embedder = chatbot.carregar(), embeddings.carregar()
        self.cap = con.execute(
            """SELECT c.id, c.fonte_versao_id, c.fonte_codigo FROM coleta.captura c
                 JOIN coleta.fonte_versao fv ON fv.id = c.fonte_versao_id
                WHERE fv.papel = 'oficial' ORDER BY c.id LIMIT 1"""
        ).fetchone()
        self.agora = tempo.RelogioSistema().agora()

    def item(self, titulo: str, natureza: str = "documento", chave: str | None = None) -> str:
        c = self.con
        item = c.execute(
            """INSERT INTO coleta.item (papel, natureza, trilha, titulo, chave_canonica, captura_id)
               VALUES ('oficial', %s, 'geral', %s, %s, %s) RETURNING id""",
            (natureza, titulo, chave, self.cap["id"]),
        ).fetchone()["id"]
        c.execute(
            """INSERT INTO coleta.ocorrencia (item_id, fonte_versao_id, fonte_codigo, captura_id, url, titulo_na_fonte,
                 capturado_em) VALUES (%s, %s, %s, %s, %s, %s, %s)""",
            (item, self.cap["fonte_versao_id"], self.cap["fonte_codigo"], self.cap["id"],
             f"https://demo.invalid/{item}", titulo, self.agora),
        )  # fmt: skip
        return item

    def documento(self, item: str) -> int:
        return self.con.execute(
            "INSERT INTO coleta.documento (url, item_id) VALUES (%s, %s) RETURNING id",
            (f"https://demo.invalid/{item}.pdf", item),
        ).fetchone()["id"]

    def versao(self, documento: int, numero: int) -> dict:
        original = self.arm.salvar(self.con, f"documento {documento} versão {numero}".encode(), tipo_mime="text/plain")
        return self.con.execute(
            """INSERT INTO coleta.documento_versao (documento_id, numero, sha256, captura_id, capturado_em)
               VALUES (%s, %s, %s, %s, %s) RETURNING id, numero, sha256, capturado_em""",
            (documento, numero, original, self.cap["id"], self.agora.replace(day=numero + 1)),
        ).fetchone()

    def capitulo(self, dv: int, ordem: int, rotulo: str, texto: str) -> int:
        sha = self.arm.salvar(self.con, texto.encode(), tipo_mime="text/plain")
        return self.con.execute(
            """INSERT INTO coleta.capitulo_versao (documento_versao_id, ordem, rotulo, titulo, hash_normalizado,
                 texto_sha256, trilha) VALUES (%s, %s, %s, %s, %s, %s, 'geral') RETURNING id""",
            (dv, ordem, rotulo, rotulo, hashlib.sha256(texto.encode()).hexdigest(), sha),
        ).fetchone()["id"]

    def extrair(self, item: str, texto: str, *, dv: int | None = None, capitulo: int | None = None) -> int:
        corpo = json.dumps({"paginas": [{"n": 1, "texto": texto, "tabelas": []}]}, ensure_ascii=False).encode()
        sha = self.arm.salvar(self.con, corpo, tipo_mime="application/json")
        e = self.con.execute(
            """INSERT INTO classificacao.extracao (item_id, documento_versao_id, capitulo_versao_id, origem_texto,
                 metodo, extrator_versao, resultado, texto_sha256, paginas, caracteres)
               VALUES (%s, %s, %s, %s, 'texto', 'teste-1', 'sucesso', %s, 1, %s) RETURNING id""",
            (item, dv, capitulo, "capitulo" if capitulo else "documento", sha, len(texto)),
        ).fetchone()["id"]
        assert indice.indexar_extracao(self.con, self.arm, e, self.cfg, self.embedder)[0] >= 1
        return e

    def falhar(self, item: str, dv: int) -> None:
        self.con.execute(
            """INSERT INTO classificacao.extracao (item_id, documento_versao_id, origem_texto, metodo, extrator_versao,
                 resultado, tipo_falha) VALUES (%s, %s, 'documento', 'texto', 'teste-1', 'falha', 'texto_curto')""",
            (item, dv),
        )

    def nt(self, versao: str, texto: str | None) -> tuple[str, dict]:
        """NT como a coleta cria: um item por versão (`nt-nfe:2026.001:v<versão>`), cada um com o seu documento."""
        item = self.item(f"NT 2026.001 v{versao} — NT Fictícia de Teste", chave=f"nt-nfe:2026.001:v{versao}")
        dv = self.versao(self.documento(item), 1)
        if texto is None:
            self.falhar(item, dv["id"])
        else:
            self.extrair(item, texto, dv=dv["id"])
        return item, dv


def _buscaveis(con, item) -> list[dict]:
    return con.execute(
        """SELECT documento_versao_id, versao_numero, texto, ha_versao_mais_nova_sem_texto
             FROM chatbot.trecho_buscavel WHERE item_id = %s ORDER BY ordem""",
        (item,),
    ).fetchall()


def test_ca16_versao_nao_vigente_nao_e_citada_e_ca01_versao_na_citacao(semeado):
    _banco, arm = semeado
    with _con(semeado) as con:
        col = _Coleta(con, arm)
        with con.transaction():
            item120, _dv120 = col.nt("1.20", V120)
            item130, dv130 = col.nt("1.30", V130)
        # a base guarda as duas versões (histórico), mas só a 1.30 é buscável
        assert con.execute("SELECT count(*) AS n FROM chatbot.trecho WHERE item_id = %s",
                           (item120,)).fetchone()["n"] == 2  # fmt: skip
        assert _buscaveis(con, item120) == []
        assert {b["documento_versao_id"] for b in _buscaveis(con, item130)} == {dv130["id"]}

        alterada = _responder(con, arm, "Qual o prazo de transmissão do cancelamento da nota fiscal fictícia?")
        da_nt = [c for c in alterada.citacoes if c["item_href"] in (f"/itens/{item120}", f"/itens/{item130}")]
        assert alterada.resultado == "respondida" and da_nt
        assert all("24 horas" not in c["trecho"] for c in alterada.citacoes)
        assert all(c["item_href"] == f"/itens/{item130}" for c in da_nt) and any(
            "168 horas" in c["trecho"] for c in da_nt
        )

        mantida = _responder(con, arm, "Como é o leiaute do grupo de crédito presumido fictício?")
        c = next(c for c in mantida.citacoes if c["item_href"] in (f"/itens/{item120}", f"/itens/{item130}"))
        assert c["item_href"] == f"/itens/{item130}" and c["vigente"] and c["origem"] == "norma" and c["rotulo"] is None
        assert c["versao_numero"] == 1 and c["versao_hash"] == dv130["sha256"][:12]
        assert c["versao_href"] == f"/itens/{item130}/versoes/{dv130['id']}/original"
        assert c["capturado_em"] == dv130["capturado_em"]
        ext130 = con.execute("SELECT DISTINCT extracao_id FROM chatbot.trecho_buscavel WHERE item_id = %s",
                             (item130,)).fetchone()["extracao_id"]  # fmt: skip
        assert c["texto_href"] == f"/itens/{item130}/texto?extracao={ext130}"
        # histórico: o mesmo link, lido da visão `chatbot.historico_fonte` (0033)
        h = persistencia.historico(con, escopo="proprio", ator_id="teste")
        linha = next(x for x in h.linhas if x["id"] == mantida.pergunta_id)
        assert {f["texto_href"] for f in linha["fontes"] if f["item_href"] == f"/itens/{item130}"} == {c["texto_href"]}
    # CA007-01: o link da versão abre o original arquivado
    original = _cliente(semeado).get(c["versao_href"])
    assert original.status_code == 200 and "versão 1" in original.text
    texto = _cliente(semeado).get("/api" + c["texto_href"])
    assert texto.status_code == 200 and texto.json()["extracao_id"] == ext130


def test_versao_nova_sem_texto_nao_tira_a_anterior(semeado, caplog):
    _banco, arm = semeado
    with _con(semeado) as con:
        col = _Coleta(con, arm)
        with con.transaction():
            item130, _ = col.nt("1.30", V130)
            item140, _ = col.nt("1.40", None)  # extração da 1.40 falhou
            # mesmo item, documento com versão 2 ainda sem extração
            ato = col.item("Resolução Fictícia de Teste nº 9/2026")
            doc = col.documento(ato)
            v1 = col.versao(doc, 1)
            col.extrair(ato, "Art. 1 A escrituração fictícia de teste segue o leiaute vigente.", dv=v1["id"])
            col.versao(doc, 2)
        assert _buscaveis(con, item140) == []
        b = _buscaveis(con, item130)
        assert b and all(x["ha_versao_mais_nova_sem_texto"] for x in b)
        b = _buscaveis(con, ato)
        assert [(x["documento_versao_id"], x["ha_versao_mais_nova_sem_texto"]) for x in b] == [(v1["id"], True)]
        r = _responder(con, arm, "Como é o leiaute do grupo de crédito presumido fictício?")
        assert any(c["item_href"] == f"/itens/{item130}" for c in r.citacoes)
    assert "versão mais nova do documento ainda sem texto" in caplog.text


def test_texto_href_de_item_so_com_metadados(semeado):
    """Item sem documento (texto dos metadados): `texto_href` aponta a extração do item e abre no visualizador."""
    _banco, arm = semeado
    with _con(semeado) as con:
        col = _Coleta(con, arm)
        with con.transaction():
            ato = col.item("Portaria Fictícia de Teste nº 77/2026")
            ext = col.extrair(ato, "Art. 1 O cadastro fictício de teste dos armazéns gerais vale a partir de março.")
        r = _responder(con, arm, "Como funciona o cadastro fictício de teste dos armazéns gerais?")
        c = next(c for c in r.citacoes if c["item_href"] == f"/itens/{ato}")
        assert c["versao_href"] is None and c["texto_href"] == f"/itens/{ato}/texto?extracao={ext}"
    texto = _cliente(semeado).get("/api" + c["texto_href"])
    assert texto.status_code == 200 and texto.json()["extracao_id"] == ext


def test_capitulos_do_texto_compilado_seguem_vigentes_ate_mudar(semeado):
    """LC 214: só o capítulo alterado é extraído em cada versão. v2 altera A e B; v3 altera só B; v4 altera B de novo,
    mas a extração ainda não rodou."""
    _banco, arm = semeado
    a1, b1 = "Capítulo A fictício: regra original do crédito.", "Capítulo B fictício: regra original do split."
    a2 = "Art. 10 O crédito fictício de teste do capítulo alfa vale para a revenda de equipamentos."
    b2 = "Art. 20 O recolhimento fictício de teste do capítulo beta usa a liquidação antiga."
    b3 = "Art. 20 O recolhimento fictício de teste do capítulo beta usa a liquidação nova."
    with _con(semeado) as con:
        col = _Coleta(con, arm)
        with con.transaction():
            lc = col.item("Texto compilado — LC fictícia de teste", chave="lei-complementar:9999/2026")
            doc = col.documento(lc)
            dvs = [col.versao(doc, n) for n in (1, 2, 3)]
            col.capitulo(dvs[0]["id"], 1, "CAPÍTULO A", a1)
            col.capitulo(dvs[0]["id"], 2, "CAPÍTULO B", b1)
            ca2 = col.capitulo(dvs[1]["id"], 1, "CAPÍTULO A", a2)
            cb2 = col.capitulo(dvs[1]["id"], 2, "CAPÍTULO B", b2)
            col.capitulo(dvs[2]["id"], 1, "CAPÍTULO A", a2)
            cb3 = col.capitulo(dvs[2]["id"], 2, "CAPÍTULO B", b3)
            item_a2 = col.item("Alteração — CAPÍTULO A (v2)", natureza="alteracao_capitulo")
            item_b2 = col.item("Alteração — CAPÍTULO B (v2)", natureza="alteracao_capitulo")
            item_b3 = col.item("Alteração — CAPÍTULO B (v3)", natureza="alteracao_capitulo")
            ext_a2 = col.extrair(item_a2, a2, capitulo=ca2)
            col.extrair(item_b2, b2, capitulo=cb2)
            col.extrair(item_b3, b3, capitulo=cb3)
        a = _buscaveis(con, item_a2)
        assert a and {(x["documento_versao_id"], x["versao_numero"]) for x in a} == {(dvs[2]["id"], 3)}
        assert _buscaveis(con, item_b2) == []
        b = _buscaveis(con, item_b3)
        assert b and not any(x["ha_versao_mais_nova_sem_texto"] for x in b) and "liquidação nova" in b[0]["texto"]
        r = _responder(con, arm, "Como é o crédito fictício de teste do capítulo alfa na revenda de equipamentos?")
        c = next(c for c in r.citacoes if c["item_href"] == f"/itens/{item_a2}")
        assert c["versao_numero"] == 3 and c["versao_href"] == f"/itens/{lc}/versoes/{dvs[2]['id']}/original"
        # o texto é o do capítulo, pelo item-capítulo (dono do capítulo; o documento é do item-pai)
        assert c["texto_href"] == f"/itens/{item_a2}/texto?extracao={ext_a2}"
        texto = _cliente(semeado).get("/api" + c["texto_href"])
        assert texto.status_code == 200 and texto.json()["extracao_id"] == ext_a2
        h = persistencia.historico(con, escopo="proprio", ator_id="teste")
        linha = next(x for x in h.linhas if x["id"] == r.pergunta_id)
        assert {f["texto_href"] for f in linha["fontes"] if f["item_href"] == f"/itens/{item_a2}"} == {c["texto_href"]}

        # v4: B muda de novo e a extração ainda não rodou → fica o B da v3, com aviso; A continua, citado pela v4
        with con.transaction():
            dv4 = col.versao(doc, 4)
            col.capitulo(dv4["id"], 1, "CAPÍTULO A", a2)
            col.capitulo(dv4["id"], 2, "CAPÍTULO B", "Art. 20 Texto fictício da quarta versão.")
        b = _buscaveis(con, item_b3)
        assert b and all(x["ha_versao_mais_nova_sem_texto"] and x["versao_numero"] == 3 for x in b)
        assert {x["versao_numero"] for x in _buscaveis(con, item_a2)} == {4}
        assert _buscaveis(con, item_b2) == []
        # capítulo removido na v5 sai da busca
        with con.transaction():
            dv5 = col.versao(doc, 5)
            col.capitulo(dv5["id"], 1, "CAPÍTULO A", a2)
        assert _buscaveis(con, item_b3) == [] and _buscaveis(con, item_a2)


def test_troca_de_fatiador_nao_duplica_trechos(semeado):
    with _con(semeado) as con:
        t = con.execute(
            "SELECT * FROM chatbot.trecho WHERE origem = 'norma' AND fatiador_versao = 1 ORDER BY id LIMIT 1"
        ).fetchone()
        con.execute(
            """INSERT INTO chatbot.trecho (origem, item_id, extracao_id, documento_versao_id, pagina, ordem, rotulo,
                 texto, texto_sha256, tokens_aprox, fatiador_versao)
               VALUES ('norma', %s, %s, %s, %s, %s, %s, %s, %s, %s, 2)""",
            (t["item_id"], t["extracao_id"], t["documento_versao_id"], t["pagina"], t["ordem"], t["rotulo"], t["texto"],
             t["texto_sha256"], t["tokens_aprox"]),
        )  # fmt: skip
        _lex, achados = busca.buscar(con, fatiador.primeira_frase(t["texto"]), chatbot.carregar(), None)
    assert [a.trecho_id for a in achados].count(t["id"]) == 1
    assert all(a.texto != t["texto"] or a.trecho_id == t["id"] for a in achados)


# ---- CA007-05 e CA007-08: diagnósticos na base -----------------------------------------------------------------


@pytest.fixture
def semeado_006(banco, tmp_path, monkeypatch):
    """Sementes 006 (diagnósticos em todos os estados) e 007 (indexa os aprovados e ajustados)."""
    monkeypatch.chdir(RAIZ)
    monkeypatch.setenv("PAINEL_AMBIENTE", "demo")
    arm = Armazenamento(tmp_path / "arquivos")
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        with con.transaction():
            catalogo.sincronizar(con, RAIZ / "config" / "fontes.yaml", ator="teste", justificativa="carga de teste")
        demo.semear(con, ["006"], tempo.hoje_local(RelogioFalso(INICIO)), armazenamento=arm)
        demo.semear(con, ["007"], tempo.hoje_local(RelogioFalso(INICIO)), armazenamento=arm)
    return banco, arm


def _substituir(con, diagnostico_id) -> str:
    """Diagnóstico novo do mesmo item, apontando para o anterior (0021), como faria a 005 num novo pedido."""
    with con.transaction():
        d = con.execute("SELECT item_id, pedido_id FROM diagnostico.diagnostico WHERE id = %s",
                        (diagnostico_id,)).fetchone()  # fmt: skip
        pedido = con.execute(
            """INSERT INTO diagnostico.pedido (item_id, documento_versao_id, relevancia, motivo, referencia_sla_em,
                 limite_sla_em, chave_trabalho)
               SELECT item_id, documento_versao_id, relevancia, motivo, referencia_sla_em, limite_sla_em,
                      'teste:substituto:' || id::text
                 FROM diagnostico.pedido WHERE id = %s RETURNING id""",
            (d["pedido_id"],),
        ).fetchone()["id"]
        return con.execute(
            """INSERT INTO diagnostico.diagnostico (item_id, pedido_id, substitui_diagnostico_id) VALUES (%s, %s, %s)
               RETURNING id""",
            (d["item_id"], pedido, diagnostico_id),
        ).fetchone()["id"]


def _aprovar_substituto(con, novo_id, anterior_id) -> None:
    """Versão 1 do substituto (cópia do conteúdo da versão aprovada do anterior) e decisão `aprovado`."""
    colunas = [r["column_name"] for r in con.execute(
        """SELECT column_name FROM information_schema.columns
            WHERE table_schema = 'diagnostico' AND table_name = 'diagnostico_versao'
              AND column_name NOT IN ('id', 'diagnostico_id', 'numero', 'versao_anterior_id', 'criado_em')
            ORDER BY ordinal_position""")]  # fmt: skip
    lista = ", ".join(colunas)
    with con.transaction():
        v = con.execute(
            f"""INSERT INTO diagnostico.diagnostico_versao (diagnostico_id, numero, {lista})
                SELECT %s, 1, {lista} FROM diagnostico.diagnostico_versao
                 WHERE id = (SELECT versao_decidida_id FROM revisao.decisao WHERE diagnostico_id = %s)
                RETURNING id, origem""",
            (novo_id, anterior_id),
        ).fetchone()
        con.execute(
            """INSERT INTO revisao.decisao (diagnostico_id, versao_decidida_id, item_id, decisao, justificativa, ator)
               SELECT %s, %s, item_id, 'aprovado', 'Substituto aprovado no teste.', 'Ana Fiscal'
                 FROM diagnostico.diagnostico WHERE id = %s""",
            (novo_id, v["id"], novo_id),
        )


def test_ca05_so_diagnostico_aprovado_vigente_entra_na_busca(semeado_006):
    _banco, arm = semeado_006
    with _con(semeado_006) as con:
        aprovadas = {r["versao_decidida_id"] for r in con.execute(
            "SELECT versao_decidida_id FROM revisao.decisao WHERE decisao IN ('aprovado', 'ajustado')")}  # fmt: skip
        buscaveis = {r["diagnostico_versao_id"] for r in con.execute(
            "SELECT diagnostico_versao_id FROM chatbot.trecho_buscavel WHERE origem = 'diagnostico'")}  # fmt: skip
        assert buscaveis and buscaveis <= aprovadas

        # aguardando revisão e descartado: nem com trecho gravado à força entram na busca
        fora = con.execute(
            """SELECT v.id, d.item_id FROM diagnostico.diagnostico_versao v
                 JOIN diagnostico.diagnostico d ON d.id = v.diagnostico_id
                 LEFT JOIN revisao.decisao dc ON dc.diagnostico_id = d.id
                WHERE dc.id IS NULL OR dc.decisao = 'descartado'"""
        ).fetchall()
        assert len(fora) >= 2
        for n, f in enumerate(fora):
            con.execute(
                """INSERT INTO chatbot.trecho (origem, item_id, diagnostico_versao_id, ordem, texto, texto_sha256,
                     tokens_aprox, fatiador_versao) VALUES ('diagnostico', %s, %s, 0, %s, %s, 4, 99)""",
                (f["item_id"], f["id"], f"Texto forçado {n}", hashlib.sha256(str(n).encode()).hexdigest()),
            )
        assert not con.execute(
            "SELECT 1 FROM chatbot.trecho_buscavel WHERE diagnostico_versao_id = ANY(%s)", ([f["id"] for f in fora],)
        ).fetchall()

        # aprovado: citado com o rótulo, distinto da norma
        cfg = chatbot.carregar()
        alvo = next(  # pergunta sobre CST/cClassTrib não vai à busca (D007-06)
            b
            for b in con.execute(
                "SELECT diagnostico_id, texto FROM chatbot.trecho_buscavel WHERE origem = 'diagnostico' ORDER BY id"
            ).fetchall()
            if not intencao.reconhecer(fatiador.primeira_frase(b["texto"]), cfg).tabelas_svrs
        )
        pergunta = fatiador.primeira_frase(alvo["texto"])[:300]
        href = f"/revisao/{alvo['diagnostico_id']}"
        antes = _responder(con, arm, pergunta)
        cit = [c for c in antes.citacoes if c["item_href"] == href]
        assert cit and cit[0]["origem"] == "diagnostico" and cit[0]["versao_numero"] is None
        assert cit[0]["rotulo"].startswith("Diagnóstico aprovado por ")
        assert cit[0]["fonte_nome"] == "Diagnóstico aprovado"
        assert cit[0]["texto_href"] is None  # diagnóstico não tem texto arquivado

        # substituto aguardando revisão: o anterior continua na busca (PRESUMIDO fis-d007-07-substituicao)
        novo = _substituir(con, alvo["diagnostico_id"])
        no_indice = "SELECT 1 FROM chatbot.trecho_buscavel WHERE diagnostico_id = %s"
        assert con.execute(no_indice, (alvo["diagnostico_id"],)).fetchall()
        assert any(c["item_href"] == href for c in _responder(con, arm, pergunta).citacoes)

        # substituto aprovado: o anterior sai da busca, mas continua no histórico (D007-07)
        _aprovar_substituto(con, novo, alvo["diagnostico_id"])
        assert not con.execute(no_indice, (alvo["diagnostico_id"],)).fetchall()
        depois = _responder(con, arm, pergunta)
        assert all(c["item_href"] != href for c in depois.citacoes)
        h = persistencia.historico(con, escopo="proprio", ator_id="teste")
        linha = next(x for x in h.linhas if x["id"] == antes.pergunta_id)
        fonte = next(f for f in linha["fontes"] if f["item_href"] == href)
        assert fonte["origem"] == "diagnostico" and fonte["rotulo"].startswith("Diagnóstico aprovado por ")
        assert fonte["texto_href"] is None


# ---- CA007-15: nome de cliente mascarado com o setor --------------------------------------------------------------

ORGAO = "Órgão Federal Fictício de Teste 01"  # demo/dados/003_clientes_publicos.csv


def test_ca15_nome_de_cliente_publico_mascarado_em_tudo(semeado):
    _banco, arm = semeado
    c = _cliente(semeado)
    r = _perguntar(c, f"O {ORGAO} entra no split payment?")
    assert r.status_code == 200 and ORGAO not in r.text and "Fictício de Teste 01" not in r.text
    assert "[cliente do setor público]" in r.text
    u = _ultima(semeado, "O [cliente do setor público] entra no split payment?")
    assert u["mascaras"]["cliente_publico"] == 1 and u["resultado"] == "respondida"
    with _con(semeado) as con:
        assert not con.execute("SELECT 1 FROM chatbot.pergunta WHERE texto ILIKE %s", ("%Teste 01%",)).fetchall()
        assert not con.execute("SELECT 1 FROM chatbot.resposta r WHERE r::text ILIKE %s", ("%Teste 01%",)).fetchall()
        assert not con.execute("SELECT 1 FROM nucleo.ia_chamada c WHERE c::text ILIKE %s", ("%Teste 01%",)).fetchall()
        entrada = con.execute(
            "SELECT entrada_sha256 FROM nucleo.ia_chamada WHERE id = %s", (u["ia_chamada_id"],)
        ).fetchone()["entrada_sha256"]
    prompt = arm.abrir(entrada).decode("utf-8")
    assert "[cliente do setor público]" in prompt and "Teste 01" not in prompt
    # nome não reconhecido não é mascarado (D007-18)
    r = _perguntar(c, "A Empresa Inexistente de Teste 99 entra no split payment?")
    assert r.json()["pergunta"] == "A Empresa Inexistente de Teste 99 entra no split payment?"


class _FonteFora:
    nome = "fora"

    def situacao(self, con):
        raise FonteIndisponivel("fonte de referência fora do ar")


def test_fonte_de_referencia_fora_503_e_nada_gravado(semeado, monkeypatch):
    c = _cliente(semeado)
    tabelas = ("chatbot.pergunta", "chatbot.resposta", "nucleo.ia_chamada")

    def contagens() -> dict[str, int]:
        with _con(semeado) as con:
            return {t: con.execute(f"SELECT count(*) AS n FROM {t}").fetchone()["n"] for t in tabelas}

    antes = contagens()
    monkeypatch.setattr(resposta, "criar_fonte", lambda **_: _FonteFora())
    api = _perguntar(c, "Como funciona o split payment?")
    assert api.status_code == 503 and api.json()["erro"] == "fonte_referencia"
    assert "lista de clientes e fornecedores" in api.json()["mensagem"]
    assert contagens() == antes  # nem pergunta, nem resposta, nem chamada de IA
