from datetime import UTC, datetime, timedelta

import pytest

from painel.alertas import agenda, entrega, motor
from painel.alertas.canais.arquivo import CanalArquivo
from painel.nucleo import banco as db
from tests.integracao.test_alertas_regras_v2 import ANTES, _pub, e
from tests.integracao.test_alertas_regras_v2 import con as con


def itens(banco, agora, n, base=False, nivel="media"):
    with db.conectar(banco.url_admin) as admin:
        admin.execute("SET LOCAL session_replication_role=replica")
        admin.execute(
            """WITH novos AS (
            INSERT INTO coleta.item(papel,natureza,trilha,titulo,captura_id,publicado_em,linha_de_base)
             SELECT 'oficial','documento','geral','Norma '||n,123,%s::timestamptz-
             (CASE WHEN n=3 THEN 90 ELSE 1 END)*interval '1 day',%s FROM generate_series(1,%s) n
             RETURNING id,titulo)
          INSERT INTO relevancia.avaliacao(item_id,numero,papel,linha_de_base,origem,gatilho,camada,relevancia_camada,
             relevancia_final,motivo_principal,data_avaliacao,classificacao_id,regras_versao,ator,criado_em)
             SELECT id,1,'oficial',%s,'regra','classificacao','1','baixa',
             CASE WHEN %s AND titulo IN ('Norma 1','Norma 2','Norma 3') THEN 'alta' ELSE %s END,
             'teste',current_date,gen_random_uuid(),'1','teste',%s FROM novos""",
            (agora, base, n, base, base, nivel, agora),
        )


def test_diario(con, banco, tmp_path):
    itens(banco, ANTES, 3)
    agenda.executar(con, ANTES)
    assert not con.execute("SELECT 1 FROM alertas.alerta").fetchone()
    for _ in range(2):
        agenda.executar(con, ANTES + timedelta(hours=8))
    agenda.executar(con, datetime(2026, 12, 19, 21, tzinfo=UTC))
    [a] = con.execute("SELECT * FROM alertas.alerta").fetchall()
    assert a["chave_dedup"] == "diario:2026-12-15" and a["corpo_texto"].count("Norma") == 3
    assert entrega.entregar(con, ANTES + timedelta(hours=8), CanalArquivo(tmp_path))["sucesso"] == 1


@pytest.mark.parametrize("hora", [10, 12])
def test_semanal(con, banco, hora, caplog, tmp_path):
    domingo = datetime(2026, 12, 13, 12, tzinfo=UTC)
    itens(banco, domingo, 1, nivel="alta")
    itens(banco, domingo, 2, nivel="baixa")
    agora = datetime(2026, 12, 14, hora, 30, tzinfo=UTC)
    agenda.executar(con, agora)
    [a] = con.execute("SELECT * FROM alertas.alerta").fetchall()
    assert a["chave_dedup"] == "semanal:2026-W51" and a["corpo_texto"].count("Norma") == 1
    assert "Baixa: 2" in a["corpo_texto"]
    assert ("com atraso" in caplog.text) == (hora == 12)
    assert entrega.entregar(con, agora, CanalArquivo(tmp_path))["sucesso"] == 1


def test_base(con, banco):
    itens(banco, ANTES, 200, True, "baixa")
    _pub(con, e.LinhaDeBaseConcluida(fonte_codigo="abc", captura_id=123, itens=200, refeita=False))
    motor.processar(con, ANTES)
    assert not con.execute("SELECT 1 FROM alertas.alerta").fetchone()
    for _ in range(2):
        agenda.executar(con, ANTES)
    [a] = con.execute("SELECT * FROM alertas.alerta").fetchall()
    assert a["chave_dedup"] == "linha_de_base:abc"
    assert a["corpo_texto"].count("Norma") == 2 and "Norma 3" not in a["corpo_texto"]


def test_diario_de_segunda_sem_fim_de_semana(con, banco):
    # D009-02: o fim de semana sai no semanal; o diário de segunda só traz a segunda.
    sexta, sabado, segunda = (datetime(2026, 12, d, h, tzinfo=UTC) for d, h in ((11, 14), (12, 14), (14, 14)))
    itens(banco, sexta, 1)
    agenda.executar(con, sexta.replace(hour=20))
    itens(banco, sabado, 2)
    itens(banco, segunda, 3)
    agenda.executar(con, segunda.replace(hour=20))
    a = con.execute("SELECT * FROM alertas.alerta WHERE chave_dedup='diario:2026-12-14'").fetchone()
    assert a["corpo_texto"].count("Norma") == 3
    assert a["janela_inicio"] == datetime(2026, 12, 14, 3, tzinfo=UTC)


def test_semanal_recuperado_na_terca(con, banco, caplog):
    # Semanal da semana 50 já enviado; o despachante fica parado a segunda 14/12 inteira e volta na terça.
    agenda.executar(con, datetime(2026, 12, 7, 11, tzinfo=UTC))
    terca = datetime(2026, 12, 15, 13, tzinfo=UTC)
    agenda.executar(con, terca)
    agenda.executar(con, terca + timedelta(hours=1))
    chaves = [r["chave_dedup"] for r in con.execute("SELECT chave_dedup FROM alertas.alerta WHERE NOT previa")]
    assert chaves.count("semanal:2026-W51") == 1
    assert "com atraso" in caplog.text


def test_semanal_nao_sai_no_meio_da_semana_sem_anterior(con):
    agenda.executar(con, datetime(2026, 12, 16, 13, tzinfo=UTC))
    assert not con.execute("SELECT 1 FROM alertas.alerta WHERE tipo_alerta='resumo_semanal'").fetchone()


def test_base_incompleta_sai_depois_de_24h(con, banco, caplog):
    itens(banco, ANTES, 5, True, "baixa")
    _pub(con, e.LinhaDeBaseConcluida(fonte_codigo="abc", captura_id=123, itens=8, refeita=False))
    motor.processar(con, ANTES)
    ocorrido = con.execute("SELECT ocorrido_em FROM nucleo.evento ORDER BY id DESC LIMIT 1").fetchone()["ocorrido_em"]
    agenda._bases(con, ocorrido + timedelta(hours=23), 30)
    assert not con.execute("SELECT 1 FROM alertas.alerta WHERE chave_dedup='linha_de_base:abc'").fetchone()
    agenda._bases(con, ocorrido + timedelta(hours=25), 30)
    a = con.execute("SELECT corpo_texto FROM alertas.alerta WHERE chave_dedup='linha_de_base:abc'").fetchone()
    assert "Avaliados 5 de 8 itens." in a["corpo_texto"]
    assert "avaliações incompletas" in caplog.text
