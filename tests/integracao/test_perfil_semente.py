"""Semente da versão 0 (CA003-01, CA003-05, D003-10, ADR-31)."""

from __future__ import annotations

import pytest

from painel.referencia import perfil, semente
from tests.integracao.perfil_aux import CONFIG, conectar, consulta, copiar_config, semear


def test_semente_cria_versao_0_com_temas_exclusoes_e_termos(banco):  # CA003-01
    r = semear(banco)
    assert r == {
        "perfil": "criado",
        "mapa": "criado",
        "perfil_numero": 0,
        "mapa_revisao": 4,
        "aprovado_pelo_fiscal": False,
    }
    with conectar(banco) as con:
        pv = perfil.LeitorPerfil().vigente(con)
        doc = perfil.documento(con)
    assert pv.numero == 0 and pv.aprovado_pelo_fiscal is False
    assert len(pv.temas) == 13 and "split_payment" in pv.temas and "cclasstrib" in pv.temas
    assert {"combustiveis", "seguros", "bebidas_tabaco"} <= set(pv.exclusoes)
    assert "Zona Franca de Manaus" in pv.termos_zona_franca
    assert pv.sha256 == perfil.sha256(semente.carregar_perfil(CONFIG))
    assert doc == semente.carregar_perfil(CONFIG)
    linha = consulta(banco, "SELECT origem, autor, versao_anterior_id FROM referencia.perfil_versao")
    assert linha == [{"origem": "semente", "autor": "semente", "versao_anterior_id": None}]
    aud = consulta(
        banco,
        "SELECT tipo_ator, operacao FROM nucleo.auditoria WHERE entidade = 'referencia.perfil'",
    )
    assert aud == [{"tipo_ator": "sistema", "operacao": "semente"}]
    ev = consulta(banco, "SELECT payload FROM nucleo.evento WHERE tipo = 'perfil.nova_versao'")
    assert ev[0]["payload"]["numero"] == 0 and ev[0]["payload"]["numero_anterior"] is None


def test_segunda_execucao_nao_cria_nada(banco):  # CA003-01
    semear(banco)
    antes = consulta(banco, "SELECT count(*) AS n FROM nucleo.auditoria")[0]["n"]
    r = semear(banco)
    assert (r["perfil"], r["mapa"], r["mapa_revisao"]) == ("existente", "existente", 4)
    assert consulta(banco, "SELECT count(*) AS n FROM referencia.perfil_versao")[0]["n"] == 1
    assert consulta(banco, "SELECT count(*) AS n FROM referencia.beneficio")[0]["n"] == 4
    assert consulta(banco, "SELECT count(*) AS n FROM nucleo.auditoria")[0]["n"] == antes


def test_yaml_do_perfil_alterado_depois_de_aplicado_e_recusado(banco, tmp_path):  # CA003-01
    raiz = copiar_config(tmp_path / "config")
    semear(banco, raiz=raiz)
    arq = raiz / semente.ARQUIVO_PERFIL
    arq.write_text(arq.read_text(encoding="utf-8").replace("- tabaco\n", "- tabaco\n      - charutos\n"), "utf-8")
    with pytest.raises(semente.SementeRecusada, match="mudou depois de aplicado"):
        semear(banco, raiz=raiz)
    assert consulta(banco, "SELECT count(*) AS n FROM referencia.perfil_versao")[0]["n"] == 1


def test_comentario_no_yaml_nao_conta_como_alteracao(banco, tmp_path):
    raiz = copiar_config(tmp_path / "config")
    semear(banco, raiz=raiz)
    arq = raiz / semente.ARQUIVO_PERFIL
    arq.write_text("# revisado\n" + arq.read_text(encoding="utf-8"), "utf-8")
    assert semear(banco, raiz=raiz)["perfil"] == "existente"


def test_yaml_do_mapa_alterado_depois_de_aplicado_e_recusado(banco, tmp_path):
    raiz = copiar_config(tmp_path / "config")
    semear(banco, raiz=raiz)
    arq = raiz / semente.ARQUIVO_MAPA
    arq.write_text(arq.read_text(encoding="utf-8").replace("[AM, AC, RO, RR]", "[AM, AC, RO, RR, AP]", 1), "utf-8")
    with pytest.raises(semente.SementeRecusada, match="mapa_beneficios"):
        semear(banco, raiz=raiz)


def test_producao_recusa_perfil_sem_aprovacao_do_fiscal(banco, tmp_path):  # D003-10
    with pytest.raises(semente.SementeRecusada, match="aprovado_pelo_fiscal: false"):
        semear(banco, producao=True)
    assert consulta(banco, "SELECT count(*) AS n FROM referencia.perfil_versao")[0]["n"] == 0
    assert consulta(banco, "SELECT count(*) AS n FROM referencia.beneficio")[0]["n"] == 0
    raiz = copiar_config(tmp_path / "config")
    arq = raiz / semente.ARQUIVO_PERFIL
    arq.write_text(arq.read_text(encoding="utf-8").replace("aprovado_pelo_fiscal: false", "aprovado_pelo_fiscal: true"))
    assert semear(banco, producao=True, raiz=raiz)["aprovado_pelo_fiscal"] is True


def test_semente_invalida_nao_grava_nada(banco, tmp_path):
    raiz = copiar_config(tmp_path / "config")
    arq = raiz / semente.ARQUIVO_PERFIL
    arq.write_text(arq.read_text(encoding="utf-8").replace("  regime: lucro_real\n", ""), "utf-8")
    with pytest.raises(semente.SementeInvalida, match=r"empresa\.regime: campo obrigatório ausente"):
        semear(banco, raiz=raiz)
    assert consulta(banco, "SELECT count(*) AS n FROM referencia.perfil_versao")[0]["n"] == 0


def test_mapa_versao_0(banco):  # CA003-05
    from painel.referencia import mapa

    semear(banco)
    with conectar(banco) as con:
        m = mapa.mapa_vigente(con)
    assert m.revisao == 4
    assert sorted(b.tributo for b in m.beneficios) == ["Cofins", "ICMS", "IPI", "PIS"]
    for b in m.beneficios:
        assert b.regiao == ("AM", "AC", "RO", "RR")
        assert (b.status, b.base_legal, b.substituido_por) == ("em_duvida", "a preencher pelo fiscal", None)
    vig = consulta(banco, "SELECT DISTINCT origem_beneficio, origem FROM referencia.beneficio_vigente")
    assert vig == [{"origem_beneficio": "semente", "origem": "semente"}]


def test_sem_perfil_o_leitor_falha_alto(banco):
    with conectar(banco) as con, pytest.raises(perfil.PerfilAusente, match="semear"):
        perfil.LeitorPerfil().vigente(con)
