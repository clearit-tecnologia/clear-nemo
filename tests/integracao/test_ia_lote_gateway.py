"""Lote (002/004/005) pelo gateway LiteLLM do GX10, com servidor falso (decisão de 20/12/2026).

Modo servidor (`PAINEL_LLM_MODELO` + `PAINEL_LLM_REVISAO`, sem arquivo), revisão gravada em `ia_chamada`, chave
própria do lote, saída fora do schema (drop_params), HTTP 429 adiado sem consumir tentativa, teto de simultâneas,
workers da fila `ia` e `painel ia verificar`. Nenhuma chamada ao gateway real.
"""

import logging
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from pydantic import BaseModel, ConfigDict, Field

from painel.nucleo import banco as nbanco
from painel.nucleo import fila
from painel.nucleo.arquivos import Armazenamento
from painel.nucleo.fila import FalhaTemporaria
from painel.nucleo.ia import fabrica
from painel.nucleo.ia.adaptadores.local import AdaptadorLocal
from painel.nucleo.ia.configuracao import carregar_config_llm, carregar_tarefas
from painel.nucleo.ia.privacidade import GuardaPrivacidade
from painel.nucleo.ia.servico import ESPERA_OCUPADA_S, ServicoIA
from painel.nucleo.ia.tipos import IAErro, IAOcupada, Mensagem, PedidoEstruturado
from painel.nucleo.tempo import RelogioFalso
from tests.llm_falso import LlmFalso, RespostaLLM

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "ia" / "recursos"
T0 = datetime(2026, 12, 20, 12, tzinfo=UTC)
MODELO = "kaike-qwen35-35b"
REVISAO = "9d1823d2dee688a6b25e77009dc727688c44936e"
CHAVE_LOTE = "sk-teste-lote-123"
CHAVE_CHAT = "sk-teste-chat-456"
TAREFAS = {
    "tarefas": {
        "teste": {
            "prompt": {"nome": "teste", "versao": 1},
            "schema": {"nome": "teste", "versao": 1},
            "max_tokens_saida": 200,
            "timeout_s": 10,
        }
    }
}
TEXTO = {"titulo": "Ato Conjunto RFB/CGIBS nº 1", "texto": "Dispõe sobre o split payment da CBS e do IBS."}
CONTEXTO = {"temas": "split_payment, credito_presumido"}
VALIDA = '{"temas": ["split_payment"], "resumo": "Regras do split payment."}'
SONDA_OK = '{"verificacao_painel": "ok-7f3a", "numero": 7}'
SEGREDO_CORPO = "CORPO-DE-ERRO-DO-GATEWAY-nao-pode-vazar"


