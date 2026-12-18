"""Adaptador local em streaming cancelável e servidor compatível com OpenAI (007, lote 2), contra o servidor falso.
Nenhum teste usa o servidor de IA real nem rede externa."""

from __future__ import annotations

import json
import logging
import threading
import time

import pytest
from pydantic import SecretStr

from painel.chatbot import embeddings
from painel.nucleo.ia.adaptadores.local import AdaptadorLocal
from painel.nucleo.ia.tipos import (
    IACancelada,
    IAErro,
    IAIndisponivel,
    IAOcupada,
    IATimeout,
    Mensagem,
    PedidoEstruturado,
)
from tests.llm_falso import LlmFalso, RespostaLLM, porta_livre

SAIDA = json.dumps({"tipo": "resposta", "frases": [{"texto": "Frase.", "citacoes": [1]}] * 3})


def _pedido(timeout_s: float = 10.0, **kw) -> PedidoEstruturado:
    return PedidoEstruturado("chat_resposta", [Mensagem("user", "x")], {"type": "object"}, 300, timeout_s, **kw)


@pytest.fixture
def llm():
    falso = LlmFalso(modelo="kaike-qwen3-8b")
    yield falso
    falso.parar()


def test_cancelar_no_meio_fecha_a_conexao_em_menos_de_1s(llm):
    llm.responder(RespostaLLM(texto=SAIDA, pedacos=40, atraso_por_pedaco_s=0.05))
    fluxo = AdaptadorLocal(llm.url).gerar_estruturado_stream(_pedido())
    it = iter(fluxo)
    assert next(it)
    t0 = time.monotonic()
    threading.Thread(target=fluxo.fechar).start()
    with pytest.raises(IACancelada):
        for _ in it:
            pass
    assert time.monotonic() - t0 < 1.0
    assert llm.esperar(lambda r: r.fechadas_pelo_cliente == 1, 1.0)  # o servidor viu a conexão fechada
    assert llm.reg.concluidas == 0


def test_cancelar_antes_do_primeiro_pedaco_nao_espera_o_servidor(llm):
    llm.responder(RespostaLLM(texto=SAIDA, atraso_inicial_s=3.0))
    fluxo = AdaptadorLocal(llm.url).gerar_estruturado_stream(_pedido())
    erro: list[IACancelada] = []

    def consumir():
        try:
            list(fluxo)
        except IACancelada as e:
            erro.append(e)

    t = threading.Thread(target=consumir)
    t.start()
    assert llm.esperar(lambda r: r.ativas == 1)  # pedido chegou; o "modelo" ainda processa o prompt
    t0 = time.monotonic()
    fluxo.fechar()
    t.join(2.0)
    assert not t.is_alive() and isinstance(erro[0], IACancelada)
    assert time.monotonic() - t0 < 1.0


def test_fluxo_completo_junta_e_tira_raciocinio(llm):
    llm.responder(RespostaLLM(texto="<think>pensando...</think>\n" + SAIDA, pedacos=7))
    fluxo = AdaptadorLocal(llm.url, modelo="kaike-qwen3-8b").gerar_estruturado_stream(_pedido())
    assert "".join(fluxo) == SAIDA and fluxo.resposta.texto == SAIDA
    assert (fluxo.resposta.tokens_entrada, fluxo.resposta.tokens_saida) == (120, 30)
    llm.responder(RespostaLLM(texto="<think>x</think>" + SAIDA))
    assert AdaptadorLocal(llm.url).gerar_estruturado(_pedido()).texto == SAIDA


def test_servidor_openai_chave_corpo_extra_amostragem_e_saude(llm, caplog):
    llm.chave = "sk-virtual-litellm-123"
    llm.responder(RespostaLLM(texto=SAIDA))
    a = AdaptadorLocal(llm.url + "/", modelo="kaike-qwen3-8b", servidor="openai", chave=SecretStr(llm.chave),
                       saude_caminho="", corpo_extra={"chat_template_kwargs": {"enable_thinking": False}})  # fmt: skip
    with caplog.at_level(logging.DEBUG):
        assert "".join(a.gerar_estruturado_stream(_pedido(temperatura=0.2, top_p=0.8, prioridade=-1))) == SAIDA
        assert a.saude().ok
    corpo, cab = llm.reg.corpos[0], llm.reg.cabecalhos[0]
    assert cab["Authorization"] == f"Bearer {llm.chave}"
    assert "cache_prompt" not in corpo and corpo["chat_template_kwargs"] == {"enable_thinking": False}
    assert (corpo["temperature"], corpo["top_p"], corpo["priority"], corpo["model"]) == (0.2, 0.8, -1, "kaike-qwen3-8b")
    assert llm.chave not in caplog.text
    sem_chave = AdaptadorLocal(llm.url, modelo="kaike-qwen3-8b", servidor="openai", saude_caminho="").saude()
    assert not sem_chave.ok and "credencial recusada" in sem_chave.motivo


def test_429_do_gateway_e_ocupado_so_no_openai(llm, caplog):
    llm.responder(RespostaLLM(status=429))
    with caplog.at_level(logging.WARNING), pytest.raises(IAOcupada, match="ocupado"):
        list(AdaptadorLocal(llm.url, servidor="openai").gerar_estruturado_stream(_pedido()))
    assert "ocupado" in caplog.text
    assert issubclass(IAOcupada, IAIndisponivel)
    with pytest.raises(IAErro):  # llama-server: comportamento anterior (002/004/005 não mudam)
        AdaptadorLocal(llm.url).gerar_estruturado(_pedido())


