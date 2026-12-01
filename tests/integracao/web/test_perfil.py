"""Telas do Perfil Fiscal (003-T11; CA003-02, CA003-03, CA003-16): ver, versões e edição por seção."""

from __future__ import annotations

import pytest

from tests.integracao.perfil_aux import consulta, documento_v0, semear
from tests.integracao.web.apoio_003 import cliente_003, negados


@pytest.fixture
def ana(banco, tmp_path):
    semear(banco)
    return cliente_003(banco, tmp_path)


def _versoes(banco) -> list[dict]:
    return consulta(
        banco, "SELECT numero, origem, autor, justificativa, conteudo FROM referencia.perfil_versao ORDER BY numero"
    )


def _form_exclusoes(doc: dict, **extra) -> dict:
    form = {"numero_base": "0"}
    for i, x in enumerate(doc["exclusoes"]):
        form[f"exclusoes-{i}-codigo"] = x["codigo"]
        form[f"exclusoes-{i}-nome"] = x["nome"]
        form[f"exclusoes-{i}-palavras_chave"] = "\n".join(x["palavras_chave"])
    form.update(extra)
    return form


def test_ver_perfil_e_versoes(banco, ana):
    pagina = ana.get("/perfil")
    assert pagina.status_code == 200, pagina.text
    assert "Perfil Fiscal" in pagina.text and "/perfil/editar/exclusoes" in pagina.text
    assert ana.get("/perfil/versoes/0").status_code == 200
    assert ana.get("/perfil/versoes/9").status_code == 404
    assert ana.get("/perfil/versoes/abc").status_code == 404
    assert ana.get("/perfil/editar/temas").status_code == 200
    assert ana.get("/perfil/editar/empresa").status_code == 404  # empresa e operações: só leitura


def test_leitura_nao_edita_e_fica_auditado(banco, tmp_path):  # CA003-02
    semear(banco)
    leo = cliente_003(banco, tmp_path, "leo")
    assert leo.get("/perfil").status_code == 200
    assert "/perfil/editar/" not in leo.get("/perfil").text
    assert leo.get("/perfil/editar/exclusoes").status_code == 403
    doc = documento_v0()
    resposta = leo.enviar("/perfil/editar/exclusoes", _form_exclusoes(doc, justificativa="tentativa de leitura"))
    assert resposta.status_code == 403
    assert [v["numero"] for v in _versoes(banco)] == [0]
    rotas = {a["entidade_id"] for a in negados(banco, "leo")}
    assert "POST /perfil/editar/{secao}" in rotas and "GET /perfil/editar/{secao}" in rotas


def test_edicao_de_exclusao_com_justificativa(banco, ana):  # CA003-03
    doc = documento_v0()
    form = _form_exclusoes(doc, justificativa="Fiscal pediu incluir sinônimo")
    form["exclusoes-0-palavras_chave"] += "\ntermo novo de exclusao"
    resposta = ana.enviar("/perfil/editar/exclusoes", form)
    assert resposta.status_code == 303, resposta.text
    assert resposta.headers["location"] == "/perfil?msg=nova_versao"
    v0, v1 = _versoes(banco)
    assert v1["numero"] == 1 and v1["origem"] == "humano" and v1["autor"] == "ana"
    assert v1["justificativa"] == "Fiscal pediu incluir sinônimo"
    assert v1["conteudo"]["exclusoes"][0]["palavras_chave"][-1] == "termo novo de exclusao"
    assert v1["conteudo"]["temas"] == v0["conteudo"]["temas"]  # só a seção enviada muda
    [aud] = consulta(banco, "SELECT ator, origem, justificativa FROM nucleo.auditoria WHERE operacao = 'nova_versao'")
    assert aud == {"ator": "ana", "origem": "web", "justificativa": "Fiscal pediu incluir sinônimo"}
    seguinte = ana.get("/perfil?msg=nova_versao")
    assert "Nova versão registrada" in seguinte.text
    versao = ana.get("/perfil/versoes/1")
    assert versao.status_code == 200 and "Lista de exclusão" in versao.text


