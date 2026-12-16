from painel.alertas import motor, vigia
from painel.alertas.canais.arquivo import CanalArquivo
from painel.nucleo import batimento
from tests.integracao.test_alertas_regras_v2 import ANTES, _pub, e
from tests.integracao.test_alertas_regras_v2 import con as con


def test_vigia(con, tmp_path):
    canal = CanalArquivo(tmp_path)
    _pub(
        con, e.FilaAtrasada(fila="ia", pendentes=2, idade_mais_antigo_min=90, limiar_min=45, trabalho_mais_antigo_id=1)
    )
    motor.processar(con, ANTES)
    for _ in range(2):
        vigia.verificar(con, ANTES, canal)
    assert len(list(tmp_path.rglob("*.eml"))) == 1
    for laco in vigia.LACOS:
        batimento.registrar(con, "despachante:" + laco, ANTES)
    vigia.verificar(con, ANTES, canal)
    assert motor.processar(con, ANTES).resultados["deduplicado"] == 1
    assert con.execute("SELECT 1 FROM nucleo.evento WHERE tipo='coleta.processo_retomado'").fetchone()
    assert not con.execute("SELECT 1 FROM alertas.episodio_aberto").fetchone()
    assert (
        con.execute("SELECT count(*) n FROM alertas.alerta WHERE tipo_alerta='despachante_parado'").fetchone()["n"] == 1
    )
