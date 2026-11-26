import json
import time

import pytest
from pydantic import SecretStr

from painel.nucleo.ia.adaptadores.externo import AdaptadorExterno
from painel.nucleo.ia.adaptadores.local import AdaptadorLocal
from painel.nucleo.ia.tipos import IAErro, IAIndisponivel, IATimeout, Mensagem, PedidoEstruturado, PedidoTexto
from tests.llm_falso import LlmFalso, RespostaLLM, porta_livre

SCHEMA = {"type": "object", "properties": {"temas": {"type": "array"}}}


def _pedido(timeout_s=5.0, **kw):
    return PedidoEstruturado(
        "classificacao",
        [Mensagem("system", "regras"), Mensagem("user", "texto")],
        SCHEMA,
        max_tokens=300,
        timeout_s=timeout_s,
        **kw,
    )


@pytest.fixture
def llm():
    falso = LlmFalso()
    yield falso
    falso.parar()


def test_local_envia_json_schema_e_junta_o_streaming(llm):
    llm.responder(RespostaLLM(texto='{"temas": ["split_payment"]}', pedacos=5))
    adaptador = AdaptadorLocal(llm.url, modelo="modelo-teste.gguf", modelo_sha256="b" * 64)
    r = adaptador.gerar_estruturado(_pedido(temperatura=0.3, seed=44))
    assert r.texto == '{"temas": ["split_payment"]}'
    assert (r.modelo, r.modelo_sha256, r.tokens_entrada, r.tokens_saida) == ("modelo-teste.gguf", "b" * 64, 120, 30)
    corpo = llm.reg.corpos[0]
    assert corpo["response_format"] == {
        "type": "json_schema",
        "json_schema": {"name": "classificacao", "schema": SCHEMA, "strict": True},
    }
    assert corpo["stream"] is True and corpo["cache_prompt"] is True
    assert (corpo["max_tokens"], corpo["temperature"], corpo["seed"]) == (300, 0.3, 44)
    assert corpo["messages"] == [{"role": "system", "content": "regras"}, {"role": "user", "content": "texto"}]


def test_local_fecha_a_conexao_quando_o_servidor_nao_responde(llm):
    llm.responder(RespostaLLM(texto='{"temas": []}', atraso_inicial_s=1.5, pedacos=20, atraso_por_pedaco_s=0.01))
    adaptador = AdaptadorLocal(llm.url)
    t0 = time.monotonic()
    with pytest.raises(IATimeout):
        adaptador.gerar_estruturado(_pedido(timeout_s=0.4))
    assert time.monotonic() - t0 < 1.2
    assert llm.esperar(lambda r: r.fechadas_pelo_cliente == 1)
    assert llm.reg.concluidas == 0


def test_local_corta_geracao_que_passa_do_prazo(llm):
    llm.responder(RespostaLLM(texto="x" * 200, pedacos=100, atraso_por_pedaco_s=0.05))
    adaptador = AdaptadorLocal(llm.url)
    t0 = time.monotonic()
    with pytest.raises(IATimeout, match="conexão fechada"):
        adaptador.gerar_estruturado(_pedido(timeout_s=0.5))
    assert time.monotonic() - t0 < 1.5
    assert llm.esperar(lambda r: r.fechadas_pelo_cliente == 1)
    assert llm.reg.concluidas == 0


def test_local_com_servidor_fora_fica_indisponivel():
    adaptador = AdaptadorLocal(f"http://127.0.0.1:{porta_livre()}")
    with pytest.raises(IAIndisponivel, match="sem conexão"):
        adaptador.gerar_estruturado(_pedido())
    saude = adaptador.saude()
    assert not saude.ok and saude.motivo == "conexão recusada"


def test_local_503_indisponivel_e_400_erro(llm):
    llm.responder(RespostaLLM(status=503), RespostaLLM(status=400))
    adaptador = AdaptadorLocal(llm.url)
    with pytest.raises(IAIndisponivel, match="503"):
        adaptador.gerar_estruturado(_pedido())
    with pytest.raises(IAErro, match="HTTP 400"):
        adaptador.gerar_estruturado(_pedido())


def test_local_saude_confere_modelo_carregado(llm):
    assert AdaptadorLocal(llm.url, modelo="modelo-teste.gguf").saude().ok
    errado = AdaptadorLocal(llm.url, modelo="outro.gguf").saude()
    assert not errado.ok and "difere" in errado.motivo
    llm.saude_status = 503
    assert AdaptadorLocal(llm.url).saude().motivo == "modelo carregando (HTTP 503)"


def test_local_texto_em_streaming_sem_response_format():
    falso = LlmFalso(exigir_json_schema=False)
    try:
        falso.responder(RespostaLLM(texto="Resposta em partes.", pedacos=3))
        partes = list(
            AdaptadorLocal(falso.url).gerar_texto_stream(
                PedidoTexto("chat", [Mensagem("user", "oi")], max_tokens=50, timeout_s=5)
            )
        )
        assert len(partes) == 3 and "".join(partes) == "Resposta em partes."
        assert "response_format" not in falso.reg.corpos[0]
    finally:
        falso.parar()


def test_um_pedido_por_vez_no_servidor(llm):
    llm.responder(RespostaLLM(texto="{}", pedacos=3, atraso_por_pedaco_s=0.02))
    adaptador = AdaptadorLocal(llm.url)
    for _ in range(3):
        adaptador.gerar_estruturado(_pedido())
    assert llm.reg.max_simultaneas == 1 and llm.reg.concluidas == 3


def test_externo_manda_chave_no_cabecalho_sem_cache_prompt(llm):
    llm.responder(RespostaLLM(texto='{"temas": []}'))
    adaptador = AdaptadorExterno(
        llm.url.replace("127.0.0.1", "localhost"), chave=SecretStr("sk-teste-xyz-789"), modelo="modelo-externo"
    )
    r = adaptador.gerar_estruturado(_pedido())
    assert r.texto == '{"temas": []}' and adaptador.nome == "externo" and r.modelo_sha256 is None
    assert llm.reg.cabecalhos[0]["Authorization"] == "Bearer sk-teste-xyz-789"
    corpo = llm.reg.corpos[0]
    assert "cache_prompt" not in corpo and corpo["model"] == "modelo-externo"
    assert json.dumps(corpo).count("json_schema") == 2  # type + chave
    assert adaptador.saude().ok