def test_edicao_sem_justificativa_e_recusada(banco, ana):  # CA003-16
    doc = documento_v0()
    form = _form_exclusoes(doc, justificativa="   ")
    form["exclusoes-0-nome"] = "Nome alterado"
    resposta = ana.enviar("/perfil/editar/exclusoes", form)
    assert resposta.status_code == 422
    assert "Informe a justificativa" in resposta.text
    assert "Nome alterado" in resposta.text  # o formulário volta preenchido
    longa = ana.enviar("/perfil/editar/exclusoes", form | {"justificativa": "x" * 1001})
    assert longa.status_code == 422 and "limite é 1000" in longa.text
    assert [v["numero"] for v in _versoes(banco)] == [0]


def test_remover_e_acrescentar_exclusao(banco, ana):
    doc = documento_v0()
    form = _form_exclusoes(
        doc,
        justificativa="Troca de exclusão",
        **{
            "exclusoes-0-remover": "true",
            "exclusoes-nova-codigo": "seguros_demo",
            "exclusoes-nova-nome": "Seguros (demo)",
            "exclusoes-nova-palavras_chave": "apólice de seguro\nsinistro",
        },
    )
    assert ana.enviar("/perfil/editar/exclusoes", form).status_code == 303
    codigos = [x["codigo"] for x in _versoes(banco)[1]["conteudo"]["exclusoes"]]
    assert doc["exclusoes"][0]["codigo"] not in codigos and codigos[-1] == "seguros_demo"


def test_erro_do_perfil_vai_para_o_campo(banco, ana):
    doc = documento_v0()
    form = _form_exclusoes(
        doc,
        justificativa="Exclusão nova sem palavras",
        **{"exclusoes-nova-codigo": "Codigo Invalido", "exclusoes-nova-nome": "X"},
    )
    resposta = ana.enviar("/perfil/editar/exclusoes", form)
    assert resposta.status_code == 422
    assert 'id="exclusoes-nova-palavras_chave-erro"' in resposta.text
    assert 'id="exclusoes-nova-codigo-erro"' in resposta.text
    assert len(_versoes(banco)) == 1


def test_temas_e_trilha(banco, ana):
    doc = documento_v0()
    form = {"numero_base": "0", "justificativa": "Desativa um tema"}
    for i, t in enumerate(doc["temas"]):
        if i > 0 and t.get("ativo", True):
            form[f"tema-{t['codigo']}-ativo"] = "true"
        form[f"tema-{t['codigo']}-palavras_chave"] = "\n".join(t["palavras_chave"])
    assert ana.enviar("/perfil/editar/temas", form).status_code == 303
    v1 = _versoes(banco)[1]["conteudo"]
    assert v1["temas"][0]["ativo"] is False and len(v1["temas"]) == len(doc["temas"])

    # tema sem palavra-chave: erro no campo do tema
    form = form | {"numero_base": "1", f"tema-{doc['temas'][1]['codigo']}-palavras_chave": " "}
    resposta = ana.enviar("/perfil/editar/temas", form)
    assert resposta.status_code == 422
    assert f'id="tema-{doc["temas"][1]["codigo"]}-palavras_chave-erro"' in resposta.text

    termos = "\n".join([*doc["trilha_zona_franca"]["termos"], "área de livre comércio demo"])
    ok = ana.enviar(
        "/perfil/editar/trilha_zona_franca", {"numero_base": "1", "termos": termos, "justificativa": "Termo novo"}
    )
    assert ok.status_code == 303
    assert _versoes(banco)[2]["conteudo"]["trilha_zona_franca"]["termos"][-1] == "área de livre comércio demo"


def test_conflito_de_versao(banco, ana):
    doc = documento_v0()
    primeira = _form_exclusoes(doc, justificativa="Primeira edição")
    primeira["exclusoes-0-nome"] = "Primeiro nome"
    assert ana.enviar("/perfil/editar/exclusoes", primeira).status_code == 303
    segunda = _form_exclusoes(doc, justificativa="Edição sobre versão antiga")  # numero_base = 0
    segunda["exclusoes-0-nome"] = "Segundo nome"
    resposta = ana.enviar("/perfil/editar/exclusoes", segunda)
    assert resposta.status_code == 409 and "Recarregue" in resposta.text
    assert len(_versoes(banco)) == 2
