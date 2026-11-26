"""Edição do Perfil Fiscal: nova versão N+1 (CA003-02 no serviço, 03, 04, 16; D003-13)."""

from __future__ import annotations

import psycopg
import pytest
from psycopg.types.json import Jsonb

from painel.referencia import perfil
from painel.referencia.acesso import AcessoNegado
from tests.integracao.perfil_aux import ADMS, conectar, consulta, documento_v0, semear


def _editar(banco, doc, *, numero_base=0, ator="bianca", justificativa="Inclui sinistro em seguros"):
    with conectar(banco) as con:
        return perfil.nova_versao(
            con, doc, numero_base=numero_base, ator=ator, justificativa=justificativa, administradoras=ADMS
        )


def _com_seguros_ampliado() -> dict:
    doc = documento_v0()
    seguros = next(x for x in doc["exclusoes"] if x["codigo"] == "seguros")
    seguros["palavras_chave"].append("sinistro")
    return doc


def _versoes(banco) -> int:
    return consulta(banco, "SELECT count(*) AS n FROM referencia.perfil_versao")[0]["n"]


def test_nova_versao_n_mais_1_com_auditoria_evento_e_leitor(banco):  # CA003-03
    semear(banco)
    doc = _com_seguros_ampliado()
    assert _editar(banco, doc) == 1
    with conectar(banco) as con:
        pv = perfil.LeitorPerfil().vigente(con)
        v0 = perfil.LeitorPerfil().versao(con, 0)
    assert pv.numero == 1 and "sinistro" in pv.exclusoes["seguros"].palavras_chave
    assert "sinistro" not in v0.exclusoes["seguros"].palavras_chave
    v = consulta(
        banco,
        """SELECT n.origem, n.autor, n.justificativa, n.conteudo, a.numero AS anterior
           FROM referencia.perfil_versao n JOIN referencia.perfil_versao a ON a.id = n.versao_anterior_id
           WHERE n.numero = 1""",
    )[0]
    assert (v["origem"], v["autor"], v["justificativa"], v["anterior"]) == (
        "humano",
        "bianca",
        "Inclui sinistro em seguros",
        0,
    )
    aud = consulta(
        banco,
        "SELECT ator, tipo_ator, operacao, antes, depois, justificativa FROM nucleo.auditoria "
        "WHERE entidade = 'referencia.perfil' AND operacao = 'nova_versao'",
    )
    assert len(aud) == 1
    conteudo_v0 = consulta(banco, "SELECT conteudo FROM referencia.perfil_versao WHERE numero = 0")[0]["conteudo"]
    assert aud[0]["antes"] == conteudo_v0 and aud[0]["depois"] == v["conteudo"]
    assert (aud[0]["ator"], aud[0]["tipo_ator"], aud[0]["justificativa"]) == (
        "bianca",
        "pessoa",
        "Inclui sinistro em seguros",
    )
    ev = consulta(banco, "SELECT payload FROM nucleo.evento WHERE tipo = 'perfil.nova_versao' ORDER BY id")[-1]
    assert ev["payload"] == {
        "numero": 1,
        "numero_anterior": 0,
        "sha256": pv.sha256,
        "secoes_alteradas": ["exclusoes"],
    }


def test_numero_base_antigo_e_recusado(banco):  # CA003-03 (concorrência otimista)
    semear(banco)
    _editar(banco, _com_seguros_ampliado())
    outro = documento_v0()
    outro["trilha_zona_franca"]["termos"].append("Suframa — PPB")
    with pytest.raises(perfil.ConflitoDeVersao, match="Outra pessoa salvou uma versão mais nova"):
        _editar(banco, outro, numero_base=0, ator="katiane")
    assert _versoes(banco) == 2


def test_edicao_invalida_nao_muda_a_vigente_nem_audita(banco):  # CA003-04
    semear(banco)
    doc = documento_v0()
    del doc["empresa"]["regime"]
    with pytest.raises(perfil.PerfilInvalido) as erro:
        _editar(banco, doc)
    assert "empresa.regime: campo obrigatório ausente" in erro.value.erros
    assert _versoes(banco) == 1
    assert consulta(banco, "SELECT count(*) AS n FROM nucleo.auditoria WHERE tipo_ator = 'pessoa'")[0]["n"] == 0


