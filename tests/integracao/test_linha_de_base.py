"""D001-14: linha de base — evento de conclusão, alteração posterior e refazer."""

from datetime import timedelta

from painel.coleta import executor, persistencia
from painel.nucleo import banco as nbanco
from tests.integracao.coleta_aux import ambiente, consulta, fixture, fonte
from tests.servidor_falso import RespostaFalsa

PARAMS = {"seletor_conteudo": "main", "regra_chave": "ato", "filtro_link": r"\.pdf$"}


def _montar(servidor):
    s = servidor()
    s.definir("/robots.txt", "")
    s.definir("/resolucoes", fixture("portais/cgibs_resolucoes_v1.html"))
    s.definir("/arquivos/resolucao-cgibs-4-2026.pdf", b"%PDF 4")
    s.definir("/arquivos/resolucao-cgibs-5-2026.pdf", b"%PDF 5")
    s.definir("/arquivos/resolucao-cgibs-6-2026.pdf", b"%PDF 6")
    return s


def test_conclusao_uma_vez_e_alteracao_posterior_nao_e_linha_de_base(banco, servidor, tmp_path):
    s = _montar(servidor)
    fonte(banco, "cgibs-resolucoes", "html", s.url("/resolucoes"), parametros=PARAMS)
    amb = ambiente(banco, tmp_path)
    executor.executar(amb, "cgibs-resolucoes")
    executor.executar(amb, "cgibs-resolucoes")
    conc = consulta(banco, "SELECT payload FROM nucleo.evento WHERE tipo = 'coleta.linha_de_base_concluida'")
    assert [c["payload"]["itens"] for c in conc] == [2]
    v1 = consulta(banco, "SELECT payload FROM nucleo.evento WHERE tipo = 'coleta.documento_nova_versao'")
    assert all(v["payload"]["linha_de_base"] is True for v in v1)
    # o PDF de um item da linha de base muda depois: evento normal (sem marca de linha de base)
    s.definir("/arquivos/resolucao-cgibs-5-2026.pdf", RespostaFalsa(200, b"%PDF 5 retificada"))
    amb.relogio.avancar(timedelta(hours=25))
    executor.executar(amb, "cgibs-resolucoes")
    ult = consulta(
        banco, "SELECT payload FROM nucleo.evento WHERE tipo = 'coleta.documento_nova_versao' ORDER BY id DESC LIMIT 1"
    )[0]["payload"]
    assert ult["sha256_anterior"] is not None and ult["linha_de_base"] is False


def test_refazer_linha_de_base_sem_alerta_em_massa(banco, servidor, tmp_path):
    s = _montar(servidor)
    fonte(banco, "cgibs-resolucoes", "html", s.url("/resolucoes"), parametros=PARAMS)
    amb = ambiente(banco, tmp_path)
    executor.executar(amb, "cgibs-resolucoes")
    # layout mudou e a identificação quebrou; a equipe ajusta e pede para refazer a base
    s.definir("/resolucoes", fixture("portais/cgibs_resolucoes_v2.html"))
    with nbanco.conectar(banco.url_app) as con:
        persistencia.refazer_linha_de_base(
            con,
            "cgibs-resolucoes",
            ator="kaike",
            justificativa="layout novo",
            agora=amb.relogio.agora() + timedelta(minutes=1),
        )
    amb.relogio.avancar(timedelta(minutes=2))
    r = executor.executar(amb, "cgibs-resolucoes")
    assert r.itens_novos == 1  # só a resolução 6 é nova; as conhecidas não são recriadas
    novo = consulta(banco, "SELECT linha_de_base FROM coleta.item WHERE chave_canonica = 'resolucao-cgibs:6/2026'")
    assert novo[0]["linha_de_base"] is True
    conc = consulta(
        banco, "SELECT payload FROM nucleo.evento WHERE tipo = 'coleta.linha_de_base_concluida' ORDER BY id"
    )
    assert [c["payload"]["refeita"] for c in conc] == [False, True]
    assert consulta(banco, "SELECT operacao FROM nucleo.auditoria")[0]["operacao"] == "refazer_linha_de_base"
