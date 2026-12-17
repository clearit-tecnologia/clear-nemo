import pytest

from painel.alertas import configuracao, corpo, entrega, motor
from painel.alertas.canais.base import Envio
from painel.nucleo import auditoria, logs
from painel.nucleo.config import ConfiguracaoInvalida
from tests.integracao.test_alertas_regras_v2 import ANTES
from tests.integracao.test_alertas_regras_v2 import con as con


def test_segredos(con, monkeypatch):
    url = "https://teste.logic.azure.com/caminho?sig=assinatura_falsa"
    certificado = "certificado_falso.pem"
    monkeypatch.setenv("PAINEL_AMBIENTE", "dev")
    monkeypatch.setenv("PAINEL_TEAMS_FISCAL_URL_PUBLICAR", url)
    monkeypatch.setenv("PAINEL_GRAPH_CERTIFICADO", certificado)
    cfg = configuracao.carregar()
    segredo = url + certificado

    class Canal:
        nome = "arquivo"

        def enviar(self, mensagem, responder_a=None):
            return Envio("falha_definitiva", segredo, codigo=segredo, detalhe=segredo)

    with pytest.raises(corpo.AlertaBloqueado):
        motor.gravar(
            con, motor.NovoAlerta("resumo_diario", "conteudo", "fiscal", "a", segredo, corpo.Corpo("x", "x")), ANTES
        )
    motor.gravar(con, motor.NovoAlerta("resumo_diario", "conteudo", "fiscal", "b", "ok", corpo.Corpo("x", "x")), ANTES)
    assert entrega.entregar(con, ANTES, Canal())["falha_definitiva"] == 1
    auditoria.registrar(
        con,
        ator="teste",
        tipo_ator="sistema",
        entidade="alertas",
        entidade_id="1",
        operacao="teste",
        antes=None,
        depois={"valor": segredo},
        justificativa=None,
        origem="teste",
    )
    saida = repr(cfg) + logs.higienizar(segredo)
    for tabela in ("alertas.entrega", "alertas.alerta", "nucleo.evento", "nucleo.auditoria"):
        saida += str(con.execute(f"SELECT * FROM {tabela}").fetchall())
    assert certificado not in saida and url not in saida and "assinatura_falsa" not in saida
    monkeypatch.setenv("PAINEL_TEAMS_FISCAL_URL_PUBLICAR", "https://a.logic.azure.com.invalid")
    with pytest.raises(ConfiguracaoInvalida):
        configuracao.carregar()
    with pytest.raises(ConfiguracaoInvalida):
        cfg.model_copy(update={"ambiente": "producao", "alertas_ativo": True}).conferir_listas(con)


def test_traceback_do_canal_sem_segredo(con, monkeypatch, caplog):
    url = "https://teste.logic.azure.com/caminho?sig=assinatura_do_traceback"
    monkeypatch.setenv("PAINEL_AMBIENTE", "dev")
    monkeypatch.setenv("PAINEL_TEAMS_FISCAL_URL_PUBLICAR", url)
    configuracao.carregar()

    class Canal:
        nome = "arquivo"

        def enviar(self, mensagem, responder_a=None):
            raise ConnectionError(f"falha ao publicar em {url}")

    motor.gravar(con, motor.NovoAlerta("resumo_diario", "conteudo", "fiscal", "tb", "ok", corpo.Corpo("x", "x")), ANTES)
    assert entrega.entregar(con, ANTES, Canal())["falha_temporaria"] == 1
    [registro] = [r for r in caplog.records if r.getMessage() == "falha no canal de entrega"]
    saida = logs.FormatadorJson().format(registro)
    assert "ConnectionError" in saida and "Traceback" in saida
    assert "assinatura_do_traceback" not in saida and url not in saida
