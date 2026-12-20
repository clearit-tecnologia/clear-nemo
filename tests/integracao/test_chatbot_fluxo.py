"""Chatbot com fila, streaming (SSE), cancelamento e servidor de IA (spec 007, lote 2): CA007-02, 03, 06, 07, 09,
11, 12, 13, 14 no fluxo; servidor de IA fora/ocupado; embeddings trocados e revetorização; CA007-17 (só com o servidor
real, `-m llm_real`).

O servidor de IA é sempre o falso (`tests/llm_falso.py`), nunca a rede. Testes de cancelamento e desconexão sobem o
app num uvicorn de verdade numa thread (o `TestClient` só entrega a resposta inteira); a espera é por eventos e
condições com prazo, sem `sleep` fixo.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager

import httpx
import pytest
import uvicorn

from painel import chatbot, demo
from painel.acesso import csrf
from painel.acesso.autorizacao import nome_cookie_pre_sessao, nome_cookie_sessao
from painel.chatbot import atendimento, embeddings, indice, persistencia, privacidade, resposta
from painel.coleta import catalogo
from painel.nucleo import banco as nbanco
from painel.nucleo import tempo
from painel.nucleo.arquivos import Armazenamento
from painel.nucleo.tempo import RelogioFalso
from painel.web.app import criar_app
from tests.apoio.web import INICIO, SENHA, URL_BASE, ClienteWeb, config
from tests.integracao.perfil_aux import RAIZ
from tests.llm_falso import LlmFalso, RespostaLLM, porta_livre

pytestmark = pytest.mark.integracao

PERGUNTA = "Como funciona o split payment?"
CPF = "52998224725"
LIMITE_S = 10.0


def _saida(*frases: tuple[str, list[int]], tipo: str = "resposta") -> str:
    """Saída na ordem do schema `chat_resposta` v2: frases primeiro, decisão (`tipo`) no fim."""
    return json.dumps({"frases": [{"texto": t, "citacoes": c} for t, c in frases], "tipo": tipo}, ensure_ascii=False)


SAIDA_VALIDA = _saida(
    ("O recolhimento ocorre na liquidação financeira da operação.", [1]),
    ("O prestador de serviço de pagamento separa a parcela do tributo.", [1]),
    ("A regra vale para as compras públicas descritas no ato.", [1]),
)


@pytest.fixture
def semeado(banco, tmp_path, monkeypatch):
    monkeypatch.chdir(RAIZ)
    monkeypatch.setenv("PAINEL_AMBIENTE", "demo")
    for nome in list(os.environ):
        if nome.startswith(("PAINEL_LLM_", "PAINEL_CHAT_LLM_", "PAINEL_EMBED_")) or nome == "OPENAI_API_KEY":
            monkeypatch.delenv(nome)
    arm = Armazenamento(tmp_path / "arquivos")
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        with con.transaction():
            catalogo.sincronizar(con, RAIZ / "config" / "fontes.yaml", ator="teste", justificativa="carga de teste")
        demo.semear(con, ["007"], tempo.hoje_local(RelogioFalso(INICIO)), armazenamento=arm)
    return banco, arm


@pytest.fixture
def llm(monkeypatch):
    """Servidor de IA falso no lugar do gateway (OpenAI compatível), configurado só por variáveis."""
    falso = LlmFalso(modelo="kaike-qwen3-8b")
    falso.chave = "sk-teste-virtual-789"
    for nome, valor in {
        "PAINEL_CHAT_LLM_ADAPTADOR": "local",
        "PAINEL_CHAT_LLM_URL": falso.url + "/v1",
        "PAINEL_CHAT_LLM_MODELO": "kaike-qwen3-8b",
        "PAINEL_CHAT_LLM_REVISAO": "rev-teste",
        "PAINEL_CHAT_LLM_SERVIDOR": "openai",
        "PAINEL_CHAT_LLM_SAUDE_CAMINHO": "",
        "OPENAI_API_KEY": falso.chave,
        "PAINEL_CHAT_LLM_CORPO_EXTRA": '{"chat_template_kwargs": {"enable_thinking": false}}',
    }.items():
        monkeypatch.setenv(nome, valor)
    yield falso
    falso.parar()


@pytest.fixture
def logs_restaurados():
    """`cli.main` reconfigura o log raiz para o stdout capturado do teste; devolve o anterior ao sair."""
    raiz = logging.getLogger()
    handlers, nivel = list(raiz.handlers), raiz.level
    yield
    for h in list(raiz.handlers):
        raiz.removeHandler(h)
    for h in handlers:
        raiz.addHandler(h)
    raiz.setLevel(nivel)


def _app(semeado):
    banco, arm = semeado
    return criar_app(config(banco.url_app), RelogioFalso(INICIO), armazenamento=arm)


def _cliente(semeado, usuario="ana", app=None) -> ClienteWeb:
    c = ClienteWeb(app or _app(semeado))
    assert c.entrar(usuario).status_code == 200
    return c


def _con(semeado):
    return nbanco.conectar(semeado[0].url_app, autocommit=True)


def _eventos(texto: str) -> list[tuple[int, str, dict]]:
    saida = []
    for bloco in texto.split("\n\n"):
        campos = dict(linha.split(": ", 1) for linha in bloco.splitlines() if linha and not linha.startswith(":"))
        if campos:
            saida.append((int(campos["id"]), campos["event"], json.loads(campos["data"])))
    return saida


def _fluxo(c: ClienteWeb, pergunta: str = PERGUNTA):
    return c.post("/api/chat/perguntas/fluxo", json={"pergunta": pergunta},
                  headers={"Origin": URL_BASE, "X-CSRF-Token": c.csrf_token})  # fmt: skip


def _registro(semeado, pergunta_id) -> dict:
    with _con(semeado) as con:
        return con.execute(
            """SELECT p.texto, p.ator_id, r.* FROM chatbot.pergunta p JOIN chatbot.resposta r ON r.pergunta_id = p.id
                WHERE p.id = %s""",
            (str(pergunta_id),),
        ).fetchone()


def _esperar(condicao, limite_s: float = LIMITE_S):
    fim = time.monotonic() + limite_s
    while time.monotonic() < fim:
        valor = condicao()
        if valor:
            return valor
        time.sleep(0.02)
    raise AssertionError("condição não atendida no prazo")


# ---- CA007-07, 02, 06, 14 no fluxo (gerador extrativo) -------------------------------------------------------


def test_ca07_recebida_primeiro_e_texto_em_partes(semeado):
    c = _cliente(semeado)
    r = _fluxo(c)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    assert r.headers["x-accel-buffering"] == "no" and "no-store" in r.headers["cache-control"]
    ev = _eventos(r.text)
    nomes = [n for _i, n, _d in ev]
    assert nomes[0] == "recebida" and nomes[-1] == "fim"
    assert [i for i, _n, _d in ev] == list(range(1, len(ev) + 1))  # `id:` sequencial
    assert nomes.index("fila") < nomes.index("documentos") < nomes.index("gerando") < nomes.index("frase")
    assert nomes.count("frase") >= 1  # extrativo da demo; ≥ 2 em partes: test_ca07_com_llm_lento_...
    recebida, fim = ev[0][2], ev[-1][2]
    assert recebida["modo_demo"] is True and recebida["aviso_apos_s"] == 60 and recebida["pergunta"] == PERGUNTA
    assert ("fila", {"posicao": 0}) in [(n, d) for _i, n, d in ev]
    frases = [d for _i, n, d in ev if n == "frase"]
    assert [f["i"] for f in frases] == list(range(len(frases)))
    assert fim["resultado"] == "respondida" and fim["pergunta_id"] == recebida["pergunta_id"]
    assert [{"texto": f["texto"], "citacoes": f["citacoes"]} for f in frases] == fim["resposta"]["frases"]
    # citações de norma no evento `documentos` e na resposta final trazem o texto arquivado (fis-d007-texto-href)
    docs = next(d for _i, n, d in ev if n == "documentos")["citacoes"]
    assert docs == fim["resposta"]["citacoes"] and any(x["origem"] == "norma" for x in docs)
    for x in docs:
        if x["origem"] == "norma":
            assert x["texto_href"].startswith(x["item_href"] + "/texto?extracao=")
            assert c.get("/api" + x["texto_href"]).status_code == 200
        else:
            assert x["texto_href"] is None
    reg = _registro(semeado, recebida["pergunta_id"])
    assert reg["resultado"] == "respondida" and reg["fila_posicao_inicial"] == 0
    assert reg["recebida_ms"] < 2000  # CA007-07: confirmação em até 2 s
    assert None not in (reg["documentos_ms"], reg["primeira_frase_ms"], reg["geracao_ms"], reg["espera_fila_ms"])


def test_ca02_ca06_ca14_no_fluxo_e_cpf_fora_do_corpo_e_dos_logs(semeado, caplog):
    c = _cliente(semeado, "leo")
    m = chatbot.carregar().mensagens
    with caplog.at_level(logging.DEBUG):
        ipva = _eventos(_fluxo(c, "Quais são as regras do IPVA?").text)
        calculo = _eventos(_fluxo(c, "Quanto vou pagar de CBS sobre R$ 50 mil?").text)
        bruto = _fluxo(c, f"O cliente {CPF} entra no split payment?").text
    assert [n for _i, n, _d in ipva] == ["recebida", "fila", "documentos", "fim"]  # sem IA (CA007-02)
    assert ipva[-1][2]["resposta"]["mensagens_fixas"] == [m.sem_base]
    assert calculo[-1][2]["resposta"]["mensagens_fixas"][0] == m.calculo  # CA007-06: aviso primeiro
    cpf = _eventos(bruto)
    assert cpf[0][2]["mascaras"]["cpf"] == 1 and "[CPF]" in cpf[0][2]["pergunta"]
    assert CPF not in bruto and "529.982.247-25" not in bruto
    assert CPF not in caplog.text


def test_sincrona_passa_pela_fila_e_releitura_so_da_dona(semeado):
    c = _cliente(semeado)
    api = c.post("/api/chat/perguntas", json={"pergunta": PERGUNTA},
                 headers={"Origin": URL_BASE, "X-CSRF-Token": c.csrf_token})  # fmt: skip
    assert api.status_code == 200 and api.json()["resposta"]["resultado"] == "respondida"
    with _con(semeado) as con:
        pid = con.execute(
            "SELECT id FROM chatbot.pergunta WHERE ator_id = 'teste:ana' AND texto = %s", (PERGUNTA,)
        ).fetchone()["id"]
        r = persistencia.carregar_resposta(con, pid, "teste:ana")
        assert r["citacoes"] and r["citacoes"][0]["trecho"] and r["resultado"] == "respondida"
        assert persistencia.carregar_resposta(con, pid, "teste:leo") is None
    assert c.get(f"/api/chat/perguntas/{pid}").json()["resposta"]["resultado"] == "respondida"
    assert _cliente(semeado, "leo").get(f"/api/chat/perguntas/{pid}").status_code == 404  # só a dona
    assert c.get(f"/chat?pergunta={pid}").headers["location"] == f"/app/chat?pergunta={pid}"  # endereço antigo


# ---- servidor de IA (falso) ----------------------------------------------------------------------------------


def test_ia_real_responde_com_chave_corpo_extra_e_revisao(semeado, llm):
    llm.responder(RespostaLLM(texto=SAIDA_VALIDA, pedacos=12))
    c = _cliente(semeado)
    ev = _eventos(_fluxo(c).text)
    assert ev[0][2]["modo_demo"] is False and ev[-1][1] == "fim" and ev[-1][2]["resultado"] == "respondida"
    assert len([1 for _i, n, _d in ev if n == "frase"]) == 3
    corpo = next(x for x in llm.reg.corpos if "messages" in x)
    assert corpo["model"] == "kaike-qwen3-8b" and corpo["chat_template_kwargs"] == {"enable_thinking": False}
    assert corpo["temperature"] == 0.2 and corpo["top_p"] == 0.9 and "cache_prompt" not in corpo
    reg = _registro(semeado, ev[0][2]["pergunta_id"])
    assert (reg["adaptador"], reg["modelo"], reg["modelo_revisao"]) == ("local", "kaike-qwen3-8b", "rev-teste")
    with _con(semeado) as con:
        chamada = con.execute("SELECT * FROM nucleo.ia_chamada WHERE id = %s", (reg["ia_chamada_id"],)).fetchone()
    assert chamada["resultado"] == "valida" and chamada["parametros"]["modelo_revisao"] == "rev-teste"
    assert c.get("/api/chat/estado").json()["ia"] == "ok"


def test_ca03_no_fluxo_frase_valida_mostrada_e_depois_substituida(semeado, llm):
    llm.responder(RespostaLLM(texto=_saida(("O recolhimento ocorre na liquidação financeira.", [1]),
                                           ("Vale para tudo.", [9])), pedacos=10))  # fmt: skip
    ev = _eventos(_fluxo(_cliente(semeado)).text)
    nomes = [n for _i, n, _d in ev]
    assert nomes.count("frase") == 1 and nomes.index("frase") < nomes.index("substituir") < nomes.index("fim")
    sub = next(d for _i, n, d in ev if n == "substituir")
    assert sub == {"resultado": "substituida_citacao", "mensagens_fixas": [chatbot.carregar().mensagens.sem_base]}
    assert ev[-1][2]["resultado"] == "substituida_citacao" and ev[-1][2]["resposta"]["frases"] == []


def test_ia_fora_do_ar_e_erro_nunca_nao_sei(semeado, llm, monkeypatch):
    monkeypatch.setenv("PAINEL_CHAT_LLM_URL", f"http://127.0.0.1:{porta_livre()}")
    c = _cliente(semeado)
    ev = _eventos(_fluxo(c).text)
    assert ev[-1][1] == "erro" and ev[-1][2]["codigo"] == "ia_indisponivel"
    m = chatbot.carregar().mensagens
    reg = _registro(semeado, ev[0][2]["pergunta_id"])
    assert reg["resultado"] == "erro" and reg["mensagens_fixas"] == [m.ia_indisponivel]
    assert m.sem_base not in json.dumps(ev) and ev[-1][2]["mensagem"] == m.ia_indisponivel
    assert c.get("/api/chat/estado").json()["ia"] == "indisponivel"
    # Tabelas do SVRS não dependem da IA
    assert _eventos(_fluxo(c, "Qual o CST da revenda?").text)[-1][2]["resultado"] == "tabela_svrs"


def test_gateway_ocupado_429_vira_erro_ia_indisponivel_com_aviso(semeado, llm):
    llm.responder(RespostaLLM(status=429))
    ev = _eventos(_fluxo(_cliente(semeado)).text)
    m = chatbot.carregar().mensagens
    assert ev[-1] == (ev[-1][0], "erro", {"codigo": "ia_indisponivel", "mensagem": m.ia_ocupada})
    assert len([x for x in llm.reg.corpos if "messages" in x]) == 1  # sem nova tentativa automática
    c = _cliente(semeado)
    assert c.get("/api/chat/estado").json()["ia"] == "ok"  # ocupado não é fora do ar (revisão, item 8)


# ---- fila (CA007-11, 12, 13) -----------------------------------------------------------------------------------


def _autor(i) -> persistencia.Autor:
    return persistencia.Autor("web", f"teste:u{i}", f"Usuária {i}", "leitura", uuid.uuid4())


def _admitir(servico: atendimento.ServicoChat, semeado, autor, texto=PERGUNTA) -> atendimento.Bilhete:
    with _con(semeado) as con:
        prep = resposta.preparar(servico.dependencias(con), texto)
        return servico.admitir(con, prep, autor)


def test_ca11_ca12_fila_cheia_e_pergunta_em_andamento_pela_api(semeado, llm):
    llm.responder(RespostaLLM(texto=SAIDA_VALIDA, atraso_inicial_s=30))  # geração "presa"
    app = _app(semeado)
    servico: atendimento.ServicoChat = app.state.chat
    c = _cliente(semeado, app=app)
    primeira = _admitir(servico, semeado, persistencia.Autor("web", "teste:ana", "Ana", "administradora", uuid.uuid4()))
    # CA007-12: a mesma usuária pergunta de novo → 429 e a primeira continua
    r = _fluxo(c)
    assert r.status_code == 429 and r.json()["erro"] == "pergunta_em_andamento"
    assert r.json()["em_andamento_id"] == str(primeira.pergunta_id)
    assert _registro(semeado, r.json()["pergunta_id"])["resultado"] == "recusada_em_andamento"
    estado = c.get("/api/chat/estado").json()
    assert estado["minha"] == {"pergunta_id": str(primeira.pergunta_id), "posicao": 0}
    assert estado["fila"] == {"gerando": True, "aguardando": 0, "limite": 5} and estado["ia"] == "ok"
    # CA007-11: 1 gerando (a da ana) + 5 aguardando; a próxima usuária recebe 429 fila_cheia
    for i in range(5):
        assert _admitir(servico, semeado, _autor(i)).posicao == i + 1
    leo = _cliente(semeado, "leo", app=app)
    r = _fluxo(leo)
    assert r.status_code == 429 and r.json()["erro"] == "fila_cheia" and "Tente novamente" in r.json()["mensagem"]
    assert _registro(semeado, r.json()["pergunta_id"])["resultado"] == "recusada_fila_cheia"
    assert r.json().get("em_andamento_id") is None
    servico.encerrar(LIMITE_S)
    assert _registro(semeado, primeira.pergunta_id)["cancelada_por"] == "encerramento"


def test_ca13_cancelar_na_fila_pela_api(semeado, llm):
    llm.responder(RespostaLLM(texto=SAIDA_VALIDA, atraso_inicial_s=30))
    app = _app(semeado)
    servico: atendimento.ServicoChat = app.state.chat
    _admitir(servico, semeado, _autor(0))  # gerando
    _admitir(servico, semeado, _autor(1))  # posição 1
    ana = _admitir(servico, semeado, persistencia.Autor("web", "teste:ana", "Ana", "administradora", uuid.uuid4()))
    outra = _admitir(servico, semeado, _autor(3))
    assert (ana.posicao, outra.posicao) == (2, 3)
    while not outra.eventos.empty():
        outra.eventos.get_nowait()
    c, leo = _cliente(semeado, app=app), _cliente(semeado, "leo", app=app)
    cab = {"Origin": URL_BASE, "X-CSRF-Token": leo.csrf_token}
    assert leo.post(f"/api/chat/perguntas/{ana.pergunta_id}/cancelar", headers=cab).status_code == 404  # não é dela
    r = c.post(f"/api/chat/perguntas/{ana.pergunta_id}/cancelar", headers={"Origin": URL_BASE,
                                                                             "X-CSRF-Token": c.csrf_token})  # fmt: skip
    assert r.status_code == 200 and r.json() == {"estado": "cancelada"}
    assert outra.eventos.get(timeout=LIMITE_S) == ("fila", {"posicao": 2})
    reg = _registro(semeado, ana.pergunta_id)
    assert (reg["resultado"], reg["cancelada_fase"], reg["cancelada_por"]) == ("cancelada", "fila", "usuaria")
    assert reg["fila_posicao_inicial"] == 2 and reg["frases"] == []
    again = c.post(f"/api/chat/perguntas/{ana.pergunta_id}/cancelar",
                   headers={"Origin": URL_BASE, "X-CSRF-Token": c.csrf_token})  # fmt: skip
    assert again.status_code == 409 and again.json()["estado"] == "cancelada"
    assert c.post(f"/api/chat/perguntas/{uuid.uuid4()}/cancelar",
                  headers={"Origin": URL_BASE, "X-CSRF-Token": c.csrf_token}).status_code == 404  # fmt: skip
    servico.encerrar(LIMITE_S)


# ---- CA007-09: cancelamento na geração (uvicorn de verdade) -----------------------------------------------------


@contextmanager
def _servidor_web(app) -> Iterator[str]:
    porta = porta_livre()
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=porta, log_config=None, access_log=False,
                                        lifespan="on"))  # fmt: skip
    t = threading.Thread(target=srv.run, name="uvicorn-teste")
    t.start()
    try:
        _esperar(lambda: srv.started)
        yield f"http://127.0.0.1:{porta}"
    finally:
        srv.should_exit = True
        t.join(LIMITE_S)
        assert not t.is_alive()


def _entrar(base: str, usuario: str = "ana") -> tuple[httpx.Client, dict[str, str]]:
    c = httpx.Client(base_url=base, follow_redirects=False, timeout=LIMITE_S, trust_env=False)
    c.get("/api/sessao/entrada")
    pre = c.cookies.get(nome_cookie_pre_sessao(False))
    corpo = {"usuario": usuario, "senha": SENHA, "destino": "/app"}
    r = c.post("/api/sessao", headers={"Origin": URL_BASE, csrf.CABECALHO: csrf.token_de_pre_sessao(pre)}, json=corpo)
    assert r.status_code == 200
    return c, {"Origin": URL_BASE, "X-CSRF-Token": csrf.token_de_sessao(c.cookies.get(nome_cookie_sessao(False)))}


def _ler(r: httpx.Response) -> Iterator[tuple[str, dict, float]]:
    nome = None
    for linha in r.iter_lines():
        if linha.startswith("event: "):
            nome = linha[7:]
        elif linha.startswith("data: ") and nome:
            yield nome, json.loads(linha[6:]), time.monotonic()
            nome = None


@pytest.mark.parametrize("modo", ["usuaria", "desconexao"])
def test_ca09_cancelar_depois_da_primeira_frase_interrompe_a_geracao(semeado, llm, modo):
    llm.responder(RespostaLLM(texto=SAIDA_VALIDA, pedacos=60, atraso_por_pedaco_s=0.05))  # ~3 s de geração
    with _servidor_web(_app(semeado)) as base:
        c, cab = _entrar(base)
        vistos: list[str] = []
        pergunta_id = None
        with c.stream("POST", "/api/chat/perguntas/fluxo", json={"pergunta": PERGUNTA}, headers=cab) as r:
            assert r.status_code == 200
            eventos = _ler(r)
            for nome, dados, _t in eventos:
                vistos.append(nome)
                pergunta_id = pergunta_id or dados.get("pergunta_id")
                if nome == "frase":
                    break
            t0 = time.monotonic()
            if modo == "usuaria":
                assert c.post(f"/api/chat/perguntas/{pergunta_id}/cancelar", headers=cab).json() == {
                    "estado": "cancelada"
                }
                fim = [(n, d) for n, d, _t in eventos][-1]
                assert fim == ("cancelada", {"por": "usuaria", "fase": "geracao"})
        # desconexão: sair do `with` fecha a conexão antes do evento terminal
        assert llm.esperar(lambda reg: reg.fechadas_pelo_cliente == 1, 1.0), "o LLM não viu a conexão fechada"
        assert time.monotonic() - t0 < 1.5
        assert llm.reg.concluidas == 0
        reg = _esperar(lambda: _registro(semeado, pergunta_id))
        assert (reg["resultado"], reg["cancelada_fase"], reg["cancelada_por"]) == ("cancelada", "geracao", modo)
        assert reg["frases"] == [] and reg["primeira_frase_ms"] is not None
        with _con(semeado) as con:
            chamada = con.execute("SELECT resultado FROM nucleo.ia_chamada WHERE id = %s",
                                  (reg["ia_chamada_id"],)).fetchone()  # fmt: skip
        assert chamada["resultado"] == "cancelada"
        assert vistos[:2] == ["recebida", "fila"]
        c.close()


def test_ca07_com_llm_lento_a_primeira_frase_chega_antes_do_fim(semeado, llm):
    llm.responder(RespostaLLM(texto=SAIDA_VALIDA, pedacos=40, atraso_por_pedaco_s=0.03))
    with _servidor_web(_app(semeado)) as base:
        c, cab = _entrar(base)
        t0 = time.monotonic()
        with c.stream("POST", "/api/chat/perguntas/fluxo", json={"pergunta": PERGUNTA}, headers=cab) as r:
            eventos = list(_ler(r))
        c.close()
    tempos = {n: t for n, _d, t in reversed(eventos)}  # primeira ocorrência de cada evento
    assert eventos[0][0] == "recebida" and eventos[0][2] - t0 < 2.0
    assert [n for n, _d, _t in eventos].count("frase") == 3
    assert tempos["fim"] - tempos["frase"] > 0.3  # o texto chegou em partes, antes de a geração terminar


# ---- embeddings: modelo trocado → geração nova; revetorizar ------------------------------------------------------


def test_modelo_de_embeddings_trocado_gera_geracao_nova_e_revetoriza(
    semeado, llm, monkeypatch, capsys, logs_restaurados
):
    from painel import cli
    from painel.chatbot import busca

    banco, _arm = semeado
    cfg = chatbot.carregar()
    monkeypatch.setenv("PAINEL_EMBED_ADAPTADOR", "local")
    monkeypatch.setenv("PAINEL_EMBED_URL", llm.url)
    monkeypatch.setenv("PAINEL_EMBED_MODELO", "kaike-qwen3-embed-0.6b")
    monkeypatch.setenv("PAINEL_BANCO_URL", banco.url_app)
    embedder = embeddings.carregar(ambiente="demo")
    assert isinstance(embedder, embeddings.EmbedderLocal)
    with _con(semeado) as con:
        antes = con.execute("SELECT count(*) AS n FROM chatbot.geracao").fetchone()["n"]
        _lex, achados = busca.buscar(con, PERGUNTA, cfg, embedder)  # geração nova sem vetores: só texto
        assert achados and all(t.similaridade is None for t in achados)
        assert con.execute("SELECT count(*) AS n FROM chatbot.geracao").fetchone()["n"] == antes + 1
        pendentes = indice.pendentes_vetorizacao(con, cfg, embedder)
    assert pendentes
    assert cli.main(["chatbot", "revetorizar"]) == 0
    assert f"{len(pendentes)} origem(ns) sem vetor; {len(pendentes)} trabalho(s) novo(s)" in capsys.readouterr().out
    assert cli.main(["chatbot", "revetorizar"]) == 0  # idempotente: a chave inclui a geração
    assert "0 trabalho(s) novo(s)" in capsys.readouterr().out
    with _con(semeado) as con:
        sql = "SELECT chave, payload FROM nucleo.trabalho WHERE tipo = 'chatbot.vetorizar'"
        trabalhos = con.execute(sql).fetchall()
        assert len(trabalhos) == len(pendentes) and all(":g" in t["chave"] for t in trabalhos)
        for t in trabalhos:  # o que o trabalhador faria
            coluna = "extracao_id" if t["payload"]["origem"] == "ext" else "diagnostico_versao_id"
            ref = t["payload"]["id"]
            indice.vetorizar(con, cfg, embedder, coluna, int(ref) if coluna == "extracao_id" else ref)
        assert indice.pendentes_vetorizacao(con, cfg, embedder) == []
        _lex, achados = busca.buscar(con, PERGUNTA, cfg, embedder)
        assert any(t.similaridade is not None for t in achados)  # a busca já usa a geração nova
    llm.dimensao_embedding = 768
    with _con(semeado) as con, pytest.raises(embeddings.DimensaoDivergente):
        indice.vetorizar(con, cfg, embedder, "extracao_id", -1) or embedder.vetor_consulta("x", [])


def test_ia_verificar(semeado, llm, monkeypatch, capsys, logs_restaurados):
    """Chatbot e lote em seções separadas; endereço só com esquema, host e porta; chave nunca na saída."""
    from painel import cli

    lote = LlmFalso(modelo="qwen3-lote.gguf")  # llama-server do lote (002/004/005), sem chave
    lote.responder(RespostaLLM(texto='{"verificacao_painel": "ok-7f3a", "numero": 7}'))  # sonda json_schema
    try:
        monkeypatch.setenv("PAINEL_LLM_URL", lote.url)
        monkeypatch.setenv("PAINEL_LLM_MODELO_ARQUIVO", "/modelos/qwen3-lote.gguf")
        monkeypatch.setenv("PAINEL_LLM_MODELO_SHA256", "a" * 64)
        monkeypatch.setenv("PAINEL_EMBED_ADAPTADOR", "nenhum")
        assert cli.main(["ia", "verificar"]) == 0
        saida = capsys.readouterr().out
        chat, _, parte_lote = saida.partition("== Lote")
        porta = llm.url.rsplit(":", 1)[1]
        assert f"LLM http://127.0.0.1:{porta} (modelo kaike-qwen3-8b, revisão rev-teste): ok" in chat
        assert "/v1" not in saida and "busca do chatbot é só textual" in chat
        assert "LLM do lote (local) http://127.0.0.1:" in parte_lote and ": ok" in parte_lote
        assert "Saída estruturada do lote (json_schema): ok" in parte_lote
        assert llm.chave not in saida
        monkeypatch.setenv("PAINEL_CHAT_LLM_URL", f"http://127.0.0.1:{porta_livre()}")
        assert cli.main(["ia", "verificar"]) == 1
        assert "FALHA: conexão recusada" in capsys.readouterr().out
        monkeypatch.setenv("PAINEL_CHAT_LLM_URL", llm.url.replace("http://", "https://"))
        assert cli.main(["ia", "verificar"]) == 1
        saida = capsys.readouterr().out
        assert "verificação TLS" in saida and "PAINEL_CHAT_LLM_CA_ARQUIVO" in saida
        monkeypatch.setenv("PAINEL_CHAT_LLM_URL", llm.url)
        monkeypatch.delenv("PAINEL_LLM_MODELO_SHA256")
        assert cli.main(["ia", "verificar"]) == 1  # lote sem SHA-256: como antes da 007, não sobe
        assert "LLM do lote: FALHA" in capsys.readouterr().out
    finally:
        lote.parar()


def test_schema_v2_pede_frases_antes_do_tipo_e_registra_prompt_v3(semeado, llm):
    """Schema v2 (20/12/2026): o corpo enviado ao servidor pede `frases` antes de `tipo` (a gramática segue essa
    ordem) e a resposta registrada usa o prompt v3 e o schema v2."""
    llm.responder(RespostaLLM(texto=SAIDA_VALIDA, pedacos=40))
    c = _cliente(semeado)
    ev = _eventos(_fluxo(c).text)
    assert ev[-1][2]["resultado"] == "respondida" and [n for _i, n, _d in ev].count("frase") == 3
    corpo = next(x for x in llm.reg.corpos if "messages" in x)
    schema = corpo["response_format"]["json_schema"]["schema"]
    assert list(schema["properties"]) == ["frases", "tipo"] and schema["required"] == ["frases", "tipo"]
    assert schema["$defs"]["FraseChat"]["properties"]["citacoes"]["items"]["enum"]  # especializado para 1..k
    assert "QUALQUER trecho tratar do assunto" in corpo["messages"][0]["content"]
    reg = _registro(semeado, ev[0][2]["pergunta_id"])
    assert (reg["prompt_versao"], reg["schema_versao"]) == (4, 2)


def test_frases_e_depois_sem_base_substitui_o_que_foi_mostrado(semeado, llm):
    """O modelo escreve frases válidas e só no fim decide `sem_base`: elas aparecem e depois são substituídas pela
    mensagem fixa (`sem_base_modelo`), como em CA007-03."""
    llm.responder(RespostaLLM(texto=_saida(("O recolhimento ocorre na liquidação financeira.", [1]), tipo="sem_base"),
                              pedacos=10))  # fmt: skip
    ev = _eventos(_fluxo(_cliente(semeado)).text)
    nomes = [n for _i, n, _d in ev]
    assert nomes.count("frase") == 1 and nomes.index("frase") < nomes.index("substituir") < nomes.index("fim")
    sub = next(d for _i, n, d in ev if n == "substituir")
    assert sub == {"resultado": "sem_base_modelo", "mensagens_fixas": [chatbot.carregar().mensagens.sem_base]}
    assert ev[-1][2]["resultado"] == "sem_base_modelo" and ev[-1][2]["resposta"]["frases"] == []


def test_sem_base_com_frases_vazias_nao_mostra_nada(semeado, llm):
    llm.responder(RespostaLLM(texto=_saida(tipo="sem_base"), pedacos=3))
    ev = _eventos(_fluxo(_cliente(semeado)).text)
    nomes = [n for _i, n, _d in ev]
    assert "frase" not in nomes and "substituir" not in nomes
    fim = ev[-1][2]
    assert fim["resultado"] == "sem_base_modelo" and fim["resposta"]["frases"] == []
    assert fim["resposta"]["mensagens_fixas"] == [chatbot.carregar().mensagens.sem_base]


# ---- CA007-17: servidor de IA real (só com PAINEL_CHAT_LLM_URL; fora da suíte padrão) ------------------------------


@pytest.mark.llm_real
@pytest.mark.skipif(not os.environ.get("PAINEL_CHAT_LLM_URL"), reason="sem servidor de IA real (PAINEL_CHAT_LLM_URL)")
def test_ca17_servidor_real_responde_citando(banco, tmp_path, monkeypatch):
    """Roda só de propósito (`pytest -m llm_real` com PAINEL_CHAT_LLM_* e a CA configurados). A latência é medida como
    referência (D007-10), sem limite."""
    monkeypatch.chdir(RAIZ)
    monkeypatch.setenv("PAINEL_AMBIENTE", "demo")
    arm = Armazenamento(tmp_path / "arquivos")
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        with con.transaction():
            catalogo.sincronizar(con, RAIZ / "config" / "fontes.yaml", ator="teste", justificativa="carga de teste")
        demo.semear(con, ["007"], tempo.hoje_local(RelogioFalso(INICIO)), armazenamento=arm)
    app = criar_app(config(banco.url_app), RelogioFalso(INICIO), armazenamento=arm)
    assert app.state.chat.modo_demo is False
    c = _cliente((banco, arm), app=app)
    ev = _eventos(_fluxo(c).text)
    assert ev[-1][1] == "fim", ev[-1]
    assert ev[-1][2]["resultado"] in ("respondida", "sem_base_modelo", "substituida_citacao", "substituida_calculo")


# ---- revisão de código e de segurança (lote 2) ------------------------------------------------------------------

SEGREDO = "DETALHE-INTERNO-DO-GATEWAY"


@pytest.mark.parametrize(
    ("resp", "motivo"),
    [
        (RespostaLLM(status=500, detalhe_erro=SEGREDO), "IA: erro"),
        (RespostaLLM(status=401, detalhe_erro=SEGREDO), "IA: credencial recusada"),
        (RespostaLLM(status=400, detalhe_erro=SEGREDO), "IA: erro"),
        (RespostaLLM(texto=SAIDA_VALIDA, pedacos=6, erro_no_meio=True, detalhe_erro=SEGREDO), "IA: erro"),
    ],
    ids=["500", "401", "400", "error-no-streaming"],
)
def test_erro_do_gateway_grava_a_pergunta_e_vira_ia_indisponivel(semeado, llm, resp, motivo, caplog):
    llm.responder(resp)
    c = _cliente(semeado)
    with caplog.at_level(logging.DEBUG):
        ev = _eventos(_fluxo(c).text)
    m = chatbot.carregar().mensagens
    mensagem = m.ia_recusada if motivo == "IA: credencial recusada" else m.ia_indisponivel
    assert ev[-1][1:] == ("erro", {"codigo": "ia_indisponivel", "mensagem": mensagem})
    pid = ev[0][2]["pergunta_id"]
    reg = _registro(semeado, pid)
    assert (reg["resultado"], reg["motivo_substituicao"], reg["mensagens_fixas"]) == ("erro", motivo, [mensagem])
    assert c.get(f"/api/chat/perguntas/{pid}").status_code == 200
    assert c.get("/api/chat/estado").json()["ia"] == "indisponivel"
    with _con(semeado) as con:
        chamada = con.execute("SELECT * FROM nucleo.ia_chamada WHERE id = %s", (reg["ia_chamada_id"],)).fetchone()
    assert chamada["resultado"] == "erro" and chamada["parametros"]["erro"] == "IAErro"
    assert chamada["parametros"].get("erro_status") == (resp.status if resp.status != 200 else None)
    assert SEGREDO not in json.dumps(reg, default=str) + json.dumps(chamada, default=str) + caplog.text


def test_falha_interna_no_processamento_grava_a_pergunta_como_erro(semeado, monkeypatch):
    def quebrar(*a, **k):
        raise RuntimeError("falha inesperada")

    monkeypatch.setattr(resposta, "processar", quebrar)
    c = _cliente(semeado)
    ev = _eventos(_fluxo(c).text)
    m = chatbot.carregar().mensagens
    assert ev[-1][1:] == ("erro", {"codigo": "interno", "mensagem": m.erro})
    pid = ev[0][2]["pergunta_id"]
    reg = _registro(semeado, pid)
    assert reg["resultado"] == "erro" and reg["texto"] == PERGUNTA and reg["motivo_substituicao"] == "erro interno"
    assert c.get(f"/api/chat/perguntas/{pid}").status_code == 200


def test_cancelar_entre_o_fim_da_geracao_e_a_validacao_cancela_nos_dois_registros(semeado, monkeypatch):
    original = resposta.Controle.travar

    def cancelar_antes(self):
        self.cancelar("usuaria")  # chega exatamente entre o último pedaço e a validação
        return original(self)

    monkeypatch.setattr(resposta.Controle, "travar", cancelar_antes)
    ev = _eventos(_fluxo(_cliente(semeado)).text)
    assert ev[-1][1:] == ("cancelada", {"por": "usuaria", "fase": "geracao"})
    reg = _registro(semeado, ev[0][2]["pergunta_id"])
    assert reg["resultado"] == "cancelada"
    with _con(semeado) as con:
        chamada = con.execute("SELECT resultado FROM nucleo.ia_chamada WHERE id = %s", (reg["ia_chamada_id"],))
        assert chamada.fetchone()["resultado"] == "cancelada"


def test_depois_de_travada_a_geracao_nao_cancela_mais():
    c = resposta.Controle()
    assert c.travar() and not c.cancelar("usuaria") and c.finalizar("respondida")
    c2 = resposta.Controle()
    assert c2.cancelar("usuaria") and not c2.travar()


def test_em_andamento_e_conferido_antes_de_preparar_e_recusas_tem_limite(semeado, llm, monkeypatch):
    llm.responder(RespostaLLM(texto=SAIDA_VALIDA, atraso_inicial_s=30))
    app = _app(semeado)
    servico: atendimento.ServicoChat = app.state.chat
    ana = persistencia.Autor("web", "teste:ana", "Ana", "administradora", uuid.uuid4())
    primeira = _admitir(servico, semeado, ana)
    c = _cliente(semeado, app=app)

    def nao_consultar(*a, **k):
        raise AssertionError("a lista de clientes e fornecedores não deveria ser consultada")

    monkeypatch.setattr(privacidade, "catalogo", nao_consultar)
    servico.cfg = servico.cfg.model_copy(
        update={"fila": servico.cfg.fila.model_copy(update={"max_recusas_gravadas_por_minuto": 2})}
    )
    respostas = [_fluxo(c, f"Pergunta {i} sobre split payment") for i in range(3)]
    assert [r.status_code for r in respostas] == [429, 429, 429]
    assert all(r.json()["em_andamento_id"] == str(primeira.pergunta_id) for r in respostas)
    gravadas = [r.json().get("pergunta_id") for r in respostas]
    assert gravadas[0] and gravadas[1] and gravadas[2] is None  # a 3ª no minuto: 429 sem gravar
    reg = _registro(semeado, gravadas[0])
    assert reg["resultado"] == "recusada_em_andamento" and reg["texto"] == atendimento.TEXTO_NAO_REGISTRADO
    with _con(semeado) as con:
        n = con.execute(
            """SELECT count(*) AS n FROM chatbot.pergunta p JOIN chatbot.resposta r ON r.pergunta_id = p.id
                WHERE p.ator_id = 'teste:ana' AND r.resultado = 'recusada_em_andamento'"""
        ).fetchone()["n"]
    assert n == 2
    servico.encerrar(LIMITE_S)


def _conexoes_do_app(semeado) -> int:
    with _con(semeado) as con:
        return con.execute(
            """SELECT count(*) AS n FROM pg_stat_activity
                WHERE datname = current_database() AND usename = current_user AND pid <> pg_backend_pid()"""
        ).fetchone()["n"]


def test_fluxo_nao_segura_a_conexao_da_requisicao(semeado, llm):
    llm.responder(RespostaLLM(texto=SAIDA_VALIDA, atraso_inicial_s=30))
    with _servidor_web(_app(semeado)) as base:
        c, cab = _entrar(base)
        with c.stream("POST", "/api/chat/perguntas/fluxo", json={"pergunta": PERGUNTA}, headers=cab) as r:
            eventos = _ler(r)  # referência viva: fechar o gerador fecharia a conexão (seria desconexão)
            for nome, _dados, _t in eventos:
                if nome == "gerando":
                    break
            assert llm.esperar(lambda reg: reg.ativas == 1)
            # só a conexão própria da geração; nenhuma da requisição (nem a do `exige`) presa durante o fluxo
            _esperar(lambda: _conexoes_do_app(semeado) == 1)
            assert llm.reg.ativas == 1 and llm.reg.fechadas_pelo_cliente == 0  # ainda gerando, não cancelada
        c.close()


def test_desconexao_antes_do_primeiro_byte_cancela(semeado, llm):
    import socket

    llm.responder(RespostaLLM(texto=SAIDA_VALIDA, atraso_inicial_s=30))
    with _servidor_web(_app(semeado)) as base:
        c, cab = _entrar(base)
        corpo = json.dumps({"pergunta": PERGUNTA}).encode()
        cookies = "; ".join(f"{k}={v}" for k, v in c.cookies.items())
        porta = int(base.rsplit(":", 1)[1])
        pedido = (
            f"POST /api/chat/perguntas/fluxo HTTP/1.1\r\nHost: 127.0.0.1:{porta}\r\nCookie: {cookies}\r\n"
            f"Origin: {cab['Origin']}\r\nX-CSRF-Token: {cab['X-CSRF-Token']}\r\nContent-Type: application/json\r\n"
            f"Content-Length: {len(corpo)}\r\n\r\n"
        ).encode() + corpo
        s = socket.create_connection(("127.0.0.1", porta))
        s.sendall(pedido)
        s.close()  # fecha sem ler nada
        with _con(semeado) as con:

            def cancelada():
                return con.execute(
                    """SELECT r.cancelada_por FROM chatbot.pergunta p JOIN chatbot.resposta r ON r.pergunta_id = p.id
                        WHERE p.ator_id = 'teste:ana' AND r.resultado = 'cancelada'"""
                ).fetchone()

            assert _esperar(cancelada)["cancelada_por"] == "desconexao"
        assert llm.reg.concluidas == 0
        c.close()


def test_encerrar_o_servidor_com_fluxo_aberto_cancela_por_encerramento(semeado, llm):
    llm.responder(RespostaLLM(texto=SAIDA_VALIDA, pedacos=60, atraso_por_pedaco_s=0.2))  # ~12 s de geração
    porta = porta_livre()
    srv = uvicorn.Server(uvicorn.Config(_app(semeado), host="127.0.0.1", port=porta, log_config=None,
                                        access_log=False, lifespan="on", timeout_graceful_shutdown=1))  # fmt: skip
    t = threading.Thread(target=srv.run, name="uvicorn-teste")
    t.start()
    _esperar(lambda: srv.started)
    c, cab = _entrar(f"http://127.0.0.1:{porta}")
    lidos: list[str] = []

    def ler():
        try:
            with c.stream("POST", "/api/chat/perguntas/fluxo", json={"pergunta": PERGUNTA}, headers=cab) as r:
                for nome, _dados, _t in _ler(r):
                    lidos.append(nome)
        except httpx.HTTPError:
            pass

    leitor = threading.Thread(target=ler)
    leitor.start()
    _esperar(lambda: "gerando" in lidos)
    srv.should_exit = True
    t.join(LIMITE_S)
    leitor.join(LIMITE_S)
    c.close()
    assert not t.is_alive() and not leitor.is_alive()
    with _con(semeado) as con:
        reg = con.execute(
            """SELECT r.resultado, r.cancelada_por, r.cancelada_fase FROM chatbot.pergunta p
                 JOIN chatbot.resposta r ON r.pergunta_id = p.id WHERE p.ator_id = 'teste:ana'"""
        ).fetchone()
    assert (reg["resultado"], reg["cancelada_por"], reg["cancelada_fase"]) == ("cancelada", "encerramento", "geracao")
    assert llm.esperar(lambda r: r.fechadas_pelo_cliente == 1, 2.0)
