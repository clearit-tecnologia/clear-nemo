import json
import logging
import os

import pytest
from pydantic import SecretStr

from painel.nucleo import logs
from painel.nucleo.config import ConfiguracaoInvalida
from painel.nucleo.ia import fabrica
from painel.nucleo.ia.adaptadores.externo import AdaptadorExterno
from painel.nucleo.ia.adaptadores.fixo import AdaptadorFixo
from painel.nucleo.ia.adaptadores.local import AdaptadorLocal
from painel.nucleo.ia.configuracao import ConfigLLM, carregar_config_llm, carregar_tarefas
from painel.nucleo.ia.tipos import PedidoEstruturado

SHA = "a" * 64
TAREFAS = {
    "versao_formato": 1,
    "tarefas": {
        "teste": {
            "prompt": {"nome": "teste", "versao": 1},
            "schema": {"nome": "teste", "versao": 1},
            "max_tokens_saida": 200,
            "timeout_s": 30,
            "complementares_llm": False,
        }
    },
}


def test_tarefas_de_dicionario_e_de_arquivo(tmp_path):
    cfg = carregar_tarefas(tmp_path / "nao-existe.yaml", TAREFAS)
    t = cfg.tarefa("teste")
    assert (t.prompt.nome, t.schema_.versao, t.max_tokens_saida, t.max_tentativas) == ("teste", 1, 200, 3)
    assert cfg.nova_tentativa_temperatura == 0.3
    arquivo = tmp_path / "ia.yaml"
    arquivo.write_text(json.dumps(TAREFAS | {"nova_tentativa_temperatura": 0.5}), encoding="utf-8")
    assert carregar_tarefas(arquivo, None).nova_tentativa_temperatura == 0.5
    with pytest.raises(ConfiguracaoInvalida, match="não está configurada"):
        cfg.tarefa("outra")
    with pytest.raises(ConfiguracaoInvalida, match="ausente"):
        carregar_tarefas(tmp_path / "nao-existe.yaml", None)
    with pytest.raises(ConfiguracaoInvalida, match="inválida"):
        carregar_tarefas(None, {"tarefas": {"x": {"prompt": {"nome": "X", "versao": 0}}}})


def test_externo_nao_liga_com_a_config_padrao():
    cfg = carregar_config_llm()
    assert cfg.adaptador == "local" and not cfg.externo_habilitado and not cfg.externo_retencao_zero
    with pytest.raises(ConfiguracaoInvalida, match="desligado"):
        fabrica.criar_adaptador(cfg.model_copy(update={"adaptador": "externo"}), "dev")


def test_externo_habilitado_exige_retencao_zero_e_chave(monkeypatch):
    monkeypatch.setenv("PAINEL_LLM_ADAPTADOR", "externo")
    monkeypatch.setenv("PAINEL_LLM_EXTERNO_HABILITADO", "true")
    monkeypatch.setenv("PAINEL_LLM_EXTERNO_URL", "https://api.exemplo.invalid")
    monkeypatch.setenv("PAINEL_LLM_EXTERNO_MODELO", "modelo-x")
    with pytest.raises(ConfiguracaoInvalida, match=r"RETENCAO_ZERO.*CHAVE"):
        fabrica.criar_adaptador(ConfigLLM(), "dev")
    monkeypatch.setenv("PAINEL_LLM_EXTERNO_RETENCAO_ZERO", "true")
    with pytest.raises(ConfiguracaoInvalida, match="CHAVE"):
        fabrica.criar_adaptador(ConfigLLM(), "dev")
    # habilitado e incompleto derruba a subida mesmo com o adaptador local escolhido
    monkeypatch.setenv("PAINEL_LLM_ADAPTADOR", "local")
    with pytest.raises(ConfiguracaoInvalida, match="externo habilitado"):
        fabrica.criar_adaptador(ConfigLLM(), "dev")


def test_externo_completo_mascara_a_chave_nos_logs(monkeypatch, caplog):
    chave = "sk-teste-chave-secreta-123"
    monkeypatch.setenv("PAINEL_LLM_ADAPTADOR", "externo")
    monkeypatch.setenv("PAINEL_LLM_EXTERNO_HABILITADO", "true")
    monkeypatch.setenv("PAINEL_LLM_EXTERNO_RETENCAO_ZERO", "true")
    monkeypatch.setenv("PAINEL_LLM_EXTERNO_URL", "https://api.exemplo.invalid")
    monkeypatch.setenv("PAINEL_LLM_EXTERNO_MODELO", "modelo-x")
    monkeypatch.setenv("PAINEL_LLM_EXTERNO_CHAVE", chave)
    cfg = carregar_config_llm()
    assert chave not in repr(cfg)
    adaptador = fabrica.criar_adaptador(cfg, "producao")
    assert isinstance(adaptador, AdaptadorExterno) and adaptador.nome == "externo"
    assert logs.higienizar(f"Authorization: Bearer {chave}") == "Authorization: Bearer ***"
    registro = logging.makeLogRecord({"msg": "falhou com %s", "args": (chave,)})
    assert chave not in logs.FormatadorJson().format(registro)


