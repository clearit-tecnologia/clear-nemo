import json
from datetime import UTC, datetime

from painel.coleta import executor
from painel.nucleo.tempo import RelogioFalso
from tests.integracao import inlabs_aux as ia
from tests.integracao.coleta_aux import ambiente, consulta, fonte

ONZE_SP = datetime(2026, 11, 25, 14, tzinfo=UTC)

PLP = {
    "id": 2001,
    "siglaTipo": "PLP",
    "numero": 108,
    "ano": 2024,
    "ementa": "Institui o Comitê Gestor do IBS e altera a LC 214/2025.",
}
PL_CBS = {"id": 2003, "siglaTipo": "PL", "numero": 12, "ano": 2026, "ementa": "Dispõe sobre a devolução da CBS."}
PL_FORA = {"id": 2002, "siglaTipo": "PL", "numero": 55, "ano": 2026, "ementa": "Cria o selo CBSX da pesca."}


def _j(obj):
    return json.dumps(obj, ensure_ascii=False)


def _tram(*itens):
    return _j(
        {
            "dados": [
                {"sequencia": s, "dataHora": d, "descricaoSituacao": sit, "descricaoTramitacao": desc, "despacho": ""}
                for s, d, sit, desc in itens
            ]
        }
    )


def _camara(servidor, *tramitacoes_2001):
    s = servidor()
    s.definir("/robots.txt", "")
    s.definir("/api/v2/proposicoes", _j({"dados": [PLP, PL_CBS, PL_FORA], "links": []}))
    for p, kw in ((PLP, "IBS, Comitê Gestor"), (PL_CBS, ""), (PL_FORA, "pesca")):
        s.definir(
            f"/api/v2/proposicoes/{p['id']}",
            _j(
                {
                    "dados": p
                    | {
                        "keywords": kw,
                        "dataApresentacao": "2026-11-01T10:00",
                        "statusProposicao": {"descricaoSituacao": "Aguardando Deliberação"},
                        "urlInteiroTeor": "x.pdf",
                    }
                }
            ),
        )
    s.definir("/api/v2/proposicoes/2001/tramitacoes", *tramitacoes_2001)
    s.definir("/api/v2/proposicoes/2003/tramitacoes", _tram((1, "2026-11-02T10:00", "Apresentação", "Apresentado")))
    return s


def _fonte_camara(banco, s):
    fonte(
        banco,
        "camara-proposicoes",
        "api_legislativo",
        s.url("/api/v2"),
        papel="complementar",
        diaria_apos="07:00",
        intervalo=None,
        parametros={"casa": "camara"},
    )


def test_proposicoes_por_termo_palavra_inteira_e_tramitacao(banco, servidor, tmp_path):
    t1 = _tram((1, "2026-11-01T10:00", "Apresentação", "Apresentado"))
    t2 = _tram(
        (1, "2026-11-01T10:00", "Apresentação", "Apresentado"),
        (2, "2026-11-10T10:00", "Aguardando Parecer", "Designado Relator, Dep. Fulano"),
        (3, "2026-11-20T18:00", "Aprovada", "Aprovado em Plenário o substitutivo"),
    )
    s = _camara(servidor, t1, t2)
    _fonte_camara(banco, s)
    amb = ambiente(banco, tmp_path, relogio=RelogioFalso(ONZE_SP))
    r1 = executor.executar(amb, "camara-proposicoes")
    assert r1.itens_novos == 2  # PLP (cita a LC 214) e PL (tem "CBS"); "CBSX" não casa
    itens = {i["chave_canonica"]: i for i in consulta(banco, "SELECT * FROM coleta.item")}
    assert set(itens) == {"proposicao-camara:PLP-108/2024", "proposicao-camara:PL-12/2026"}
    plp = itens["proposicao-camara:PLP-108/2024"]
    assert (plp["papel"], plp["natureza"]) == ("complementar", "proposicao")
    oc = consulta(banco, "SELECT * FROM coleta.ocorrencia WHERE item_id = %s", plp["id"])[0]
    assert oc["url"] == "https://www.camara.leg.br/propostas-legislativas/2001"
    md = oc["metadados"]
    assert (md["tipo"], md["numero"], md["ano"], md["situacao"]) == ("PLP", 108, 2024, "Aguardando Deliberação")
    assert "urlInteiroTeor" not in json.dumps(md) and "x.pdf" not in json.dumps(md)

    r2 = executor.executar(amb, "camara-proposicoes")
    assert r2.itens_novos == 0
    tram = {
        t["id_externo"]: t["relevante"]
        for t in consulta(
            banco, "SELECT id_externo, relevante FROM coleta.evento_tramitacao WHERE item_id = %s", plp["id"]
        )
    }
    assert tram == {"1": False, "2": False, "3": True}
    assert consulta(banco, "SELECT count(*) AS n FROM coleta.item")[0]["n"] == 2


