"""002-T13 com o adaptador `fixo`: CA002-02, 03, 04, 06, 07 e o contrato do schema."""

import json
from pathlib import Path

from painel.classificacao.ia_modelos import SaidaClassificacao
from painel.coleta import executor
from painel.nucleo import banco as nbanco
from painel.nucleo.ia.adaptadores.espiao import AdaptadorEspiao
from painel.nucleo.ia.adaptadores.fixo import AdaptadorFixo
from painel.nucleo.ia.configuracao import carregar_tarefas
from painel.nucleo.ia.privacidade import GuardaPrivacidade
from painel.nucleo.ia.servico import ServicoIA
from tests.fixtures.pdf.gerador import pdf_texto
from tests.integracao.classificacao_aux import contexto, processar_tudo
from tests.integracao.coleta_aux import ambiente, consulta, fonte
from tests.servidor_falso import RespostaFalsa

RAIZ = Path(__file__).resolve().parents[2]
TEXTO = [
    "ATO CONJUNTO RFB/CGIBS Nº 1, DE 2 DE JANEIRO DE 2026. Dispõe sobre o recolhimento na liquidação financeira.",
    "Art. 1º O recolhimento do tributo será feito no momento da liquidação financeira da operação.",
    "Art. 5º O disposto neste Ato aplica-se aos fatos geradores ocorridos a partir do exercício seguinte.",
]


def _resposta(**kw):
    base = {"tipo": None, "tipo_trecho": None, "tributos": [], "temas": [], "datas": []}
    return json.dumps(base | kw, ensure_ascii=False)


def _preparar(banco, servidor, tmp_path, *respostas):
    pdf = pdf_texto(tmp_path / "ato.pdf", TEXTO).read_bytes()
    s = servidor()
    s.definir("/robots.txt", "")
    s.definir(
        "/atos",
        "<html><body><main>"
        + "Atos conjuntos do Comitê Gestor publicados. " * 6
        + '<a href="/ato1.pdf">Ato Conjunto RFB/CGIBS nº 1/2026</a></main></body></html>',
    )
    s.definir("/ato1.pdf", RespostaFalsa(200, pdf, {"Content-Type": "application/pdf"}))
    fonte(
        banco,
        "cgibs-atos-conjuntos",
        "html",
        s.url("/atos"),
        parametros={"seletor_conteudo": "main", "regra_chave": "ato"},
    )
    amb = ambiente(banco, tmp_path)
    executor.executar(amb, "cgibs-atos-conjuntos")
    espiao = AdaptadorEspiao(AdaptadorFixo(respostas=list(respostas), ambiente="dev"))
    servico = ServicoIA(
        espiao,
        lambda: nbanco.conectar(banco.url_app),
        amb.armazenamento,
        amb.relogio,
        carregar_tarefas(RAIZ / "config" / "ia.yaml"),
        GuardaPrivacidade(),
    )
    ctx = contexto(banco, amb, ia=servico)
    return ctx, espiao, amb


def test_schema_versionado_igual_ao_modelo():
    arquivo = RAIZ / "src" / "painel" / "recursos_ia" / "schemas" / "classificacao" / "v1.json"
    assert json.loads(arquivo.read_text(encoding="utf-8")) == SaidaClassificacao.model_json_schema()


