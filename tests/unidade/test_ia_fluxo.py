"""Núcleo de IA, acréscimos da 007: `FluxoBruto` (cancelamento de outra thread), filtro de raciocínio, `fixo` em
streaming, configuração do servidor real (chave, CA, corpo extra, `/v1`) e escolha do adaptador do chatbot."""

from __future__ import annotations

import threading
import time

import pytest
from pydantic import SecretStr, ValidationError

from painel.chatbot import atendimento, embeddings, resposta, servidor_ia
from painel.chatbot.servidor_ia import ConfigChatLLM
from painel.nucleo.config import ConfiguracaoInvalida
from painel.nucleo.ia import fabrica
from painel.nucleo.ia.adaptadores.fixo import AdaptadorFixo
from painel.nucleo.ia.adaptadores.local import AdaptadorLocal, filtrar_raciocinio, sem_raciocinio
from painel.nucleo.ia.configuracao import ConfigLLM, contexto_tls
from painel.nucleo.ia.tipos import FluxoBruto, IACancelada, Mensagem, PedidoEstruturado


def _pedido() -> PedidoEstruturado:
    return PedidoEstruturado("chat_resposta", [Mensagem("user", "x")], {"type": "object"}, 100, 5.0)


def test_fluxo_bruto_fechar_de_outra_thread_interrompe_e_chama_o_interruptor():
    liberar = threading.Event()
    cortes: list[str] = []

    def gerar(fluxo: FluxoBruto):
        fluxo.ao_fechar(lambda: (cortes.append("socket"), liberar.set()))
        yield "a"
        liberar.wait(5)  # "recv" bloqueado até o corte
        raise OSError("conexão cortada")  # o transporte acorda com erro

    fluxo = FluxoBruto(gerar)
    it = iter(fluxo)
    assert next(it) == "a"
    threading.Thread(target=fluxo.fechar).start()
    with pytest.raises(IACancelada):
        next(it)
    assert cortes == ["socket"] and fluxo.fechado
    fluxo.fechar()  # idempotente
    depois: list[str] = []
    fluxo.ao_fechar(lambda: depois.append("já fechado"))  # registrado depois: chamado na hora
    assert depois == ["já fechado"]


def test_fluxo_bruto_fechado_antes_de_comecar():
    fluxo = FluxoBruto(lambda f: iter(["nunca"]))
    fluxo.fechar()
    with pytest.raises(IACancelada):
        list(fluxo)


def test_fixo_em_streaming_fatia_com_atraso_e_cancela_no_atraso():
    texto = '{"tipo": "resposta", "frases": []}'
    fixo = AdaptadorFixo(ambiente="dev", respostas=[texto])
    fluxo = fixo.gerar_estruturado_stream(_pedido())
    partes = list(fluxo)
    assert len(partes) >= 2 and "".join(partes) == texto and fluxo.resposta.texto == texto

    lento = AdaptadorFixo(ambiente="dev", respostas=[texto], atraso_ms=2000)
    fluxo = lento.gerar_estruturado_stream(_pedido())
    threading.Timer(0.05, fluxo.fechar).start()
    t0 = time.monotonic()
    with pytest.raises(IACancelada):
        list(fluxo)
    assert time.monotonic() - t0 < 1.0  # o atraso é interrompido


def test_raciocinio_antes_do_json_e_descartado():
    assert sem_raciocinio('<think>\nhmm {"x": 1}\n</think>\n{"tipo": "sem_base"}') == '{"tipo": "sem_base"}'
    assert sem_raciocinio('{"tipo": "<think>"}') == '{"tipo": "<think>"}'
    pedacos = ["<th", "ink>pens", "ando</thi", "nk>\n{", '"a": 1}']
    assert "".join(filtrar_raciocinio(pedacos)) == '{"a": 1}'
    assert "".join(filtrar_raciocinio(["{", '"a": "<think>"}'])) == '{"a": "<think>"}'
    assert "".join(filtrar_raciocinio(["<think>sem", " fim"])) == ""  # raciocínio que nunca fechou: nada