def test_servidor_fora_do_ar():
    with pytest.raises(IAIndisponivel, match="sem conexão"):
        list(AdaptadorLocal(f"http://127.0.0.1:{porta_livre()}").gerar_estruturado_stream(_pedido()))


def test_tls_falhando_tem_mensagem_clara(llm):
    # https contra um servidor só http: o aperto de mão TLS falha (mesmo caminho de CA ausente)
    a = AdaptadorLocal(llm.url.replace("http://", "https://"), modelo="m", saude_caminho="")
    s = a.saude()
    assert not s.ok and "verificação TLS" in s.motivo and "PAINEL_LLM_CA_ARQUIVO" in s.motivo
    with pytest.raises(IAIndisponivel, match="verificação TLS"):
        list(a.gerar_estruturado_stream(_pedido()))


# ---- embeddings ------------------------------------------------------------------------------------------------


def test_embedder_local_lotes_ordem_prefixo_e_chave(llm):
    llm.chave = "sk-embed-456"
    e = embeddings.EmbedderLocal(url=llm.url + "/v1", modelo="kaike-qwen3-embed-0.6b", chave=SecretStr(llm.chave),
                                 lote=2, enviar_dimensoes=True, prefixo_consulta="Consulta: ")  # fmt: skip
    textos = [("split payment ibs", ["split"]), ("outra coisa", []), ("split payment", []), ("x", []), ("y", [])]
    vetores = e.vetores_documentos(textos)
    assert len(vetores) == 5 and all(len(v) == 1024 for v in vetores)
    assert vetores[0] != vetores[1]  # ordem por `index`, não pela ordem da resposta
    assert [len(c["input"]) for c in llm.reg.corpos] == [2, 2, 1]
    assert all(c["dimensions"] == 1024 and c["model"] == "kaike-qwen3-embed-0.6b" for c in llm.reg.corpos)
    e.vetor_consulta("split payment", [])
    assert llm.reg.corpos[-1]["input"] == ["Consulta: split payment"]
    s = e.saude()
    assert s.ok and s.motivo == "dimensão 1024"


def test_embedder_local_dimensao_divergente_e_fora_do_ar(llm):
    llm.dimensao_embedding = 768
    e = embeddings.EmbedderLocal(url=llm.url, modelo="m")
    with pytest.raises(embeddings.DimensaoDivergente, match="dimensão 768"):
        e.vetor_consulta("x", [])
    llm.embeddings_status = 503
    with pytest.raises(embeddings.EmbeddingIndisponivel):
        e.vetor_consulta("x", [])
    llm.embeddings_status = 400
    with pytest.raises(embeddings.EmbeddingErro):
        e.vetor_consulta("x", [])
    with pytest.raises(embeddings.EmbeddingIndisponivel, match="sem conexão"):
        embeddings.EmbedderLocal(url=f"http://127.0.0.1:{porta_livre()}", modelo="m").vetor_consulta("x", [])


# ---- revisão de segurança (007, lote 2) -------------------------------------------------------------------------


def test_erro_http_sem_corpo_no_chatbot_e_com_trecho_no_lote(llm):
    segredo = "DETALHE-INTERNO-DO-GATEWAY"
    for status in (400, 401, 404, 500, 502):
        llm.responder(RespostaLLM(status=status, detalhe_erro=segredo))
        with pytest.raises(IAErro) as e:
            list(AdaptadorLocal(llm.url, detalhar_erros=False).gerar_estruturado_stream(_pedido()))
        assert e.value.status == status and segredo not in str(e.value)
    llm.responder(RespostaLLM(status=500, detalhe_erro=segredo))
    with pytest.raises(IAErro, match=segredo) as e:  # lote (002/004/005): como antes, com trecho do corpo
        AdaptadorLocal(llm.url).gerar_estruturado(_pedido())
    assert e.value.status == 500


def test_error_no_meio_do_streaming_sem_detalhe(llm):
    llm.responder(RespostaLLM(texto=SAIDA, pedacos=5, erro_no_meio=True, detalhe_erro="DETALHE-INTERNO"))
    with pytest.raises(IAErro) as e:
        list(AdaptadorLocal(llm.url, detalhar_erros=False).gerar_estruturado_stream(_pedido()))
    assert e.value.status is None and "DETALHE-INTERNO" not in str(e.value)


def test_corpo_de_erro_le_no_maximo_1kb(llm):
    # 5 MB de corpo, 2 KB na hora e o resto a 1 KB / 0,2 s: ler tudo levaria muitos minutos
    llm.responder(RespostaLLM(status=500, erro_grande_bytes=5_000_000))
    t0 = time.monotonic()
    with pytest.raises(IAErro, match="HTTP 500"):
        AdaptadorLocal(llm.url).gerar_estruturado(_pedido())
    assert time.monotonic() - t0 < 2.0


def test_servidor_que_goteja_sem_quebra_de_linha_nao_segura_alem_do_prazo(llm):
    llm.responder(RespostaLLM(gotejar_s=0.05))
    t0 = time.monotonic()
    with pytest.raises(IATimeout):
        list(AdaptadorLocal(llm.url).gerar_estruturado_stream(_pedido(timeout_s=0.5)))
    assert time.monotonic() - t0 < 1.5


def test_linha_sse_gigante_e_recusada(llm):
    llm.responder(RespostaLLM(linha_gigante_bytes=400 * 1024))
    t0 = time.monotonic()
    with pytest.raises(IAErro, match="linha SSE passou"):
        list(AdaptadorLocal(llm.url).gerar_estruturado_stream(_pedido()))
    assert time.monotonic() - t0 < 2.0
