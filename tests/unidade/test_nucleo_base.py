import json
import logging
from datetime import UTC, datetime, timedelta

import pytest

from painel.nucleo import config, logs, tempo


def _limpar_env(monkeypatch):
    for nome in ("PAINEL_AMBIENTE", "PAINEL_BANCO_URL", "PAINEL_ARQUIVOS_DIR", "PAINEL_CONTATO_UA"):
        monkeypatch.delenv(nome, raising=False)


def test_variavel_ausente_impede_subida(monkeypatch, tmp_path):
    _limpar_env(monkeypatch)
    monkeypatch.setenv("PAINEL_AMBIENTE", "dev")
    monkeypatch.setenv("PAINEL_BANCO_URL", "postgresql://x")
    monkeypatch.setenv("PAINEL_ARQUIVOS_DIR", str(tmp_path))
    with pytest.raises(config.ConfiguracaoInvalida, match="PAINEL_CONTATO_UA"):
        config.carregar()


def test_configuracao_completa(monkeypatch, tmp_path):
    _limpar_env(monkeypatch)
    monkeypatch.setenv("PAINEL_AMBIENTE", "homologacao")
    monkeypatch.setenv("PAINEL_BANCO_URL", "postgresql://u:senha-banco-xyz@h/db")
    monkeypatch.setenv("PAINEL_ARQUIVOS_DIR", str(tmp_path))
    monkeypatch.setenv("PAINEL_CONTATO_UA", "contato@exemplo.com.br")
    cfg = config.carregar()
    assert cfg.ambiente == "homologacao"
    assert "senha-banco-xyz" not in repr(cfg)


def test_conversao_para_sao_paulo():
    meia_noite_utc = datetime(2026, 11, 25, 0, 30, tzinfo=UTC)
    assert tempo.formatar(meia_noite_utc) == "24/11/2026 21:30"
    relogio = tempo.RelogioFalso(meia_noite_utc)
    assert tempo.hoje_local(relogio).isoformat() == "2026-11-24"
    relogio.avancar(timedelta(hours=3))
    assert tempo.hoje_local(relogio).isoformat() == "2026-11-25"


def test_relogio_falso_exige_fuso():
    with pytest.raises(ValueError):
        tempo.RelogioFalso(datetime(2026, 1, 1))


def test_segredo_nunca_aparece_no_log(capsys):
    logs.configurar()
    logs.registrar_segredo("SenhaFalsa#123")
    log = logging.getLogger("teste")
    log.error("falha de login com SenhaFalsa#123", extra={"detalhe": {"senha": "SenhaFalsa#123"}})
    try:
        raise RuntimeError("erro com SenhaFalsa#123")
    except RuntimeError:
        log.exception("exceção")
    saida = capsys.readouterr().out
    assert "SenhaFalsa#123" not in saida
    linhas = [json.loads(linha) for linha in saida.strip().splitlines()]
    assert linhas[0]["detalhe"]["senha"] == logs.MASCARA
    assert all(linha["nivel"] == "ERROR" for linha in linhas)


def test_higienizar_estruturas():
    logs.registrar_segredo("token-abc-999")
    assert logs.higienizar({"a": ["x token-abc-999 y"]}) == {"a": ["x *** y"]}


def test_cnpj_e_cpf_mascarados_na_mensagem_e_na_excecao(capsys):
    """Auditoria de segurança/LGPD de 26/11/2026: CNPJ/CPF não vão para o log nem pela mensagem nem pela exceção."""
    from tests.apoio import gerar_cnpj

    c_num, c_alfa = gerar_cnpj.gerar(2, semente=8080)
    cpf = "529.982.247-25"
    logs.configurar()
    log = logging.getLogger("teste")
    alfa_mascarado = f"{c_alfa[:2]}.{c_alfa[2:5]}.{c_alfa[5:8]}/{c_alfa[8:12]}-{c_alfa[12:]}"
    log.warning("carga recusada para %s e %s", c_num, alfa_mascarado)
    try:
        raise ValueError(f"linha com CPF {cpf} e CNPJ {c_num}")
    except ValueError:
        log.exception("falha ao processar")
    saida = capsys.readouterr().out
    for proibido in (c_num, c_alfa, cpf, "52998224725", c_alfa[8:12] + "-" + c_alfa[12:]):
        assert proibido not in saida
    linhas = [json.loads(linha) for linha in saida.strip().splitlines()]
    assert linhas[0]["mensagem"] == "carga recusada para [CNPJ] e [CNPJ]"
    assert "linha com CPF [CPF] e CNPJ [CNPJ]" in linhas[1]["excecao"]
    assert linhas[1]["mensagem"] == "falha ao processar"