def test_externo_exige_https():
    with pytest.raises(ConfiguracaoInvalida, match="https"):
        AdaptadorExterno("http://api.exemplo.invalid", chave=SecretStr("sk-abc-123"), modelo="m")


def test_fixo_recusado_em_producao(tmp_path):
    cfg = ConfigLLM(adaptador="fixo", fixo_dir=tmp_path)
    with pytest.raises(ConfiguracaoInvalida, match="produção"):
        fabrica.criar_adaptador(cfg, "producao")
    with pytest.raises(ConfiguracaoInvalida, match="produção"):
        AdaptadorFixo(ambiente="producao", respostas=["{}"])
    assert isinstance(fabrica.criar_adaptador(cfg, "dev"), AdaptadorFixo)


def test_local_exige_url_e_modelo():
    with pytest.raises(ConfiguracaoInvalida, match=r"PAINEL_LLM_URL.*MODELO_ARQUIVO.*MODELO_SHA256"):
        fabrica.criar_adaptador(ConfigLLM(), "dev")
    cfg = ConfigLLM(url="http://llm:8080", modelo_arquivo="/modelos/qwen3-8b-q4_k_m.gguf", modelo_sha256=SHA)
    adaptador = fabrica.criar_adaptador(cfg, "producao")
    assert isinstance(adaptador, AdaptadorLocal)
    assert (adaptador.modelo, adaptador.modelo_sha256) == ("qwen3-8b-q4_k_m.gguf", SHA)
    with pytest.raises(ConfiguracaoInvalida, match="http"):
        fabrica.criar_adaptador(cfg.model_copy(update={"url": "llm:8080"}), "dev")


# ---- modo servidor do lote: gateway LiteLLM do GX10 (decisão de 20/12/2026) ---------------------------------------

REVISAO = "9d1823d2dee688a6b25e77009dc727688c44936e"
CA_SISTEMA = "/etc/ssl/certs/ca-certificates.crt"


def _gateway(monkeypatch, **extra):
    monkeypatch.setenv("PAINEL_LLM_URL", "https://10.11.66.250/v1")
    monkeypatch.setenv("PAINEL_LLM_MODELO", "kaike-qwen35-35b")
    monkeypatch.setenv("PAINEL_LLM_REVISAO", REVISAO)
    for nome, valor in extra.items():
        monkeypatch.setenv(f"PAINEL_LLM_{nome.upper()}", valor)


def test_modo_servidor_sem_arquivo_nem_sha(monkeypatch):
    chave = "sk-teste-lote-987"
    _gateway(monkeypatch, chave=chave, corpo_extra='{"chat_template_kwargs": {"enable_thinking": false}}')
    cfg = carregar_config_llm()
    assert cfg.modo_servidor and chave not in repr(cfg) and chave not in str(cfg)
    a = fabrica.criar_adaptador(cfg, "producao")
    assert isinstance(a, AdaptadorLocal) and a.servidor == "openai" and not a.detalhar_erros
    assert (a.url, a.modelo, a.modelo_sha256, a.revisao) == ("https://10.11.66.250", "kaike-qwen35-35b", None, REVISAO)
    assert (a.saude_caminho, a.conexao_s, a.simultaneas, a.variavel_ca) == ("", 5.0, 4, "PAINEL_LLM_CA_ARQUIVO")
    assert a._cliente.headers["Authorization"] == f"Bearer {chave}"
    corpo = a._corpo_estruturado(PedidoEstruturado("t", [], {}, 10, 5.0))
    assert corpo["chat_template_kwargs"] == {"enable_thinking": False} and "cache_prompt" not in corpo
    assert logs.higienizar(f"falhou com {chave}") == "falhou com ***"  # chave no filtro de log
    a.fechar()


def test_chave_do_lote_e_propria_sem_recorrer_a_do_chat(monkeypatch):
    _gateway(monkeypatch)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-teste-geral")
    monkeypatch.setenv("PAINEL_CHAT_LLM_CHAVE", "sk-teste-chat")
    cfg = carregar_config_llm()
    assert cfg.chave is None and not cfg.tem_chave
    with pytest.raises(ConfiguracaoInvalida, match="exige PAINEL_LLM_CHAVE"):  # nem a do chat, nem a geral
        fabrica.criar_adaptador(cfg, "producao")
    a = fabrica.criar_adaptador(cfg, "dev")
    assert "Authorization" not in a._cliente.headers
    a.fechar()
    monkeypatch.setenv("PAINEL_LLM_CHAVE", "sk-teste-lote")
    a = fabrica.criar_adaptador(carregar_config_llm(), "producao")
    assert a._cliente.headers["Authorization"] == "Bearer sk-teste-lote"
    a.fechar()


