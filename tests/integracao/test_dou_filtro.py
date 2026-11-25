"""D001-07 e D001-15: todas as seções, filtro em duas etapas, ZIP arquivado e refiltragem."""

from datetime import UTC, date, datetime

from painel.coleta import catalogo, executor, refiltragem
from painel.nucleo import banco as nbanco
from painel.nucleo.tempo import RelogioFalso
from tests.integracao import inlabs_aux as ia
from tests.integracao.coleta_aux import ambiente, consulta, fonte

ONZE_SP = datetime(2026, 11, 25, 14, tzinfo=UTC)


def _fonte(banco, s, **extra):
    fonte(banco, "dou-inlabs", "inlabs", s.base, parametros={"url_base": s.base, **extra}, intervalo="1 hour")


def test_secao3_so_com_termo_forte_e_zip_arquivado_com_contagens(banco, servidor, tmp_path):
    s = ia.montar(
        servidor,
        "2026-11-25",
        "resolucao_cgibs_5.xml",
        "portaria_irrelevante.xml",
        outras={"DO3": ("do3_cbs_fraco.xml", "do3_lc214_forte.xml")},
    )
    _fonte(banco, s)
    amb = ambiente(banco, tmp_path, relogio=RelogioFalso(ONZE_SP), segredos=ia.segredos())
    r = executor.executar(amb, "dou-inlabs")
    assert r.itens_novos == 2
    titulos = sorted(i["titulo"] for i in consulta(banco, "SELECT titulo FROM coleta.item"))
    assert titulos == ["AVISO DE CONSULTA PÚBLICA SUFRAMA Nº 4/2026", "RESOLUÇÃO CGIBS Nº 5, DE 12 DE MARÇO DE 2026"]
    ed = {e["secao"]: e for e in consulta(banco, "SELECT * FROM coleta.inlabs_edicao")}
    assert set(ed) == {"DO1", "DO2", "DO3"}
    assert (ed["DO1"]["total_materias"], ed["DO1"]["etapa1"], ed["DO1"]["etapa2"]) == (2, 2, 1)
    assert (ed["DO3"]["total_materias"], ed["DO3"]["etapa1"], ed["DO3"]["etapa2"]) == (2, 1, 1)
    for e in ed.values():
        assert amb.armazenamento.verificar(e["zip_sha256"])  # todo ZIP guardado, mesmo sem casamento
    oc = consulta(banco, "SELECT metadados FROM coleta.ocorrencia WHERE url LIKE '%%DO3%%'")[0]["metadados"]
    assert oc["termo_forte"] is True and oc["orgao_prioritario"] is True and oc["pontuacao"] >= 5


def test_refiltrar_periodo_passado_entra_como_linha_de_base(banco, servidor, tmp_path):
    s = ia.montar(servidor, "2026-11-25", "resolucao_cgibs_5.xml", "do1_imposto_seletivo.xml")
    _fonte(banco, s, termos=["IBS", "CBS", "Comitê Gestor"])  # lista antiga, sem "Imposto Seletivo"
    amb = ambiente(banco, tmp_path, relogio=RelogioFalso(ONZE_SP), segredos=ia.segredos())
    # 2ª coleta para que a 1ª (linha de base da fonte) não confunda o teste
    executor.executar(amb, "dou-inlabs")
    assert consulta(banco, "SELECT count(*) AS n FROM coleta.item")[0]["n"] == 1
    # o time tributário amplia a lista (nova versão da fonte, com auditoria)
    with nbanco.conectar(banco.url_app) as con:
        vig = con.execute("SELECT * FROM coleta.fonte_vigente").fetchone()
        novo = catalogo._estado(vig)
        novo["parametros"] = dict(vig["parametros"]) | {"termos": ["IBS", "CBS", "Comitê Gestor", "Imposto Seletivo"]}
        catalogo.registrar_versao(con, "dou-inlabs", novo, ator="bianca", justificativa="inclui IS", origem="interface")
        con.commit()
    requisicoes = len(s.requisicoes)
    r = refiltragem.refiltrar(
        amb, "dou-inlabs", date(2026, 11, 1), date(2026, 11, 30), ator="bianca", justificativa="nova lista de termos"
    )
    assert r["itens_novos"] == 1 and len(s.requisicoes) == requisicoes  # nenhum acesso ao INLABS
    novo_item = consulta(banco, "SELECT * FROM coleta.item WHERE titulo LIKE 'PORTARIA MF%%'")[0]
    assert novo_item["linha_de_base"] is True
    ev = consulta(banco, "SELECT payload FROM nucleo.evento WHERE tipo = 'coleta.item_criado' ORDER BY id DESC LIMIT 1")
    assert ev[0]["payload"]["linha_de_base"] is True
    # a refiltragem preserva o controle das edições: a próxima coleta do dia não baixa de novo
    executor.executar(amb, "dou-inlabs")
    assert len(s.requisicoes) == requisicoes
