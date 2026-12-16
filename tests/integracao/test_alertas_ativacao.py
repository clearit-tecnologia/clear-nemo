import pytest

from painel.alertas import ativacao, configuracao, despachante
from painel.nucleo.config import ConfiguracaoInvalida
from tests.integracao.test_alertas_regras_v2 import ANTES, _pub, e
from tests.integracao.test_alertas_regras_v2 import con as con


def test_ativacao(con):
    con.execute("""INSERT INTO nucleo.evento(tipo,categoria,versao_esquema,payload,origem)
       SELECT 'coleta.falha','operacional',1,'{}','teste' FROM generate_series(1,997)""")
    falha = e.IaIndisponivel(adaptador="local", url_servico="http://ia.invalid", desde=ANTES, tentativas=3)
    _pub(
        con,
        falha,
        e.IaNormalizada(adaptador="local", indisponivel_desde=ANTES, voltou_em=ANTES),
        falha.model_copy(update={"adaptador": "outro"}),
    )
    cfg = configuracao.ConfigAlertas(ambiente="dev", alertas_ativo=False)
    despachante.passada(con, "motor", ANTES, cfg)
    assert not con.execute("SELECT 1 FROM nucleo.evento_consumo WHERE consumidor='alertas'").fetchone()
    assert ativacao.ativar(con, ANTES, "teste", "início") == (1000, 1)
    [r] = con.execute("SELECT * FROM alertas.alerta").fetchall()
    assert r["lista"] == "fiscal"
    assert r["tipo_alerta"] == "situacao_ativacao" and r["chave_agrupamento"] == "ia:outro"
    assert not con.execute("SELECT 1 FROM alertas.entrega").fetchone()
    with pytest.raises(ConfiguracaoInvalida):
        ativacao.ativar(con, ANTES, "teste", "outra")