def test_modo_servidor_exige_modelo_e_revisao_e_nao_mistura_com_arquivo(monkeypatch):
    monkeypatch.setenv("PAINEL_LLM_URL", "https://10.11.66.250/v1")
    monkeypatch.setenv("PAINEL_LLM_REVISAO", REVISAO)
    with pytest.raises(ConfiguracaoInvalida, match=r"sem: PAINEL_LLM_MODELO;"):
        fabrica.criar_adaptador(carregar_config_llm(), "dev")
    _gateway(monkeypatch, modelo_sha256=SHA)
    with pytest.raises(ConfiguracaoInvalida, match=r"MODELO_SHA256 \(arquivo\) ao mesmo tempo"):
        fabrica.criar_adaptador(carregar_config_llm(), "dev")


def test_https_obrigatorio_com_chave(monkeypatch):
    _gateway(monkeypatch, chave="sk-teste-x")
    monkeypatch.setenv("PAINEL_LLM_URL", "http://10.11.66.250/v1")
    with pytest.raises(ConfiguracaoInvalida, match="PAINEL_LLM_URL precisa ser https://"):
        fabrica.criar_adaptador(carregar_config_llm(), "producao")
    monkeypatch.setenv("PAINEL_LLM_URL", "http://127.0.0.1:8080/v1")  # localhost (testes) aceita http
    fabrica.criar_adaptador(carregar_config_llm(), "dev").fechar()
    monkeypatch.delenv("PAINEL_LLM_CHAVE")
    monkeypatch.setenv("PAINEL_LLM_URL", "http://10.11.66.250/v1")  # sem chave: http aceito, como no chatbot
    fabrica.criar_adaptador(carregar_config_llm(), "dev").fechar()


def test_ca_do_lote(monkeypatch, tmp_path):
    _gateway(monkeypatch, chave="sk-teste-ca", ca_arquivo=str(tmp_path / "nao-existe.pem"))
    with pytest.raises(ConfiguracaoInvalida, match="PAINEL_LLM_CA_ARQUIVO: arquivo de CA inexistente"):
        fabrica.criar_adaptador(carregar_config_llm(), "producao")
    falsa = tmp_path / "falsa.pem"
    falsa.write_text("não é PEM", encoding="utf-8")
    monkeypatch.setenv("PAINEL_LLM_CA_ARQUIVO", str(falsa))
    with pytest.raises(ConfiguracaoInvalida, match="não é uma CA válida"):
        fabrica.criar_adaptador(carregar_config_llm(), "producao")
    monkeypatch.setenv("PAINEL_LLM_URL", "http://10.11.66.250/v1")
    monkeypatch.delenv("PAINEL_LLM_CHAVE")
    with pytest.raises(ConfiguracaoInvalida, match="CA_ARQUIVO só vale com PAINEL_LLM_URL https"):
        fabrica.criar_adaptador(carregar_config_llm(), "dev")
    if os.path.isfile(CA_SISTEMA):
        monkeypatch.setenv("PAINEL_LLM_URL", "https://10.11.66.250/v1")
        monkeypatch.setenv("PAINEL_LLM_CA_ARQUIVO", CA_SISTEMA)
        monkeypatch.setenv("PAINEL_LLM_CHAVE", "sk-teste-ca")
        fabrica.criar_adaptador(carregar_config_llm(), "producao").fechar()


@pytest.mark.parametrize("campo", ["model", "response_format", "max_tokens", "priority", "messages"])
def test_corpo_extra_do_lote_nao_troca_campo_reservado(monkeypatch, campo):
    chave = "sk-teste-nao-vaza-123"
    _gateway(monkeypatch, chave=chave, corpo_extra=json.dumps({campo: 1}))
    with pytest.raises(ConfiguracaoInvalida, match="PAINEL_LLM_CORPO_EXTRA") as erro:
        carregar_config_llm()
    assert campo in str(erro.value) and chave not in str(erro.value)


def test_corpo_extra_do_lote_json_invalido_e_limites(monkeypatch):
    _gateway(monkeypatch, corpo_extra="{nao-json")
    with pytest.raises(ConfiguracaoInvalida, match="CORPO_EXTRA"):
        carregar_config_llm()
    _gateway(monkeypatch, corpo_extra="{}", simultaneas="0")
    with pytest.raises(ConfiguracaoInvalida, match="PAINEL_LLM_SIMULTANEAS"):
        carregar_config_llm()
    _gateway(monkeypatch, simultaneas="4", workers="4", conexao_s="7")
    cfg = carregar_config_llm()
    assert (cfg.simultaneas, cfg.workers, cfg.conexao_s) == (4, 4, 7.0)
    assert ConfigLLM().workers == 4


def test_padroes_do_lote_preservam_o_modo_arquivo():
    cfg = ConfigLLM()
    assert (cfg.workers, cfg.simultaneas, cfg.servidor, cfg.saude_caminho, cfg.chave) == (1, 4, None, None, None)
    a = fabrica.criar_adaptador(
        ConfigLLM(url="http://llm:8080/v1", modelo_arquivo="/modelos/q.gguf", modelo_sha256=SHA), "producao"
    )
    esperado = ("http://llm:8080", "llama", "/health", None, True)
    assert (a.url, a.servidor, a.saude_caminho, a.revisao, a.detalhar_erros) == esperado
    a.fechar()