def test_tributos_e_tema_pelo_llm_com_trecho(banco, servidor, tmp_path):  # CA002-02 + CA002-06
    trecho = "O recolhimento do tributo será feito no momento da liquidação financeira da operação"
    ctx, espiao, _ = _preparar(
        banco,
        servidor,
        tmp_path,
        _resposta(
            tributos=[{"codigo": "CBS", "trecho": trecho}, {"codigo": "IBS", "trecho": trecho}],
            temas=[{"codigo": "split_payment", "trecho": trecho}],
        ),
    )
    processar_tudo(ctx, filas=("geral", "ia"))
    c = consulta(banco, "SELECT * FROM classificacao.vigente")[0]
    assert (c["tipo"], set(c["tributos"]), c["temas"]) == ("ato_conjunto", {"CBS", "IBS"}, ["split_payment"])
    assert c["modelo"] and c["ia_chamada_id"] and c["prompt_versao"] == 1
    llm = consulta(banco, "SELECT campo, origem, trecho FROM classificacao.atributo WHERE origem = 'llm'")
    assert {a["campo"] for a in llm} == {"tributo", "tema"} and all(a["trecho"] for a in llm)
    pedido = espiao.pedidos[0]
    assert pedido.json_schema["properties"]["tipo"] == {"type": "null"}  # tipo resolvido por regra (CA002-01)
    assert pedido.json_schema["$defs"]["TemaIA"]["properties"]["codigo"]["enum"] == [
        "cclasstrib",
        "split_payment",
        "zona_franca",
    ]
    assert c["vigencia_estado"] == "nao_identificada"  # CA002-06: sem data literal
    assert [f["motivo"] for f in consulta(banco, "SELECT motivo FROM classificacao.fila_revisao")] == [
        "vigencia_nao_identificada"
    ]


def test_tema_fora_do_perfil_e_data_alucinada_sao_descartados(banco, servidor, tmp_path):  # CA002-03, CA002-07
    trecho = "O recolhimento do tributo será feito no momento da liquidação financeira da operação"
    ctx, _, _ = _preparar(
        banco,
        servidor,
        tmp_path,
        _resposta(
            temas=[{"codigo": "agro_xyz", "trecho": trecho}],
            datas=[
                {
                    "tipo": "vigencia",
                    "data": "2027-03-01",
                    "trecho": "aplica-se aos fatos geradores ocorridos a partir do exercício seguinte",
                }
            ],
            tributos=[{"codigo": "IBS", "trecho": "trecho que não existe no documento"}],
        ),
    )
    processar_tudo(ctx, filas=("geral", "ia"))
    motivos = {
        (d["campo"], d["motivo"]) for d in consulta(banco, "SELECT campo, motivo FROM classificacao.descarte_ia")
    }
    assert motivos == {("tema", "tema_inexistente"), ("data", "data_nao_literal"), ("tributo", "trecho_nao_encontrado")}
    c = consulta(banco, "SELECT temas, tributos, vigencia_estado FROM classificacao.vigente")[0]
    assert (c["temas"], c["tributos"], c["vigencia_estado"]) == ([], [], "nao_identificada")


def test_saida_invalida_ate_o_limite_vira_pendente_sem_classificacao(banco, servidor, tmp_path):  # CA002-04
    from datetime import timedelta

    ctx, _, amb = _preparar(banco, servidor, tmp_path, "{nao é json", '{"tipo": 1}', "[]")
    processar_tudo(ctx, filas=("geral", "ia"))
    for _ in range(3):
        amb.relogio.avancar(timedelta(minutes=20))
        processar_tudo(ctx, filas=("geral", "ia"))
    t = consulta(banco, "SELECT id, estado FROM nucleo.trabalho WHERE fila = 'ia'")[0]
    assert t["estado"] == "falhou"
    tent = consulta(
        banco, "SELECT resultado FROM nucleo.trabalho_tentativa WHERE trabalho_id = %s ORDER BY numero", t["id"]
    )
    assert [x["resultado"] for x in tent] == ["saida_invalida"] * 3
    assert consulta(banco, "SELECT count(*) AS n FROM classificacao.classificacao")[0]["n"] == 0
    assert consulta(banco, "SELECT count(*) AS n FROM nucleo.evento WHERE tipo = 'classificacao.pendente'")[0]["n"] == 1
    sit = consulta(banco, "SELECT situacao FROM classificacao.item_situacao WHERE situacao <> 'aguardando'")
    assert [s["situacao"] for s in sit] == ["classificacao_pendente"]
    invalidas = consulta(banco, "SELECT count(*) AS n FROM nucleo.ia_chamada WHERE resultado = 'invalida'")[0]["n"]
    assert invalidas == 3