class SaidaTeste(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    temas: list[str]
    resumo: str = Field(max_length=200)


def _enum_temas(schema: dict) -> dict:
    schema["properties"]["temas"]["items"]["enum"] = ["split_payment", "credito_presumido"]
    return schema


@pytest.fixture
def gateway(monkeypatch):
    """Gateway falso do lote, com a chave do lote; `PAINEL_LLM_*` no modo servidor apontando para ele."""
    falso = LlmFalso(modelo=MODELO)
    falso.chave = CHAVE_LOTE
    monkeypatch.setenv("PAINEL_LLM_URL", falso.url + "/v1")
    monkeypatch.setenv("PAINEL_LLM_MODELO", MODELO)
    monkeypatch.setenv("PAINEL_LLM_REVISAO", REVISAO)
    monkeypatch.setenv("PAINEL_LLM_CHAVE", CHAVE_LOTE)
    monkeypatch.setenv("PAINEL_LLM_CORPO_EXTRA", '{"chat_template_kwargs": {"enable_thinking": false}}')
    yield falso
    falso.parar()


@pytest.fixture
def servico(banco, tmp_path, gateway):
    adaptador = fabrica.criar_adaptador(carregar_config_llm(), "producao")
    s = ServicoIA(
        adaptador,
        lambda: nbanco.conectar(banco.url_app),
        Armazenamento(tmp_path / "arquivos"),
        RelogioFalso(T0),
        carregar_tarefas(None, TAREFAS),
        GuardaPrivacidade(),
        raiz_recursos=FIXTURES,
    )
    yield s
    adaptador.fechar()


def _chamadas(banco) -> list[dict]:
    with nbanco.conectar(banco.url_app) as con:
        return con.execute("SELECT * FROM nucleo.ia_chamada ORDER BY id").fetchall()


def _executar(servico: ServicoIA):
    return servico.executar("teste", texto_norma=TEXTO, contexto=CONTEXTO, Modelo=SaidaTeste, especializar=_enum_temas)


def test_modo_servidor_grava_modelo_e_revisao_e_usa_a_chave_do_lote(servico, gateway, banco, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", CHAVE_CHAT)  # nunca vale para o lote
    gateway.responder(RespostaLLM(texto=VALIDA, pedacos=5))
    saida = _executar(servico)
    assert saida.dados.temas == ["split_payment"] and (saida.adaptador, saida.modelo) == ("local", MODELO)
    [c] = _chamadas(banco)
    assert (c["adaptador"], c["modelo"], c["modelo_sha256"], c["resultado"]) == ("local", MODELO, None, "valida")
    assert c["parametros"]["modelo_revisao"] == REVISAO
    corpo = gateway.reg.corpos[0]
    assert corpo["model"] == MODELO and corpo["chat_template_kwargs"] == {"enable_thinking": False}
    assert corpo["response_format"]["type"] == "json_schema" and "cache_prompt" not in corpo
    assert gateway.reg.cabecalhos[0]["Authorization"] == f"Bearer {CHAVE_LOTE}"


@pytest.mark.parametrize(
    "bruta",
    [
        "Olá! O ato trata de split payment.",  # gateway descartou response_format (drop_params): texto livre
        '{"temas": ["split_payment"], "resumo": "ok", "comentario": "a mais"}',  # campo fora do schema
        '{"temas": "split_payment", "resumo": "ok"}',  # tipo errado
        '{"temas": ["split_payment"], "resumo": "' + "x" * 250 + '"}',  # acima do max_length
    ],
)
def test_resposta_fora_do_schema_e_falha_da_tentativa(servico, gateway, banco, bruta):
    """Sem gramática garantida, a validação estrita (pydantic, `extra="forbid"`) segura a saída em todo adaptador."""
    gateway.responder(RespostaLLM(texto=bruta))
    with pytest.raises(FalhaTemporaria) as erro:
        _executar(servico)
    assert erro.value.causa == "saida_invalida"
    [c] = _chamadas(banco)
    assert c["resultado"] == "invalida" and c["parametros"]["modelo_revisao"] == REVISAO
    assert "xxxxxxxx" not in c["parametros"]["validacao"] and "a mais" not in c["parametros"]["validacao"]


def test_enum_da_especializacao_fica_para_a_feature(servico, gateway, banco):
    """Tema fora do enum especializado passa pelo serviço: a feature descarta o item por código (CA002-03), como já
    fazia com os adaptadores sem gramática."""
    gateway.responder(RespostaLLM(texto='{"temas": ["tema_inventado"], "resumo": "ok"}'))
    assert _executar(servico).dados.temas == ["tema_inventado"]
    assert [c["resultado"] for c in _chamadas(banco)] == ["valida"]


def _tarefa_ia(servico: ServicoIA) -> dict[str, fila.Tarefa]:
    def executar(ctx, t):
        _executar(servico)
        return None

    return {"teste.ia": fila.Tarefa("teste.ia", "ia", executar)}


def _enfileirar(banco, chave: str) -> int:
    with nbanco.transacao(banco.url_app) as con:
        return fila.enfileirar(con, fila="ia", tipo="teste.ia", chave=chave, payload={}, prioridade=50, agora=T0,
                               max_tentativas=3, timeout_s=60)  # fmt: skip


def _trabalho(banco, tid: int) -> tuple[dict, list[dict]]:
    with nbanco.conectar(banco.url_app) as con:
        t = con.execute("SELECT * FROM nucleo.trabalho WHERE id = %s", (tid,)).fetchone()
        tentativas = con.execute(
            "SELECT resultado, detalhe, ia_chamada_id FROM nucleo.trabalho_tentativa WHERE trabalho_id = %s "
            "ORDER BY numero",
            (tid,),
        ).fetchall()
    return t, tentativas


@pytest.mark.parametrize(("retry_after", "espera"), [("17", 17), (None, ESPERA_OCUPADA_S)])
def test_429_adia_sem_consumir_tentativa_e_sem_gravar_o_corpo(
    servico, gateway, banco, caplog, retry_after, espera
):  # fmt: skip
    gateway.responder(RespostaLLM(status=429, retry_after=retry_after, detalhe_erro=SEGREDO_CORPO))
    tid = _enfileirar(banco, f"t429-{retry_after}")
    ctx = fila.ContextoTrabalho(url_banco=banco.url_app, relogio=RelogioFalso(T0))
    with caplog.at_level(logging.DEBUG):
        fila.executar_um(ctx, "ia", registro=_tarefa_ia(servico))
    t, tentativas = _trabalho(banco, tid)
    assert (t["estado"], t["tentativas"], t["ultima_causa"]) == ("pendente", 0, "indisponivel")
    assert t["disponivel_em"] == T0 + timedelta(seconds=espera)
    assert [x["resultado"] for x in tentativas] == ["indisponivel"]
    [c] = _chamadas(banco)
    assert c["resultado"] == "indisponivel" and c["parametros"]["ocupada"] is True
    assert c["parametros"]["ocupada_origem"] == "http_429" and tentativas[0]["ia_chamada_id"] == c["id"]
    registrado = str(tentativas) + str(c["parametros"]) + caplog.text
    assert SEGREDO_CORPO not in registrado and CHAVE_LOTE not in registrado


def test_resposta_fora_do_schema_consome_tentativa_na_fila(servico, gateway, banco):
    gateway.responder(RespostaLLM(texto="Olá!"))
    tid = _enfileirar(banco, "t-invalida")
    ctx = fila.ContextoTrabalho(url_banco=banco.url_app, relogio=RelogioFalso(T0))
    fila.executar_um(ctx, "ia", registro=_tarefa_ia(servico))
    t, tentativas = _trabalho(banco, tid)
    assert (t["estado"], t["tentativas"], t["ultima_causa"]) == ("pendente", 1, "saida_invalida")
    assert [x["resultado"] for x in tentativas] == ["saida_invalida"]
    [c] = _chamadas(banco)
    assert tentativas[0]["ia_chamada_id"] == c["id"]  # a tentativa aponta para a chamada de IA


def test_servico_com_mais_chamadores_que_vagas_adia_rapido(banco, tmp_path, gateway, monkeypatch):
    """WORKERS > SIMULTANEAS (só possível fora da configuração validada): quem não acha vaga espera no máximo
    `CONEXAO_S` e é adiado (teto_local), sem segurar o trabalho pelo prazo inteiro da geração."""
    monkeypatch.setenv("PAINEL_LLM_SIMULTANEAS", "1")
    monkeypatch.setenv("PAINEL_LLM_CONEXAO_S", "1")
    adaptador = fabrica.criar_adaptador(carregar_config_llm(), "producao")
    servico = ServicoIA(adaptador, lambda: nbanco.conectar(banco.url_app), Armazenamento(tmp_path / "arq"),
                        RelogioFalso(T0), carregar_tarefas(None, TAREFAS), GuardaPrivacidade(),
                        raiz_recursos=FIXTURES)  # fmt: skip
    gateway.responder(RespostaLLM(texto=VALIDA, atraso_inicial_s=3.0))
    resultado: dict = {}
    primeiro = threading.Thread(target=lambda: resultado.update(saida=_executar(servico)), daemon=True)
    try:
        primeiro.start()
        assert gateway.esperar(lambda r: r.ativas == 1)
        t0 = time.monotonic()
        with pytest.raises(fila.Adiar) as adiado:
            _executar(servico)
        assert time.monotonic() - t0 < 2.0  # ~CONEXAO_S, não os 10 s de timeout da tarefa
        assert adiado.value.causa == "indisponivel"
        primeiro.join(timeout=10)
        assert resultado["saida"].dados.temas == ["split_payment"]
        chamadas = _chamadas(banco)
        ocupada = [c for c in chamadas if c["resultado"] == "indisponivel"]
        assert len(ocupada) == 1 and ocupada[0]["parametros"]["ocupada_origem"] == "teto_local"
        assert len(gateway.reg.corpos) == 1  # o segundo nem chegou ao servidor
    finally:
        adaptador.fechar()


def test_erro_http_do_gateway_registra_so_o_status(servico, gateway, banco, caplog):
    gateway.responder(RespostaLLM(status=400, detalhe_erro=SEGREDO_CORPO))
    with caplog.at_level(logging.DEBUG), pytest.raises(IAErro) as erro:
        _executar(servico)
    assert erro.value.status == 400 and SEGREDO_CORPO not in str(erro.value)
    [c] = _chamadas(banco)
    assert c["resultado"] == "erro" and c["parametros"]["erro_status"] == 400
    assert SEGREDO_CORPO not in str(c["parametros"]) + caplog.text


def test_teto_de_chamadas_simultaneas():
    falso = LlmFalso(modelo=MODELO)
    falso.responder(RespostaLLM(texto=VALIDA, atraso_inicial_s=0.3))
    adaptador = AdaptadorLocal(falso.url, modelo=MODELO, servidor="openai", simultaneas=2)
    pedido = PedidoEstruturado("teste", [Mensagem("user", "x")], {"type": "object"}, 50, 5.0)
    try:
        threads = [threading.Thread(target=adaptador.gerar_estruturado, args=(pedido,)) for _ in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10)
        assert falso.reg.concluidas == 6 and falso.reg.max_simultaneas == 2
        # vaga não liberada dentro do prazo do pedido → ocupado (adiado no lote), sem chamar o servidor
        curto = PedidoEstruturado("teste", [Mensagem("user", "x")], {"type": "object"}, 50, 0.2)
        assert adaptador._vagas is not None
        adaptador._vagas.acquire()
        adaptador._vagas.acquire()
        with pytest.raises(IAOcupada, match="2 chamada") as ocupada:
            adaptador.gerar_estruturado(curto)
        assert ocupada.value.origem == "teto_local"
        assert len(falso.reg.corpos) == 6
    finally:
        adaptador.fechar()
        falso.parar()


def test_fila_ia_com_varios_workers(banco, monkeypatch):
    em_curso = {"agora": 0, "max": 0}
    trava = threading.Lock()
    feitos: list[str] = []

    def executar(ctx, t):
        with trava:
            em_curso["agora"] += 1
            em_curso["max"] = max(em_curso["max"], em_curso["agora"])
        time.sleep(0.2)
        with trava:
            em_curso["agora"] -= 1
            feitos.append(t.chave)
        return None

    monkeypatch.setitem(fila.REGISTRO, "teste.ia", fila.Tarefa("teste.ia", "ia", executar))
    for n in range(6):
        _enfileirar(banco, f"w{n}")
    parar = threading.Event()
    ctx = fila.ContextoTrabalho(url_banco=banco.url_app, relogio=RelogioFalso(T0))
    laco = threading.Thread(target=fila.executar_laco, args=(ctx, "ia", parar),
                            kwargs={"ocioso_s": 0.05, "workers": 3}, daemon=True)  # fmt: skip
    laco.start()
    try:
        fim = time.monotonic() + 15
        while len(feitos) < 6 and time.monotonic() < fim:
            time.sleep(0.05)
    finally:
        parar.set()
        laco.join(timeout=15)
    assert sorted(feitos) == [f"w{n}" for n in range(6)]  # cada trabalho uma vez só
    assert 2 <= em_curso["max"] <= 3
    with pytest.raises(ValueError, match="workers"):
        fila.executar_laco(ctx, "ia", threading.Event(), workers=0)


def test_parada_espera_os_workers_antes_de_soltar_a_trava(banco, monkeypatch):
    """Com `parar`, o laço só devolve a trava depois que os outros workers terminam o trabalho em curso."""
    iniciados = threading.Event()
    trava_livre_durante: list[bool] = []
    feitos: list[str] = []

    def executar(ctx, t):
        if t.chave == "lento":
            iniciados.set()
            time.sleep(1.5)
            with nbanco.conectar(banco.url_app, autocommit=True) as outra:  # outra instância tentaria a fila
                ok = outra.execute("SELECT pg_try_advisory_lock(%s, hashtext('fila:ia')) AS ok",
                                   (fila.TRAVA_FILA,)).fetchone()["ok"]  # fmt: skip
                trava_livre_durante.append(ok)
        feitos.append(t.chave)
        return None

    monkeypatch.setitem(fila.REGISTRO, "teste.ia", fila.Tarefa("teste.ia", "ia", executar))
    _enfileirar(banco, "lento")
    parar = threading.Event()
    ctx = fila.ContextoTrabalho(url_banco=banco.url_app, relogio=RelogioFalso(T0))
    laco = threading.Thread(target=fila.executar_laco, args=(ctx, "ia", parar),
                            kwargs={"ocioso_s": 0.05, "workers": 3}, daemon=True)  # fmt: skip
    laco.start()
    assert iniciados.wait(5)
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        assert fila.espera_parada_s(con, "ia") == 60 + fila.FOLGA_ARRENDAMENTO.total_seconds()  # timeout_s=60
    parar.set()
    laco.join(timeout=10)
    assert not laco.is_alive() and feitos == ["lento"] and trava_livre_durante == [False]
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        assert fila.espera_parada_s(con, "ia") == fila.FOLGA_ARRENDAMENTO.total_seconds()  # nada em execução


# ---- painel ia verificar ------------------------------------------------------------------------------------------


@pytest.fixture
def logs_restaurados():
    raiz = logging.getLogger()
    handlers, nivel = list(raiz.handlers), raiz.level
    yield
    for h in list(raiz.handlers):
        raiz.removeHandler(h)
    for h in handlers:
        raiz.addHandler(h)
    raiz.setLevel(nivel)


@pytest.fixture
def chat(monkeypatch):
    """Servidor falso do chat e dos embeddings, com a chave do chat (outra que a do lote)."""
    falso = LlmFalso(modelo="kaike-qwen3-8b")
    falso.chave = CHAVE_CHAT
    monkeypatch.setenv("PAINEL_AMBIENTE", "producao")
    monkeypatch.setenv("PAINEL_CHAT_LLM_ADAPTADOR", "local")
    monkeypatch.setenv("PAINEL_CHAT_LLM_URL", falso.url + "/v1")
    monkeypatch.setenv("PAINEL_CHAT_LLM_MODELO", "kaike-qwen3-8b")
    monkeypatch.setenv("PAINEL_CHAT_LLM_REVISAO", "rev-chat")
    monkeypatch.setenv("PAINEL_CHAT_LLM_CHAVE", CHAVE_CHAT)
    monkeypatch.setenv("PAINEL_EMBED_ADAPTADOR", "local")
    monkeypatch.setenv("PAINEL_EMBED_URL", falso.url + "/v1")
    monkeypatch.setenv("PAINEL_EMBED_MODELO", "kaike-qwen3-embed-06b")
    monkeypatch.setenv("PAINEL_EMBED_REVISAO", "97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3")
    monkeypatch.setenv("PAINEL_EMBED_CHAVE", CHAVE_CHAT)
    yield falso
    falso.parar()


def test_ia_verificar_chat_embeddings_e_lote_com_chaves_separadas(chat, gateway, capsys, logs_restaurados):
    from painel import cli

    gateway.responder(RespostaLLM(texto=SONDA_OK))
    assert cli.main(["ia", "verificar"]) == 0
    saida = capsys.readouterr().out
    porta_chat, porta_lote = chat.url.rsplit(":", 1)[1], gateway.url.rsplit(":", 1)[1]
    assert f"LLM http://127.0.0.1:{porta_chat} (modelo kaike-qwen3-8b, revisão rev-chat): ok; latência " in saida
    assert (
        f"Embeddings http://127.0.0.1:{porta_chat} (modelo kaike-qwen3-embed-06b, "
        "revisão 97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3): ok (dimensão 1024); latência "
    ) in saida
    assert f"LLM do lote (local) http://127.0.0.1:{porta_lote} (modelo {MODELO}, revisão {REVISAO}): ok;" in saida
    assert "Saída estruturada do lote (json_schema): ok; latência " in saida
    assert CHAVE_LOTE not in saida and CHAVE_CHAT not in saida and "/v1" not in saida
    sonda = gateway.reg.corpos[-1]
    assert sonda["response_format"]["json_schema"]["strict"] is True and sonda["model"] == MODELO
    assert sonda["chat_template_kwargs"] == {"enable_thinking": False}


def test_ia_verificar_detecta_drop_params_e_chave_trocada(chat, gateway, capsys, logs_restaurados, monkeypatch):
    from painel import cli

    gateway.exigir_json_schema = False
    gateway.responder(RespostaLLM(texto="Olá! Tudo bem?"))  # response_format descartado: texto livre
    assert cli.main(["ia", "verificar"]) == 1
    saida = capsys.readouterr().out
    assert "Saída estruturada do lote (json_schema): FALHA: resposta não é JSON" in saida
    assert "drop_params" in saida
    gateway.responder(RespostaLLM(texto='{"verificacao_painel": "outro", "numero": 7}'))
    assert cli.main(["ia", "verificar"]) == 1
    assert "FALHA: resposta fora do schema (verificacao_painel); o gateway pode" in capsys.readouterr().out
    monkeypatch.setenv("PAINEL_LLM_CHAVE", CHAVE_CHAT)  # a chave do chat não vale no lote
    assert cli.main(["ia", "verificar"]) == 1
    saida = capsys.readouterr().out
    assert "LLM do lote (local)" in saida and "FALHA: credencial recusada (HTTP 401)" in saida
    assert "Saída estruturada" not in saida and CHAVE_CHAT not in saida
