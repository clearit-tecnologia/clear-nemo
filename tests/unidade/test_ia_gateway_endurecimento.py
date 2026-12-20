"""Endurecimento do lote pelo gateway (revisão de código e auditoria de segurança de 20/12/2026).

Servidor sempre falso (`tests/llm_falso.py`); nenhuma chamada ao gateway real.
"""

import json
import types

import pytest
from pydantic import SecretStr

from painel.chatbot import servidor_ia
from painel.nucleo import fila
from painel.nucleo.config import ConfiguracaoInvalida
from painel.nucleo.ia import fabrica, sonda
from painel.nucleo.ia.adaptadores import local
from painel.nucleo.ia.adaptadores.local import AdaptadorLocal, espera_sugerida
from painel.nucleo.ia.configuracao import CAMPOS_CORPO_EXTRA, ConfigLLM, carregar_config_llm
from painel.nucleo.ia.tipos import IAErro, Mensagem, PedidoEstruturado, RespostaBruta, Saude
from tests.llm_falso import LlmFalso, RespostaLLM

REVISAO = "9d1823d2dee688a6b25e77009dc727688c44936e"
SHA = "a" * 64


@pytest.fixture
def llm():
    falso = LlmFalso(modelo="kaike-qwen35-35b")
    yield falso
    falso.parar()


def _pedido(timeout_s: float = 5.0) -> PedidoEstruturado:
    return PedidoEstruturado("teste", [Mensagem("user", "x")], {"type": "object"}, 50, timeout_s)


# ---- 12: Retry-After ----------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [
        ("17", 17.0),
        (" 30 ", 30.0),
        ("0", 1.0),  # mínimo de 1 s
        ("900", 900.0),
        ("999999", 900.0),  # teto
        ("1234567", None),  # mais de 6 dígitos
        ("9" * 5000, None),  # sem int() gigante
        ("²", None),  # dígito Unicode que `str.isdigit` aceitaria
        ("-5", None),
        ("+5", None),
        ("1e9", None),
        ("1.5", None),
        ("Wed, 21 Oct 2026 07:28:00 GMT", None),  # forma com data HTTP: ignorada
        ("", None),
        (None, None),
    ],
)
def test_espera_sugerida(valor, esperado):
    assert espera_sugerida(valor) == esperado


# ---- 13/14: protocolo e tetos --------------------------------------------------------------------------------------


def test_pedaco_sse_que_nao_e_objeto_e_erro(llm):
    llm.responder(RespostaLLM(eventos_brutos=['["lista"]']))
    a = AdaptadorLocal(llm.url, modelo="kaike-qwen35-35b", servidor="openai")
    with pytest.raises(IAErro, match="não é um objeto JSON"):
        a.gerar_estruturado(_pedido())
    a.fechar()


def test_escolhas_e_campos_fora_do_formato_sao_ignorados(llm):
    eventos = [
        json.dumps({"model": 7, "choices": "x"}),
        json.dumps({"choices": [1, None, {"delta": "texto"}, {"delta": {"content": 5}}]}),
        json.dumps({"choices": [{"delta": {"content": '{"ok": true}'}, "finish_reason": "stop"}], "usage": [1]}),
    ]
    llm.responder(RespostaLLM(eventos_brutos=eventos))
    a = AdaptadorLocal(llm.url, modelo="kaike-qwen35-35b", servidor="openai")
    r = a.gerar_estruturado(_pedido())
    assert (r.texto, r.modelo, r.tokens_entrada) == ('{"ok": true}', "kaike-qwen35-35b", None)
    a.fechar()


def test_resposta_em_streaming_tem_teto_total(llm, monkeypatch):
    assert local.RESPOSTA_MAX == 4 * 1024 * 1024  # padrão: 4 MiB
    monkeypatch.setattr(local, "RESPOSTA_MAX", 4096)
    pedaco = json.dumps({"choices": [{"delta": {"content": "a" * 1000}}]})
    llm.responder(RespostaLLM(eventos_brutos=[pedaco] * 10))
    a = AdaptadorLocal(llm.url, modelo="kaike-qwen35-35b", servidor="openai")
    with pytest.raises(IAErro, match="passou de 4096 bytes"):
        a.gerar_estruturado(_pedido())
    a.fechar()