def test_tema_removido_e_recusado_e_desativado_e_aceito(banco):  # CA003-04, D003-13
    semear(banco)
    doc = documento_v0()
    doc["temas"] = [t for t in doc["temas"] if t["codigo"] != "notas_de_debito"]
    with pytest.raises(perfil.PerfilInvalido) as erro:
        _editar(banco, doc)
    assert erro.value.erros == [
        "temas: o tema 'notas_de_debito' não pode ser removido; desative-o com ativo: false (D003-13)"
    ]
    doc = documento_v0()
    next(t for t in doc["temas"] if t["codigo"] == "notas_de_debito")["ativo"] = False
    assert _editar(banco, doc, justificativa="Notas de débito fora do foco") == 1
    with conectar(banco) as con:
        pv = perfil.LeitorPerfil().vigente(con)
        assert "notas_de_debito" not in pv.temas and len(pv.temas) == 12
        assert "notas_de_debito" in {t.codigo for t in perfil.documento(con).temas}
        assert "notas_de_debito" not in pv.para_regras().codigos


@pytest.mark.parametrize("justificativa", ["", "   "])
def test_edicao_sem_justificativa_e_recusada(banco, justificativa):  # CA003-16
    semear(banco)
    with pytest.raises(perfil.PerfilInvalido, match="informe a justificativa"):
        _editar(banco, _com_seguros_ampliado(), justificativa=justificativa)
    assert _versoes(banco) == 1


def test_check_do_banco_recusa_versao_sem_justificativa(banco):  # CA003-16 (defesa em profundidade)
    semear(banco)
    with conectar(banco) as con, pytest.raises(psycopg.errors.CheckViolation):
        con.execute(
            """INSERT INTO referencia.perfil_versao (numero, versao_anterior_id, formato_versao, conteudo,
                 conteudo_sha256, origem, autor, justificativa)
               SELECT 1, id, 1, %s, conteudo_sha256, 'humano', 'bianca', '  ' FROM referencia.perfil_versao""",
            (Jsonb({}),),
        )


def test_ator_fora_da_lista_e_recusado_e_auditado(banco):  # CA003-02 no serviço
    semear(banco)
    with pytest.raises(AcessoNegado):
        _editar(banco, _com_seguros_ampliado(), ator="leitora")
    assert _versoes(banco) == 1
    aud = consulta(banco, "SELECT ator, operacao, entidade_id FROM nucleo.auditoria WHERE operacao = 'acesso_negado'")
    assert aud == [{"ator": "leitora", "operacao": "acesso_negado", "entidade_id": "editar o Perfil Fiscal"}]


def test_lista_de_administradoras_vem_do_ambiente(banco, monkeypatch):
    semear(banco)
    monkeypatch.setenv("PAINEL_ADMINISTRADORAS", "Katiane")
    with conectar(banco) as con:
        assert perfil.nova_versao(con, _com_seguros_ampliado(), numero_base=0, ator="katiane", justificativa="x") == 1


def test_documento_igual_ao_vigente_e_recusado(banco):
    semear(banco)
    with pytest.raises(perfil.PerfilInvalido, match="nenhuma alteração"):
        _editar(banco, documento_v0())


def test_sem_perfil_semeado_a_edicao_falha_alto(banco):
    with pytest.raises(perfil.PerfilAusente):
        _editar(banco, documento_v0())


def test_versao_inexistente(banco):
    semear(banco)
    with conectar(banco) as con, pytest.raises(perfil.PerfilAusente, match="versão 5"):
        perfil.LeitorPerfil().versao(con, 5)


def test_edicao_recusa_documento_no_ator_ou_na_justificativa(banco):
    from painel.referencia.acesso import TextoLivreRecusado
    from tests.apoio import gerar_cnpj

    semear(banco)
    doc_cnpj = gerar_cnpj.gerar(1, semente=4)[0]
    with pytest.raises(TextoLivreRecusado) as erro:
        _editar(banco, _com_seguros_ampliado(), justificativa=f"Pedido do cliente {doc_cnpj}")
    assert doc_cnpj not in str(erro.value)
    with pytest.raises(TextoLivreRecusado):
        _editar(banco, _com_seguros_ampliado(), ator="529.982.247-25")
    with pytest.raises(TextoLivreRecusado, match="limite é 1000"):
        _editar(banco, _com_seguros_ampliado(), justificativa="z" * 1001)
    assert _versoes(banco) == 1
    assert consulta(banco, "SELECT * FROM nucleo.auditoria WHERE operacao = 'acesso_negado'") == []
