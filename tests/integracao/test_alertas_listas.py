from pathlib import Path

import pytest
import yaml

from painel.alertas import corpo, entrega, listas, motor
from painel.alertas.canais.arquivo import CanalArquivo
from painel.nucleo.config import ConfiguracaoInvalida
from tests.integracao.test_alertas_regras_v2 import ANTES
from tests.integracao.test_alertas_regras_v2 import con as con


@pytest.mark.parametrize("nome", listas.LISTAS)
def test_lista(con, tmp_path, nome):
    cfg = Path("config/alertas.yaml")
    p = tmp_path / "listas.yaml"
    dados = yaml.safe_load(cfg.read_text())
    dados["listas"][nome]["ativos"].append("diretoria@clearit.com.br")
    p.write_text(yaml.safe_dump(dados))
    with pytest.raises(ConfiguracaoInvalida, match="fora da lista permitida"):
        listas.sincronizar(con, p, "a", "teste")
    assert not con.execute("SELECT 1 FROM alertas.lista_versao").fetchone()
    for _ in range(2):
        listas.sincronizar(con, cfg, "a", "teste")
    assert con.execute("SELECT count(*) n FROM alertas.lista_versao").fetchone()["n"] == 2
    assert con.execute("SELECT count(*) n FROM nucleo.auditoria WHERE entidade='alertas.lista'").fetchone()["n"] == 4
    motor.gravar(con, motor.NovoAlerta("resumo_diario", "conteudo", "fiscal", "x", "x", corpo.Corpo("x", "x")), ANTES)
    con.execute("UPDATE alertas.destinatario SET ativo=false WHERE endereco='bianca@demo.invalid'")
    assert entrega.entregar(con, ANTES, CanalArquivo(tmp_path))["recusado_lista"] == 1
