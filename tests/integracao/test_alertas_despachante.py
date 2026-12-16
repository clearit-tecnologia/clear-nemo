from datetime import timedelta
from pathlib import Path

import pytest
import yaml

from painel.alertas import configuracao, despachante
from painel.nucleo import banco as db
from painel.nucleo import batimento
from painel.nucleo.config import ConfiguracaoInvalida
from tests.integracao.test_alertas_regras_v2 import ANTES, _pub, e
from tests.integracao.test_alertas_regras_v2 import con as con


def test_lacos(con, banco):
    cfg = configuracao.ConfigAlertas(ambiente="dev", alertas_ativo=False)
    with db.conectar(banco.url_app, autocommit=True) as segunda:
        for laco in despachante.LACOS:
            despachante.travar(con, laco)
            with pytest.raises(ConfiguracaoInvalida):
                despachante.travar(segunda, laco)
            despachante.passada(con, laco, ANTES, cfg)
            assert batimento.ultimo(con, "despachante:" + laco) == ANTES
    servico = yaml.safe_load(Path("compose.yaml").read_text())["services"]["despachante"]
    assert servico["healthcheck"]["test"][-1] == "despachante"


def test_rajada_e_duplicidade(con, banco):
    cfg = configuracao.ConfigAlertas(ambiente="dev", alertas_ativo=True)
    with db.conectar(banco.url_admin) as admin:
        admin.execute("SET LOCAL session_replication_role = replica")
        itens = admin.execute("""INSERT INTO coleta.item (papel,natureza,trilha,titulo,captura_id)
          SELECT 'oficial','documento','geral','Aviso '||n,1 FROM generate_series(1,30) n RETURNING id""").fetchall()
    with con.transaction():
        for r in itens:
            ev = e.RelevanciaAvaliada(
                item_id=str(r["id"]),
                avaliacao_id=str(r["id"]),
                numero=1,
                papel="oficial",
                natureza="documento",
                linha_de_base=False,
                relevancia_final="alta",
                relevancia_anterior=None,
                origem="regra",
                gatilho="classificacao",
                motivo_principal="teste",
                motivos=[],
                data_referencia=None,
                titulo="Aviso",
            )
            _pub(con, ev)
    agora = con.execute("SELECT now() n").fetchone()["n"] + timedelta(minutes=16)
    res = despachante.passada(con, "motor", agora, cfg)
    assert not res.falhas
    assert con.execute("SELECT count(*) n FROM alertas.alerta").fetchone()["n"] == 11
    _pub(
        con,
        e.OcorrenciaAdicionada(item_id=ev.item_id, ocorrencia_id=2, fonte_codigo="outra"),
        ev.model_copy(update={"gatilho": "reavaliacao_diaria"}),
    )
    assert despachante.passada(con, "motor", agora, cfg).resultados["deduplicado"] == 1
    assert con.execute("SELECT count(*) n FROM alertas.alerta").fetchone()["n"] == 11