def test_sancao_vincula_a_lei_quando_coletada_no_dou(banco, servidor, tmp_path):
    t = _tram(
        (1, "2026-11-01T10:00", "Apresentação", "Apresentado"),
        (
            9,
            "2026-11-24T10:00",
            "Transformado em Norma Jurídica",
            "Transformado na Lei Complementar nº 227, de 8 de janeiro de 2026",
        ),
    )
    s = _camara(servidor, t)
    _fonte_camara(banco, s)
    amb = ambiente(banco, tmp_path, relogio=RelogioFalso(ONZE_SP), segredos=ia.segredos())
    executor.executar(amb, "camara-proposicoes")
    pend = {p["chave_canonica"] for p in consulta(banco, "SELECT * FROM coleta.item_pendente_ato_oficial")}
    assert "proposicao-camara:PLP-108/2024" in pend

    dou = ia.montar(servidor, "2026-11-25", "lc_227.xml")
    fonte(banco, "dou-inlabs", "inlabs", dou.base, parametros={"url_base": dou.base}, intervalo="1 hour")
    executor.executar(amb, "dou-inlabs")
    v = consulta(
        banco,
        """SELECT v.motivo, o.chave_canonica AS origem, d.chave_canonica AS destino FROM coleta.vinculo v
                           JOIN coleta.item o ON o.id = v.item_origem_id
                           JOIN coleta.item d ON d.id = v.item_destino_id""",
    )
    assert v == [
        {"motivo": "sancao", "origem": "proposicao-camara:PLP-108/2024", "destino": "lei-complementar:227/2026"}
    ]
    pend = {p["chave_canonica"] for p in consulta(banco, "SELECT * FROM coleta.item_pendente_ato_oficial")}
    assert "proposicao-camara:PLP-108/2024" not in pend


def _senado(servidor, materia, movimentacao):
    s = servidor("127.0.0.2")
    s.definir("/robots.txt", "")
    s.definir(
        "/dadosabertos/materia/pesquisa/lista.json", _j({"PesquisaBasicaMateria": {"Materias": {"Materia": [materia]}}})
    )
    s.definir(f"/dadosabertos/materia/movimentacoes/{materia.get('Codigo', 0)}.json", _j(movimentacao))
    return s


def test_materia_do_senado_vira_ocorrencia_do_item_da_camara(banco, servidor, tmp_path):
    c = _camara(servidor, _tram((1, "2026-11-01T10:00", "Apresentação", "Apresentado")))
    _fonte_camara(banco, c)
    materia = {
        "Codigo": "170001",
        "Sigla": "PLP",
        "Numero": "108",
        "Ano": "2024",
        "Ementa": "Institui o Comitê Gestor do IBS e altera a LC 214/2025.",
    }
    mov = {
        "MovimentacaoMateria": {
            "Materia": {
                "IdentificacaoMateria": {"SiglaSubtipoMateria": "PLP", "NumeroMateria": "108", "AnoMateria": "2024"},
                "CasaIniciadora": {"Sigla": "CD", "SiglaTipo": "PLP", "Numero": "108", "Ano": "2024"},
                "Informes": [
                    {
                        "Codigo": "1",
                        "Data": "2026-11-21",
                        "Descricao": "Recebido do Câmara dos Deputados",
                        "Situacao": {"Descricao": "Aguardando leitura"},
                    }
                ],
            }
        }
    }
    s = _senado(servidor, materia, mov)
    fonte(
        banco,
        "senado-materias",
        "api_legislativo",
        s.url("/dadosabertos"),
        papel="complementar",
        diaria_apos="07:00",
        intervalo=None,
        parametros={"casa": "senado"},
    )
    amb = ambiente(banco, tmp_path, relogio=RelogioFalso(ONZE_SP))
    executor.executar(amb, "camara-proposicoes")
    r = executor.executar(amb, "senado-materias")
    assert r.itens_novos == 0
    oc = consulta(
        banco,
        """SELECT o.fonte_codigo, i.chave_canonica FROM coleta.ocorrencia o
                            JOIN coleta.item i ON i.id = o.item_id WHERE i.chave_canonica LIKE '%%PLP-108%%'
                            ORDER BY o.id""",
    )
    assert [o["fonte_codigo"] for o in oc] == ["camara-proposicoes", "senado-materias"]
    # segunda execução reconhece a matéria já acompanhada
    assert executor.executar(amb, "senado-materias").itens_novos == 0


def test_senado_sem_campos_obrigatorios_e_falha(banco, servidor, tmp_path):
    s = _senado(servidor, {"Codigo": "170002", "Sigla": "PLP", "Ano": "2024"}, {})
    fonte(
        banco,
        "senado-materias",
        "api_legislativo",
        s.url("/dadosabertos"),
        papel="complementar",
        diaria_apos="07:00",
        intervalo=None,
        parametros={"casa": "senado"},
    )
    r = executor.executar(ambiente(banco, tmp_path, relogio=RelogioFalso(ONZE_SP)), "senado-materias")
    assert (r.resultado, r.tipo_falha) == ("falha", "formato_invalido")
    assert consulta(banco, "SELECT tipo FROM nucleo.evento")[0]["tipo"] == "coleta.falha"
    assert consulta(banco, "SELECT estado FROM coleta.saude_em(%s)", ONZE_SP)[0]["estado"] == "com_falha"
