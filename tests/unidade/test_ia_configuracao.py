import json
import logging

import pytest
from pydantic import SecretStr

from painel.nucleo import logs
from painel.nucleo.config import ConfiguracaoInvalida
from painel.nucleo.ia import fabrica
from painel.nucleo.ia.adaptadores.externo import AdaptadorExterno
from painel.nucleo.ia.adaptadores.fixo import AdaptadorFixo
from painel.nucleo.ia.adaptadores.local import AdaptadorLocal
from painel.nucleo.ia.configuracao import ConfigLLM, carregar_config_llm, carregar_tarefas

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


@pytest.fixture(autouse=True)
def _sem_env(monkeypatch):
    import os

    for nome in list(os.environ):
        if nome.startswith("PAINEL_LLM_"):
            monkeypatch.delenv(nome)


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
