from datetime import timedelta

from painel.alertas import consultas, corpo, entrega, motor
from painel.alertas.canais.base import Envio
from tests.integracao.test_alertas_regras_v2 import ANTES
from tests.integracao.test_alertas_regras_v2 import con as con


class Falso:
    def __init__(self, nome, falha):
        self.nome = nome
        self.falha = falha
        self.listas = []

    def enviar(self, mensagem, responder_a=None):
        self.listas.append(mensagem.lista)
        return Envio("falha_temporaria" if self.falha else "sucesso")


def test_troca_de_canal(con):
    teams = Falso("teams_workflows", True)
    email = Falso("email_graph", False)

    def novo(k):
        motor.gravar(
            con,
            motor.NovoAlerta("resumo_diario", "conteudo", "fiscal", k, "x", corpo.Corpo("x", "x")),
            ANTES,
            canais=(teams.nome,),
        )

    novo("a")
    for minuto in (0, 1, 3, 7):
        agora = ANTES + timedelta(minutes=minuto)
        entrega.entregar(con, agora, teams)
    assert len(teams.listas) == 4
    assert consultas.falhas_envio(con)[0].startswith("Falha no envio pelo Teams")
    motor.processar(con, agora)
    entrega.entregar(con, agora, email)
    assert email.listas == ["fiscal", "equipe_clearai"]
    novo("b")
    teams.falha = False
    assert entrega.entregar(con, agora, teams)["sucesso"] == 1
    assert not consultas.falhas_envio(con)
    motor.processar(con, agora)
    assert not con.execute("SELECT 1 FROM alertas.episodio_aberto").fetchone()
    assert con.execute("SELECT 1 FROM nucleo.evento WHERE tipo='alertas.canal_normalizado'").fetchone()