def test_v1_models_limitado_e_validado(llm, monkeypatch):
    a = AdaptadorLocal(llm.url, modelo="kaike-qwen35-35b", servidor="openai", saude_caminho="")
    llm.modelos_corpo = json.dumps({"data": [{"id": f"m{i}"} for i in range(9)]}).encode()
    s = a.saude()
    assert not s.ok and "9 modelo(s)" in s.motivo and "m4" in s.motivo and "m5" not in s.motivo and "+4" in s.motivo
    llm.modelos_corpo = b'["nao-e-objeto"]'
    assert a.saude() == Saude(False, "/v1/models fora do formato OpenAI")
    llm.modelos_corpo = b'{"data": "x"}'
    assert a.saude() == Saude(False, "/v1/models fora do formato OpenAI")
    monkeypatch.setattr(local, "MODELOS_MAX", 64)
    llm.modelos_corpo = json.dumps({"data": [{"id": "x" * 200}]}).encode()
    s = a.saude()
    assert not s.ok and "passou de 64 bytes" in s.motivo
    a.fechar()


# ---- 15/16: CORPO_EXTRA por lista de permitidos, também no chat -----------------------------------------------------


def test_corpo_extra_lista_de_permitidos_no_lote_e_no_chat(monkeypatch):
    permitido = {"chat_template_kwargs": {"enable_thinking": False}, "top_k": 20, "min_p": 0.0,
                 "repetition_penalty": 1.05, "presence_penalty": 0.0, "frequency_penalty": 0.0}  # fmt: skip
    assert set(permitido) == CAMPOS_CORPO_EXTRA
    assert ConfigLLM(corpo_extra=permitido).corpo_extra == permitido
    chat = servidor_ia.ConfigChatLLM(corpo_extra={"chat_template_kwargs": {"enable_thinking": False}})
    assert chat.corpo_extra == {"chat_template_kwargs": {"enable_thinking": False}}
    for campo in ("foo", "logit_bias", "extra_body", "metadata"):
        with pytest.raises(ValueError, match="só aceita"):
            ConfigLLM(corpo_extra={campo: 1})
        with pytest.raises(ValueError, match="só aceita"):
            servidor_ia.ConfigChatLLM(corpo_extra={campo: 1})
        with pytest.raises(ConfiguracaoInvalida, match="só aceita"):
            AdaptadorLocal("http://127.0.0.1:1", corpo_extra={campo: 1})
    with pytest.raises(ValueError, match="não pode trocar campos do pedido"):
        ConfigLLM(corpo_extra={"model": "outro"})


def test_chat_com_corpo_extra_sem_json_valido_nao_sobe_sem_vazar_valor(monkeypatch):
    monkeypatch.setenv("PAINEL_CHAT_LLM_CORPO_EXTRA", "{sk-teste-segredo")
    with pytest.raises(ConfiguracaoInvalida, match="CORPO_EXTRA") as erro:
        servidor_ia.carregar_config()
    assert "sk-teste-segredo" not in str(erro.value)


# ---- 1/8/11: configuração ------------------------------------------------------------------------------------------


def test_workers_nao_passa_de_simultaneas(monkeypatch):
    monkeypatch.setenv("PAINEL_LLM_WORKERS", "5")
    monkeypatch.setenv("PAINEL_LLM_SIMULTANEAS", "4")
    with pytest.raises(ConfiguracaoInvalida, match="WORKERS"):
        carregar_config_llm()
    monkeypatch.setenv("PAINEL_LLM_SIMULTANEAS", "5")
    assert carregar_config_llm().workers == 5


def test_modo_arquivo_tambem_tem_teto_de_simultaneas_e_url_sem_v1():
    cfg = ConfigLLM(url="http://llm:8080/v1/", modelo_arquivo="/modelos/q.gguf", modelo_sha256=SHA, simultaneas=2)
    a = fabrica.criar_adaptador(cfg, "producao")
    assert (a.url, a.simultaneas, a.servidor, a.revisao) == ("http://llm:8080", 2, "llama", None)
    assert a._vagas is not None
    a.fechar()