def test_config_do_chat_chave_alternativa_corpo_extra_e_campos_reservados(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-virtual-123")
    monkeypatch.setenv("PAINEL_CHAT_LLM_CORPO_EXTRA", '{"chat_template_kwargs": {"enable_thinking": false}}')
    cfg = ConfigChatLLM()
    assert cfg.chave.get_secret_value() == "sk-virtual-123" and "sk-virtual" not in repr(cfg)
    assert cfg.corpo_extra == {"chat_template_kwargs": {"enable_thinking": False}}
    monkeypatch.setenv("PAINEL_CHAT_LLM_CHAVE", "sk-propria")
    assert ConfigChatLLM().chave.get_secret_value() == "sk-propria"  # a do chatbot vale mais
    for reservado in ('{"temperature": 1.5}', '{"priority": -10}'):
        monkeypatch.setenv("PAINEL_CHAT_LLM_CORPO_EXTRA", reservado)
        with pytest.raises(ValidationError, match="não pode trocar"):
            ConfigChatLLM()
    monkeypatch.setenv("PAINEL_CHAT_LLM_CORPO_EXTRA", "[1]")
    with pytest.raises(ConfiguracaoInvalida, match="CORPO_EXTRA"):
        servidor_ia.carregar_config()


def test_adaptador_recusa_corpo_extra_com_campo_reservado():
    with pytest.raises(ConfiguracaoInvalida, match="priority"):
        AdaptadorLocal("http://127.0.0.1:1", corpo_extra={"priority": 1})


def test_lote_continua_lendo_painel_llm_como_antes(monkeypatch):
    """A 002/004/005 não leem nada do chatbot nem a OPENAI_API_KEY; sem MODELO/REVISAO, exigem arquivo + SHA-256 como
    antes. Desde 20/12/2026, `PAINEL_LLM_MODELO` liga o modo servidor (gateway), que exige `PAINEL_LLM_REVISAO`."""
    monkeypatch.setenv("OPENAI_API_KEY", "sk-do-chat")
    monkeypatch.setenv("PAINEL_CHAT_LLM_URL", "https://dgx/v1")
    monkeypatch.setenv("PAINEL_CHAT_LLM_MODELO", "kaike-qwen3-8b")
    monkeypatch.setenv("PAINEL_CHAT_LLM_CHAVE", "sk-teste-chat-2")
    monkeypatch.setenv("PAINEL_LLM_URL", "http://llm:8080")
    cfg = ConfigLLM()
    assert cfg.chave is None and cfg.modelo is None and not cfg.modo_servidor
    with pytest.raises(ConfiguracaoInvalida, match=r"MODELO_ARQUIVO, PAINEL_LLM_MODELO_SHA256"):
        fabrica.criar_adaptador(cfg, "dev")
    monkeypatch.setenv("PAINEL_LLM_MODELO", "kaike-qwen3-8b")
    with pytest.raises(ConfiguracaoInvalida, match=r"sem: PAINEL_LLM_REVISAO"):
        fabrica.criar_adaptador(ConfigLLM(), "dev")
    monkeypatch.delenv("PAINEL_LLM_MODELO")
    monkeypatch.setenv("PAINEL_LLM_MODELO_ARQUIVO", "/modelos/qwen3.gguf")
    monkeypatch.setenv("PAINEL_LLM_MODELO_SHA256", "a" * 64)
    a = fabrica.criar_adaptador(ConfigLLM(), "dev")
    assert "Authorization" not in a._cliente.headers and a._corpo_estruturado(_pedido())["cache_prompt"] is True
    assert a.detalhar_erros  # erro HTTP com trecho do corpo, como antes
    a.fechar()


def test_servidor_do_chat_modelo_servido_url_v1_chave_e_openai():
    cfg = ConfigChatLLM(adaptador="local", url="https://10.0.0.1/v1/", modelo="kaike-qwen3-8b", revisao="r1",
                        chave=SecretStr("sk-x"),
                        corpo_extra={"chat_template_kwargs": {"enable_thinking": False}})  # fmt: skip
    a, _ = servidor_ia.criar_adaptador("producao", cfg)
    assert isinstance(a, AdaptadorLocal) and a.servidor == "openai" and not a.detalhar_erros
    assert (a.url, a.modelo, a.modelo_sha256, a.revisao) == ("https://10.0.0.1", "kaike-qwen3-8b", None, "r1")
    corpo = a._corpo_estruturado(_pedido())
    assert "cache_prompt" not in corpo and corpo["chat_template_kwargs"] == {"enable_thinking": False}
    assert "priority" not in corpo and "top_p" not in corpo
    assert a._cliente.headers["Authorization"] == "Bearer sk-x"
    a.fechar()
    with pytest.raises(ConfiguracaoInvalida, match="PAINEL_CHAT_LLM_URL, PAINEL_CHAT_LLM_MODELO"):
        servidor_ia.criar_adaptador("producao", ConfigChatLLM())


def test_https_obrigatorio_com_chave_exceto_localhost():
    chave = SecretStr("sk-x")
    with pytest.raises(ConfiguracaoInvalida, match=r"https:// quando há chave"):
        servidor_ia.criar_adaptador("producao", ConfigChatLLM(adaptador="local", url="http://10.0.0.1/v1",
                                                               modelo="m", chave=chave))  # fmt: skip
    for local in ("http://127.0.0.1:8080", "http://localhost:8080"):
        a, _ = servidor_ia.criar_adaptador("producao", ConfigChatLLM(adaptador="local", url=local, modelo="m",
                                                                      chave=chave))  # fmt: skip
        a.fechar()
    a, _ = servidor_ia.criar_adaptador("producao", ConfigChatLLM(adaptador="local", url="http://h:1", modelo="m"))
    a.fechar()  # sem chave, http é aceito


def test_ca_arquivo_inexistente_invalido_ou_sem_https_nao_sobe(tmp_path):
    def criar(**kw):
        return servidor_ia.criar_adaptador("dev", ConfigChatLLM(adaptador="local", modelo="m", **kw))

    with pytest.raises(ConfiguracaoInvalida, match="PAINEL_CHAT_LLM_CA_ARQUIVO: arquivo de CA inexistente"):
        criar(url="https://x", ca_arquivo=tmp_path / "nao.crt")
    lixo = tmp_path / "lixo.crt"
    lixo.write_text("não é PEM", encoding="utf-8")
    with pytest.raises(ConfiguracaoInvalida, match="não é uma CA válida"):
        contexto_tls(lixo, "PAINEL_CHAT_LLM_CA_ARQUIVO")
    with pytest.raises(ConfiguracaoInvalida, match="só vale com"):
        criar(url="http://x", ca_arquivo=lixo)
    assert contexto_tls(None, "X") is None  # sem arquivo: verificação padrão do sistema (nunca desligada)


def test_adaptador_do_chat_por_ambiente():
    assert servidor_ia.criar_adaptador("demo", ConfigChatLLM())[0] is None  # sem variável: gerador extrativo
    with pytest.raises(ConfiguracaoInvalida, match="PAINEL_CHAT_LLM_URL"):
        servidor_ia.criar_adaptador("producao", ConfigChatLLM())  # padrão `local` sem servidor: não sobe
    for ambiente in ("homologacao", "producao"):
        with pytest.raises(ConfiguracaoInvalida, match="só para dev/demo"):
            servidor_ia.criar_adaptador(ambiente, ConfigChatLLM(adaptador="fixo"))
    assert atendimento.criar_adaptador_chat("dev", ConfigChatLLM(adaptador="fixo"))[0] is None
    a, _ = servidor_ia.criar_adaptador("homologacao", ConfigChatLLM(adaptador="local", url="http://h:1", modelo="m"))
    assert isinstance(a, AdaptadorLocal)  # criado sem contatar o servidor (porta inexistente)
    a.fechar()


def test_descrever_url_so_esquema_host_e_porta():
    assert servidor_ia.descrever_url("https://usuario:senha@10.11.66.250:8443/v1?k=1") == "https://10.11.66.250:8443"
    assert servidor_ia.descrever_url("https://dgx/v1") == "https://dgx"
    assert servidor_ia.descrever_url(None) == "não configurado"


def test_embeddings_por_ambiente(monkeypatch, caplog):
    assert isinstance(embeddings.carregar(ambiente="demo"), embeddings.EmbedderFixo)
    with pytest.raises(ConfiguracaoInvalida, match="só para dev/demo"):
        embeddings.carregar(ambiente="producao")
    with caplog.at_level("WARNING"):
        assert embeddings.carregar("nenhum", ambiente="producao") is None  # PRESUMIDO(ti-d007-embed-pendente)
    assert "busca só textual" in caplog.text
    with pytest.raises(ConfiguracaoInvalida, match="PAINEL_EMBED_URL, PAINEL_EMBED_MODELO"):
        embeddings.carregar("local", ambiente="producao")
    monkeypatch.setenv("PAINEL_EMBED_URL", "https://h/v1")
    monkeypatch.setenv("PAINEL_EMBED_MODELO", "kaike-qwen3-embed-0.6b")
    monkeypatch.setenv("PAINEL_EMBED_DIMENSAO", "768")
    with pytest.raises(ConfiguracaoInvalida, match=r"difere da coluna vector\(1024\)"):
        embeddings.carregar("local", ambiente="producao")
    monkeypatch.setenv("PAINEL_EMBED_DIMENSAO", "1024")
    monkeypatch.setenv("PAINEL_EMBED_CA_ARQUIVO", "/nao/existe.crt")
    with pytest.raises(ConfiguracaoInvalida, match="PAINEL_EMBED_CA_ARQUIVO"):
        embeddings.carregar("local", ambiente="producao")
    monkeypatch.delenv("PAINEL_EMBED_CA_ARQUIVO")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-embed")
    # OPENAI_API_KEY só vale no mesmo host do chat; em outro host exige PAINEL_EMBED_CHAVE
    monkeypatch.setenv("PAINEL_CHAT_LLM_URL", "https://outro-host/v1")
    with pytest.raises(ConfiguracaoInvalida, match="informe PAINEL_EMBED_CHAVE"):
        embeddings.carregar("local", ambiente="producao")
    monkeypatch.setenv("PAINEL_CHAT_LLM_URL", "https://h/v1")
    e = embeddings.carregar("local", ambiente="producao")
    assert isinstance(e, embeddings.EmbedderLocal) and e.url == "https://h"
    assert e._cliente.headers["Authorization"] == "Bearer sk-embed"
    monkeypatch.setenv("PAINEL_EMBED_REVISAO", "r2")
    assert embeddings.carregar("local", ambiente="producao").modelo_sha256 != e.modelo_sha256  # geração nova


def test_embeddings_com_chave_exigem_https(monkeypatch):
    monkeypatch.setenv("PAINEL_EMBED_URL", "http://10.0.0.2/v1")
    monkeypatch.setenv("PAINEL_EMBED_MODELO", "m")
    monkeypatch.setenv("PAINEL_EMBED_CHAVE", "sk-e")
    with pytest.raises(ConfiguracaoInvalida, match="PAINEL_EMBED_URL precisa ser https://"):
        embeddings.carregar("local", ambiente="producao")
    monkeypatch.setenv("PAINEL_EMBED_URL", "https://10.0.0.2/v1")
    e = embeddings.carregar("local", ambiente="producao")
    assert e._cliente.headers["Authorization"] == "Bearer sk-e"
    e.fechar()
    monkeypatch.delenv("PAINEL_EMBED_CHAVE")
    monkeypatch.setenv("PAINEL_EMBED_URL", "http://10.0.0.2/v1")
    e = embeddings.carregar("local", ambiente="producao")  # sem chave nenhuma: http aceito
    assert "Authorization" not in e._cliente.headers
    e.fechar()


def test_nonce_do_prompt_nunca_parece_documento():
    """10 mil nonces: nenhum seria acusado nem mascarado pela guarda de CPF/CNPJ (inclusive alfanumérico)."""
    from painel.nucleo.ia.privacidade import GuardaPrivacidade

    g = GuardaPrivacidade()
    nonces = [resposta.novo_nonce() for _ in range(10_000)]
    assert len(set(nonces)) == 10_000
    texto = "\n".join(f'<trecho n="1" nonce="{n}">' for n in nonces)
    assert g.encontrar(texto) == []
    assert g.mascarar_norma(texto).texto == texto
