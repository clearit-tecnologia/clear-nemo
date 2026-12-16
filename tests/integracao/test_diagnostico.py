"""005 (integração, adaptador `fixo`): tabelas imutáveis, `diagnostico.gerar` pela fila, descarte e nova
tentativa, falha definitiva, complementar sem pedido e contrato do `consulta.detalhe`.

CA005-01, 04, 06, 16, 19, 21; DIA-01; D005-14; CA010-06 (imutabilidade).
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import psycopg
import pytest

from painel.nucleo import banco as nbanco
from painel.nucleo import fila
from painel.nucleo.arquivos import Armazenamento
from painel.nucleo.ia.adaptadores.fixo import AdaptadorFixo
from painel.nucleo.ia.configuracao import carregar_tarefas
from painel.nucleo.ia.privacidade import GuardaPrivacidade
from painel.nucleo.ia.servico import ServicoIA
from painel.nucleo.tempo import RelogioFalso
from tests.integracao.auxiliares import criar_captura, criar_fonte

pytestmark = pytest.mark.integracao

RAIZ = Path(__file__).resolve().parents[2]
AGORA = datetime(2026, 12, 1, 13, 0, tzinfo=UTC)  # 10h00 em São Paulo
TEXTO_NT = (
    "Esta Nota Técnica altera o leiaute da NF-e para o grupo de tributação do IBS e da CBS. "
    "O campo cClassTrib passa a ser obrigatório em todos os itens da nota."
)
TRECHO = "O campo cClassTrib passa a ser obrigatório em todos os itens da nota."


def _item(con, armaz: Armazenamento, *, papel="oficial", tipo="nota_tecnica", datas=None, texto=TEXTO_NT) -> str:
    codigo = "nfe-notas-tecnicas" if papel == "oficial" else "noticias-rss"
    fv = criar_fonte(
        con, codigo, papel=papel, tipo="html" if papel == "oficial" else "rss", url=f"https://{codigo}.gov.br/"
    )
    cap = criar_captura(con, fv, capturada_em=AGORA)
    natureza = "documento" if papel == "oficial" else "manchete"
    item_id = str(
        con.execute(
            """INSERT INTO coleta.item (papel, natureza, trilha, titulo, captura_id, criado_em)
               VALUES (%s, %s, 'geral', %s, %s, %s) RETURNING id""",
            (papel, natureza, f"Item de teste {papel}", cap, AGORA),
        ).fetchone()["id"]
    )
    con.execute(
        """INSERT INTO coleta.ocorrencia (item_id, fonte_versao_id, fonte_codigo, captura_id, url, titulo_na_fonte,
             capturado_em) VALUES (%s, %s, %s, %s, %s, %s, %s)""",
        (item_id, fv, codigo, cap, f"https://{codigo}.gov.br/{item_id}", "Item de teste", AGORA),
    )
    sha = armaz.salvar(con, json.dumps({"paginas": [{"n": 1, "texto": texto}]}).encode(), tipo_mime="application/json")
    con.execute(
        """INSERT INTO classificacao.extracao (item_id, origem_texto, metodo, extrator_versao, resultado, texto_sha256,
             paginas, caracteres) VALUES (%s, 'metadados_item', 'texto', 'teste', 'sucesso', %s, 1, %s)""",
        (item_id, sha, len(texto)),
    )
    cid = con.execute(
        """INSERT INTO classificacao.classificacao (item_id, numero, tipo, vigencia_estado, nt_numero, nt_versao,
             origem, regras_versao, ator) VALUES (%s, 1, %s, 'identificada', %s, %s, 'automatica', 'teste', 'teste')
           RETURNING id""",
        (item_id, tipo, "2025.002" if tipo == "nota_tecnica" else None, "1.40" if tipo == "nota_tecnica" else None),
    ).fetchone()["id"]
    for tipo_data, d in (datas or {}).items():
        con.execute(
            """INSERT INTO classificacao.data (classificacao_id, tipo_data, data, trecho, origem, regra)
               VALUES (%s, %s, %s, 'trecho de teste', 'regra', 'teste')""",
            (cid, tipo_data, d),
        )
    return item_id


def _resposta(item_id: str, **kw) -> str:
    base = {
        "efeito": "negativo",
        "pendencias_avaliacao": [],
        "como_afeta": "A emissão passa a exigir o cClassTrib em todos os itens.",
        "o_que_fazer": [],
        "como_contornar": [],
        "fundamento": [{"item_id": item_id, "trecho": TRECHO}],
        "confianca": 0.8,
        "requer_juridico": False,
        "justificativa_juridico": None,
        "briefing_fornecedor_sistema": None,
        "beneficios_afetados": [],
    }
    return json.dumps(base | kw, ensure_ascii=False)


@pytest.fixture
def ambiente(banco, tmp_path):
    from painel.referencia import semente

    armaz = Armazenamento(tmp_path / "arquivos")
    relogio = RelogioFalso(AGORA)
    with nbanco.transacao(banco.url_app) as con:
        semente.semear(con, ator="teste", producao=False, raiz=RAIZ / "config")
    return banco, armaz, relogio


def _contexto(banco, armaz, relogio, respostas) -> fila.ContextoTrabalho:
    import painel.diagnostico.servico  # noqa: F401  (registra a tarefa)
    from painel.diagnostico import configuracao

    ia = ServicoIA(
        AdaptadorFixo(ambiente="dev", respostas=respostas),
        lambda: nbanco.conectar(banco.url_app),
        armaz,
        relogio,
        carregar_tarefas(RAIZ / "config" / "ia.yaml"),
        GuardaPrivacidade(),
    )
    return fila.ContextoTrabalho(
        url_banco=banco.url_app,
        relogio=relogio,
        servicos={
            "ia": ia,
            "armazenamento": armaz,
            "config_diagnostico": configuracao.carregar(RAIZ / "config" / "diagnostico.yaml"),
        },
    )


def _pedir(banco, item_id: str, relevancia="alta", sufixo="teste") -> str:
    from painel.diagnostico import persistencia

    with nbanco.transacao(banco.url_app) as con:
        pid = persistencia.criar_pedido(
            con,
            item_id=item_id,
            relevancia=relevancia,
            motivo="relevancia",
            referencia_sla_em=AGORA,
            agora=AGORA,
            sla_min=60,
            chave_trabalho=f"diagnostico:{item_id}:{sufixo}",
        )
        fila.enfileirar(
            con,
            fila="ia",
            tipo="diagnostico.gerar",
            chave=f"diagnostico:{item_id}:{sufixo}",
            payload={"pedido_id": pid},
            prioridade=10,
            agora=AGORA,
            timeout_s=420,
        )
    return pid


def _rodar(ctx, relogio, vezes=3):
    for _ in range(vezes):
        fila.executar_um(ctx, "ia")
        relogio.avancar(timedelta(minutes=20))


def _q(banco, sql, *args):
    with nbanco.conectar(banco.url_app) as con:
        return con.execute(sql, args).fetchall()


def test_nt_gerada_pela_fila_com_rn19_e_evento(ambiente):  # CA005-01, CA005-16
    banco, armaz, relogio = ambiente
    with nbanco.transacao(banco.url_app) as con:
        item = _item(con, armaz, datas={"producao": date(2027, 2, 1), "homologacao": date(2027, 1, 5)})
    pid = _pedir(banco, item)
    ctx = _contexto(banco, armaz, relogio, [_resposta(item)])
    _rodar(ctx, relogio, 1)
    v = _q(banco, "SELECT * FROM diagnostico.vigente WHERE item_id = %s", item)[0]
    assert (
        v["demo"] and v["adaptador"] == "fixo" and v["tentativas"] == 1 and v["criado_em"] < AGORA + timedelta(hours=1)
    )
    acoes = _q(banco, "SELECT * FROM diagnostico.acao_sugerida_vigente WHERE item_id = %s ORDER BY indice", item)
    assert (acoes[0]["indice"], acoes[0]["origem"], acoes[0]["prazo"]) == (0, "regra_rn19", date(2027, 1, 17))
    assert v["tem_briefing"] and not v["briefing_prazo_pendente"]
    s = _q(banco, "SELECT * FROM diagnostico.situacao WHERE pedido_id = %s", pid)[0]
    assert (s["etapa"], s["estado_revisao"]) == ("gerado", "aguardando_revisao")
    ev = _q(banco, "SELECT payload FROM nucleo.evento WHERE tipo = 'diagnostico.gerado'")
    assert ev and ev[0]["payload"]["rn19_aplicada"] is True


def test_descarte_com_rs_e_nova_tentativa(ambiente):  # CA005-06, D005-14
    banco, armaz, relogio = ambiente
    with nbanco.transacao(banco.url_app) as con:
        item = _item(con, armaz, tipo="lei", datas={"vigencia": date(2027, 1, 1)})
    pid = _pedir(banco, item)
    ctx = _contexto(
        banco, armaz, relogio, [_resposta(item, como_afeta="impacto estimado de R$ 120 mil"), _resposta(item)]
    )
    _rodar(ctx, relogio, 2)
    d = _q(banco, "SELECT motivo, tentativa, ia_chamada_id FROM diagnostico.descarte WHERE pedido_id = %s", pid)
    assert [(x["motivo"], x["tentativa"]) for x in d] == [("valor_monetario", 1)] and d[0]["ia_chamada_id"]
    assert _q(banco, "SELECT tentativas FROM diagnostico.vigente WHERE item_id = %s", item)[0]["tentativas"] == 2


def test_tres_descartes_falha_definitiva(ambiente):  # CA005-04, D005-14
    banco, armaz, relogio = ambiente
    with nbanco.transacao(banco.url_app) as con:
        item = _item(con, armaz, tipo="lei")
    _pedir(banco, item)
    ctx = _contexto(banco, armaz, relogio, [_resposta(item, fundamento=[])] * 3)
    _rodar(ctx, relogio, 3)
    assert not _q(banco, "SELECT 1 FROM diagnostico.diagnostico")
    ev = _q(banco, "SELECT payload FROM nucleo.evento WHERE tipo = 'diagnostico.falhou'")
    assert ev[0]["payload"]["motivo"] == "descartado:sem_fundamento" and ev[0]["payload"]["tentativas"] == 3


def test_a_avaliar_sem_pendencia_rejeitada(ambiente):  # CA005-19
    banco, armaz, relogio = ambiente
    with nbanco.transacao(banco.url_app) as con:
        item = _item(con, armaz, tipo="lei")
    pid = _pedir(banco, item)
    ctx = _contexto(banco, armaz, relogio, [_resposta(item, efeito="a_avaliar"), _resposta(item)])
    _rodar(ctx, relogio, 2)
    assert [x["motivo"] for x in _q(banco, "SELECT motivo FROM diagnostico.descarte WHERE pedido_id = %s", pid)] == [
        "a_avaliar_sem_pendencia"
    ]


def test_juridico_por_termo_com_divergencia(ambiente):  # CA005-21
    banco, armaz, relogio = ambiente
    with nbanco.transacao(banco.url_app) as con:
        item = _item(con, armaz, tipo="lei")
    _pedir(banco, item)
    contorno = [{"alternativa": "propor aditivo de reequilíbrio ao contrato", "riscos": "negativa", "envolve": []}]
    ctx = _contexto(banco, armaz, relogio, [_resposta(item, como_contornar=contorno)])
    _rodar(ctx, relogio, 1)
    v = _q(banco, "SELECT * FROM diagnostico.vigente WHERE item_id = %s", item)[0]
    assert (v["requer_juridico"], v["requer_juridico_origem"]) == (True, "termo")
    termos = {x["termo"] for x in _q(banco, "SELECT termo FROM diagnostico.divergencia WHERE versao_id = %s", v["id"])}
    assert "aditivo" in termos


def test_complementar_nao_gera_pedido(ambiente):  # DIA-01
    from painel.diagnostico import persistencia

    banco, armaz, _ = ambiente
    with nbanco.transacao(banco.url_app) as con:
        item = _item(con, armaz, papel="complementar", tipo="noticia")
    with nbanco.conectar(banco.url_app) as con, pytest.raises(persistencia.ItemNaoOficial):
        persistencia.criar_pedido(
            con,
            item_id=item,
            relevancia="alta",
            motivo="relevancia",
            referencia_sla_em=AGORA,
            agora=AGORA,
            sla_min=60,
            chave_trabalho="x",
        )
    with nbanco.conectar(banco.url_app) as con, pytest.raises(psycopg.errors.NoDataFound):
        con.execute(
            """INSERT INTO diagnostico.pedido (item_id, relevancia, motivo, referencia_sla_em, limite_sla_em,
                 chave_trabalho) VALUES (%s, 'alta', 'relevancia', %s, %s, 'y')""",
            (item, AGORA, AGORA + timedelta(hours=1)),
        )


def test_versao_imutavel_e_consulta_detalhe(ambiente):  # CA010-06 + contrato da tela
    from painel.diagnostico import consulta

    banco, armaz, relogio = ambiente
    with nbanco.transacao(banco.url_app) as con:
        item = _item(con, armaz, datas={"producao": date(2027, 2, 1)})
    _pedir(banco, item)
    _rodar(_contexto(banco, armaz, relogio, [_resposta(item)]), relogio, 1)
    with nbanco.conectar(banco.url_app) as con:
        with pytest.raises(psycopg.Error):
            con.execute("UPDATE diagnostico.diagnostico_versao SET nivel = 'baixa'")
        con.rollback()
        did = con.execute("SELECT id FROM diagnostico.diagnostico").fetchone()["id"]
        d = consulta.detalhe(con, did)
        lista = consulta.listar(con, {"demo": True})
    assert d is not None and d["versao"]["demo"] and d["efeito_rotulo"] == "Negativo"
    assert d["briefing"]["homologacao"] is None and d["briefing"]["prazo_pendente"]
    assert d["fundamentos"][0]["trecho"] == TRECHO and d["fundamentos"][0]["fonte_nome"]
    assert d["prioridade"]["presumido_id"] == "fis-d005-03" and d["juridico"]["presumido_id"] == "fis-d005-15"
    assert {"acoes", "contornos", "historico", "juridico", "confianca", "vigencia_pendente"} <= set(d)
    assert lista[0]["id"] == str(did)


def test_novo_diagnostico_do_item_aponta_para_o_anterior(ambiente):  # D006-28, D006-29, D008-12 (migração 0021)
    banco, armaz, relogio = ambiente
    with nbanco.transacao(banco.url_app) as con:
        item = _item(con, armaz)
    p1 = _pedir(banco, item)
    _rodar(_contexto(banco, armaz, relogio, [_resposta(item)]), relogio, 1)
    p2 = _pedir(banco, item, sufixo="novo")
    _rodar(_contexto(banco, armaz, relogio, [_resposta(item)]), relogio, 1)
    sql = "SELECT diagnostico_id, substitui_diagnostico_id FROM diagnostico.situacao WHERE pedido_id = %s"
    d1, d2 = (_q(banco, sql, p)[0] for p in (p1, p2))
    assert d1["substitui_diagnostico_id"] is None  # o primeiro do item não substitui nada
    assert d2["substitui_diagnostico_id"] == d1["diagnostico_id"]  # em qualquer estado do anterior (D006-28)
    v = _q(banco, "SELECT diagnostico_id, substitui_diagnostico_id FROM diagnostico.vigente WHERE item_id = %s", item)
    assert (v[0]["diagnostico_id"], v[0]["substitui_diagnostico_id"]) == (d2["diagnostico_id"], d1["diagnostico_id"])
    eventos = _q(banco, "SELECT payload FROM nucleo.evento WHERE tipo = 'diagnostico.gerado' ORDER BY id")
    assert [e["payload"].get("substitui_diagnostico_id") for e in eventos] == [None, str(d1["diagnostico_id"])]


def test_substituicao_so_entre_diagnosticos_do_mesmo_item(ambiente):  # migração 0021
    banco, armaz, _ = ambiente
    with nbanco.transacao(banco.url_app) as con:
        item = _item(con, armaz)
    pid = _pedir(banco, item)
    # apontar para um diagnóstico que não é do item (aqui, um que nem existe) é recusado antes da FK
    with nbanco.conectar(banco.url_app) as con, pytest.raises(psycopg.errors.NoDataFound, match="mesmo item"):
        con.execute(
            "INSERT INTO diagnostico.diagnostico (item_id, pedido_id, substitui_diagnostico_id)"
            " VALUES (%s, %s, gen_random_uuid())",
            (item, pid),
        )