@pytest.mark.parametrize("ambiente", ["homologacao", "producao"])
def test_modo_servidor_fora_de_dev_demo_exige_https_e_chave(ambiente):
    base = {"modelo": "kaike-qwen35-35b", "revisao": REVISAO}
    with pytest.raises(ConfiguracaoInvalida, match="exige PAINEL_LLM_CHAVE"):
        fabrica.criar_adaptador(ConfigLLM(url="https://10.11.66.250/v1", **base), ambiente)
    with pytest.raises(ConfiguracaoInvalida, match="exige PAINEL_LLM_CHAVE"):
        fabrica.criar_adaptador(ConfigLLM(url="http://10.11.66.250/v1", **base), ambiente)
    with pytest.raises(ConfiguracaoInvalida, match="https"):
        fabrica.criar_adaptador(
            ConfigLLM(url="http://10.11.66.250/v1", chave=SecretStr("sk-teste-1"), **base), ambiente
        )
    fabrica.criar_adaptador(ConfigLLM(url="https://10.11.66.250/v1", chave=SecretStr("sk-teste-1"), **base),
                            ambiente).fechar()  # fmt: skip
    for dev in ("dev", "demo"):  # dev/demo: http e sem chave continuam aceitos
        fabrica.criar_adaptador(ConfigLLM(url="http://10.11.66.250/v1", **base), dev).fechar()
    # modo arquivo: sem mudança (llama-server local sem chave)
    fabrica.criar_adaptador(
        ConfigLLM(url="http://llm:8080", modelo_arquivo="/m/q.gguf", modelo_sha256=SHA), ambiente
    ).fechar()


# ---- 6/7: sonda ---------------------------------------------------------------------------------------------------


class _Falso:
    def __init__(self, nome: str, texto: str = "") -> None:
        self.nome, self.url, self.modelo, self.revisao, self.modelo_sha256 = nome, "https://h:1", "m", "r", None
        self.texto = texto
        self.pedidos: list[PedidoEstruturado] = []

    def saude(self) -> Saude:
        return Saude(True)

    def gerar_estruturado(self, p: PedidoEstruturado) -> RespostaBruta:
        self.pedidos.append(p)
        return RespostaBruta(self.texto, "m", None, None, None, 1)

    def fechar(self) -> None:
        pass


def test_sonda_resposta_vazia_separada_de_drop_params():
    a = _Falso("local", "  ")
    r = sonda.saida_estruturada(a)
    assert not r.ok and r.motivo == sonda.VAZIA and "drop_params" not in r.motivo
    assert a.pedidos[0].max_tokens == 256
    a.texto = "Olá!"
    assert "não é JSON" in sonda.saida_estruturada(a).motivo
    a.texto = '{"verificacao_painel": "ok-7f3a", "numero": 7}'
    assert sonda.saida_estruturada(a).ok


@pytest.fixture
def logs_restaurados():
    """`cli.main` reconfigura o log raiz; devolve o anterior ao sair."""
    import logging

    raiz = logging.getLogger()
    handlers, nivel = list(raiz.handlers), raiz.level
    yield
    for h in list(raiz.handlers):
        raiz.removeHandler(h)
    for h in handlers:
        raiz.addHandler(h)
    raiz.setLevel(nivel)


def test_verificar_nao_sonda_o_adaptador_externo(monkeypatch, capsys, logs_restaurados):
    from painel import cli

    externo = _Falso("externo", '{"verificacao_painel": "ok-7f3a", "numero": 7}')
    monkeypatch.setenv("PAINEL_AMBIENTE", "dev")
    monkeypatch.setenv("PAINEL_EMBED_ADAPTADOR", "nenhum")
    monkeypatch.setattr(fabrica, "criar_adaptador", lambda cfg, ambiente: externo)
    assert cli.main(["ia", "verificar"]) == 0
    saida = capsys.readouterr().out
    assert "LLM do lote (externo)" in saida and "Saída estruturada" not in saida and externo.pedidos == []


# ---- 10: execução síncrona do diagnóstico --------------------------------------------------------------------------


def test_executar_ate_concluir_aborta_com_gateway_ocupado(monkeypatch):
    from painel.diagnostico import servico as dservico

    def ocupado(ctx, pedido_id, tentativa):
        raise fila.Adiar("indisponivel", "local: serviço de LLM ocupado (HTTP 429)", segundos=17)

    monkeypatch.setattr(dservico, "gerar", ocupado)
    with pytest.raises(fila.Adiar):
        dservico.executar_ate_concluir(types.SimpleNamespace(), None, "pedido", max_tentativas=3)
