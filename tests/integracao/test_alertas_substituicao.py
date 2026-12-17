import uuid
from datetime import timedelta

from painel.alertas import motor, resumos
from painel.nucleo import banco as db
from painel.nucleo import tempo
from tests.integracao.test_alertas_regras_v2 import _pub, e
from tests.integracao.test_alertas_regras_v2 import con as con


def test_substituicao(con, banco):
    with db.conectar(banco.url_admin) as admin:
        admin.execute("SET LOCAL session_replication_role=replica")
        for decisao in ("aprovado", "ajustado", "descartado", None):
            item, anterior, diag = (str(uuid.uuid4()) for _ in range(3))
            if decisao:
                admin.execute(
                    """INSERT INTO revisao.decisao(diagnostico_id,versao_decidida_id,item_id,
                       decisao,justificativa,ator) VALUES (%s,gen_random_uuid(),%s,%s,'teste de revisão','teste')""",
                    (anterior, item, decisao),
                )
            admin.execute(
                """INSERT INTO alertas.alerta(tipo_alerta,categoria,lista,chave_dedup,titulo,corpo_texto,
                      corpo_html,modelo_versao) VALUES ('relevancia_alta','conteudo','fiscal',%s,'pai','x','x','v1')""",
                (f"alta:{item}:fiscal",),
            )
            _pub(
                con,
                e.DiagnosticoGerado(
                    item_id=item,
                    diagnostico_id=diag,
                    versao_id=diag,
                    pedido_id=diag,
                    relevancia="alta",
                    efeito="positivo",
                    nivel="alta",
                    requer_juridico=False,
                    baixa_confianca=False,
                    vigencia_pendente=False,
                    tem_briefing=False,
                    rn19_aplicada=False,
                    qtd_sugestoes_beneficio=0,
                    linha_de_base=False,
                    titulo=f"Norma {decisao}",
                    substitui_diagnostico_id=anterior if decisao else None,
                ),
            )
    agora = con.execute("SELECT now() n").fetchone()["n"]
    r = motor.processar(con, agora)
    assert r.resultados["substituicao_diario"] == 2 and not r.falhas
    assert not con.execute("SELECT 1 FROM alertas.entrega").fetchone()
    resumos.gerar_previa_diaria(con, tempo.hoje_local_de(agora), agora, previa=False)
    [a] = con.execute("SELECT * FROM alertas.alerta WHERE tipo_alerta='resumo_diario'").fetchall()
    assert a["lista"] == "fiscal" and a["corpo_texto"].count("substitui diagnóstico anterior") == 2
    assert "Norma aprovado" in a["corpo_texto"] and "Norma ajustado" in a["corpo_texto"]
    assert "Norma descartado" not in a["corpo_texto"] and "Norma None" not in a["corpo_texto"]
    amanha = agora + timedelta(days=1)
    assert not resumos.gerar_previa_diaria(con, tempo.hoje_local_de(amanha), amanha, previa=False)
