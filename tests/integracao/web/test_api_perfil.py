"""API do Perfil Fiscal (003; CA003-02, CA003-03, CA003-16): leitura, versões e edição por seção em JSON, com as
mesmas regras da tela (`test_perfil.py`): permissão (leitura × administradora), CSRF no cabeçalho, 409 por
`numero_base`, 422 com `campos` no caminho do corpo."""

from __future__ import annotations

from pathlib import Path

import pytest

from painel.nucleo.arquivos import Armazenamento
from painel.web.api import esquemas
from tests.apoio.web import URL_BASE, ClienteWeb, app_de_teste
from tests.integracao.perfil_aux import consulta, documento_v0, semear
from tests.integracao.web.apoio_003 import negados

# PRESUMIDO(fis-d003-justificativa-10): o mínimo de 10 caracteres da 004/006 vale também para a 003
MSG_MINIMO = "A justificativa precisa de pelo menos 10 caracteres."


def _cliente(banco, tmp_path: Path, usuario: str = "ana") -> ClienteWeb:
    app = app_de_teste(banco.url_app)
    app.state.armazenamento = Armazenamento(tmp_path / "arquivos")
    c = ClienteWeb(app)
    assert c.entrar(usuario).status_code in (200, 303)
    return c


def _post(c: ClienteWeb, url: str, corpo: dict, *, csrf: bool = True):
    cabecalhos = {"Origin": URL_BASE}
    if csrf:
        cabecalhos["X-CSRF-Token"] = c.csrf_token
    return c.post(url, json=corpo, headers=cabecalhos)


@pytest.fixture
def ana(banco, tmp_path):
    semear(banco)
    return _cliente(banco, tmp_path)


def _versoes(banco) -> list[dict]:
    return consulta(
        banco, "SELECT numero, origem, autor, justificativa, conteudo FROM referencia.perfil_versao ORDER BY numero"
    )


def _exclusoes(doc: dict) -> list[dict]:
    return [
        {"codigo": x["codigo"], "nome": x["nome"], "palavras_chave": list(x["palavras_chave"])}
        for x in doc["exclusoes"]
    ]


def _temas(doc: dict) -> list[dict]:
    return [
        {"codigo": t["codigo"], "ativo": t.get("ativo", True), "palavras_chave": list(t["palavras_chave"])}
        for t in doc["temas"]
    ]


def test_ver_perfil_e_versoes(banco, ana):
    r = ana.get("/api/perfil")
    assert r.status_code == 200, r.text
    p = esquemas.PaginaPerfil.model_validate(r.json())
    doc = documento_v0()
    assert [t.codigo for t in p.documento.temas] == [t["codigo"] for t in doc["temas"]]
    assert p.vigente is not None and p.vigente.numero == 0
    assert [v.numero for v in p.versoes] == [0] and p.versoes[0].vigente and p.versoes[0].href == "/perfil/versoes/0"
    assert p.pode_editar is True and p.secoes_editaveis == ["temas", "exclusoes", "trilha_zona_franca"]
    assert p.rotulos.secoes["exclusoes"] == "Lista de exclusão" and p.rotulos.regimes["lucro_real"] == "Lucro Real"
    assert p.rotulos.documentos["nfse"] == "NFS-e" and p.rotulos.origens["sistema"] == "Sistema"
    assert {x.id for x in p.presumidos} == {"003-d010-perfil", "003-d004-exclusoes"}
    v0 = ana.get("/api/perfil/versoes/0")
    assert v0.status_code == 200
    assert v0.json()["numero"] == 0 and "temas" in v0.json()["secoes_alteradas"]  # v0: tudo novo
    assert ana.get("/api/perfil/versoes/9").json()["erro"] == "nao_encontrado"
    assert ana.get("/api/perfil/versoes/abc").status_code == 404
    corpo = {"numero_base": 0, "justificativa": "Motivo teste", "termos": ["a"]}
    assert _post(ana, "/api/perfil/secoes/empresa", corpo).status_code == 404  # empresa e operações: só leitura


def test_leitura_nao_edita_e_fica_auditado(banco, tmp_path):  # CA003-02
    semear(banco)
    leo = _cliente(banco, tmp_path, "leo")
    r = leo.get("/api/perfil")
    assert r.status_code == 200 and r.json()["pode_editar"] is False
    corpo = {"numero_base": 0, "justificativa": "tentativa de leitura", "exclusoes": _exclusoes(documento_v0())}
    r = _post(leo, "/api/perfil/secoes/exclusoes", corpo)
    assert r.status_code == 403 and r.json()["erro"] == "perfil"
    assert [v["numero"] for v in _versoes(banco)] == [0]
    assert "POST /perfil/secoes/{secao}" in {a["entidade_id"] for a in negados(banco, "leo")}


def test_csrf_no_cabecalho(banco, ana):
    corpo = {"numero_base": 0, "justificativa": "sem csrf", "termos": ["zona franca"]}
    r = _post(ana, "/api/perfil/secoes/trilha_zona_franca", corpo, csrf=False)
    assert r.status_code == 403 and r.json()["erro"] == "csrf"
    assert len(_versoes(banco)) == 1


def test_edicao_de_exclusao_com_justificativa(banco, ana):  # CA003-03
    exclusoes = _exclusoes(documento_v0())
    exclusoes[0]["palavras_chave"].append("termo novo de exclusao")
    corpo = {"numero_base": 0, "justificativa": "Fiscal pediu incluir sinônimo", "exclusoes": exclusoes}
    r = _post(ana, "/api/perfil/secoes/exclusoes", corpo)
    assert r.status_code == 200, r.text
    resultado = esquemas.ResultadoPerfil.model_validate(r.json())
    assert resultado.mensagem == "Nova versão registrada; a anterior continua no histórico."
    assert resultado.perfil.vigente.numero == 1 and [v.numero for v in resultado.perfil.versoes] == [1, 0]
    v0, v1 = _versoes(banco)
    assert v1["origem"] == "humano" and v1["autor"] == "ana" and v1["justificativa"] == "Fiscal pediu incluir sinônimo"
    assert v1["conteudo"]["exclusoes"][0]["palavras_chave"][-1] == "termo novo de exclusao"
    assert v1["conteudo"]["temas"] == v0["conteudo"]["temas"]  # só a seção enviada muda
    [aud] = consulta(banco, "SELECT ator, origem, justificativa FROM nucleo.auditoria WHERE operacao = 'nova_versao'")
    assert aud == {"ator": "ana", "origem": "web", "justificativa": "Fiscal pediu incluir sinônimo"}
    assert ana.get("/api/perfil/versoes/1").json()["secoes_alteradas"] == ["exclusoes"]


def test_justificativa_obrigatoria_e_limite(banco, ana):  # CA003-16
    exclusoes = _exclusoes(documento_v0())
    exclusoes[0]["nome"] = "Nome alterado"
    corpo = {"numero_base": 0, "justificativa": "   ", "exclusoes": exclusoes}
    r = _post(ana, "/api/perfil/secoes/exclusoes", corpo)
    assert r.status_code == 422 and r.json()["campos"] == {"justificativa": "Informe a justificativa (obrigatória)."}
    r = _post(ana, "/api/perfil/secoes/exclusoes", corpo | {"justificativa": " Ajuste 12 "})  # 9 sem os espaços
    assert r.status_code == 422 and r.json()["campos"] == {"justificativa": MSG_MINIMO}  # fis-d003-justificativa-10
    assert _post(ana, "/api/perfil/secoes/exclusoes", corpo | {"justificativa": "Ajuste 1234"}).status_code == 200
    corpo = corpo | {"numero_base": 1}
    r = _post(ana, "/api/perfil/secoes/exclusoes", corpo | {"justificativa": "x" * 1001})
    assert r.status_code == 422 and "limite é 1000" in r.json()["campos"]["justificativa"]
    sem = {k: v for k, v in corpo.items() if k != "justificativa"}
    assert _post(ana, "/api/perfil/secoes/exclusoes", sem).json()["campos"] == {"justificativa": "Campo obrigatório."}
    assert [v["numero"] for v in _versoes(banco)] == [0, 1]


def test_remover_e_acrescentar_exclusao(banco, ana):
    doc = documento_v0()
    nova = {"codigo": "seguros_demo", "nome": "Seguros (demo)", "palavras_chave": ["apólice de seguro", "sinistro"]}
    exclusoes = [*_exclusoes(doc)[1:], nova]
    r = _post(
        ana,
        "/api/perfil/secoes/exclusoes",
        {"numero_base": 0, "justificativa": "Troca de exclusão", "exclusoes": exclusoes},
    )
    assert r.status_code == 200, r.text
    codigos = [x["codigo"] for x in _versoes(banco)[1]["conteudo"]["exclusoes"]]
    assert doc["exclusoes"][0]["codigo"] not in codigos and codigos[-1] == "seguros_demo"


def test_erro_do_perfil_vai_para_o_campo(banco, ana):
    exclusoes = [*_exclusoes(documento_v0()), {"codigo": "Codigo Invalido", "nome": "X", "palavras_chave": [" "]}]
    n = len(exclusoes) - 1
    corpo = {"numero_base": 0, "justificativa": "Exclusão nova sem palavras", "exclusoes": exclusoes}
    r = _post(ana, "/api/perfil/secoes/exclusoes", corpo)
    assert r.status_code == 422
    campos = r.json()["campos"]
    assert {f"exclusoes.{n}.codigo", f"exclusoes.{n}.palavras_chave"} <= set(campos), campos
    assert "palavra-chave" in campos[f"exclusoes.{n}.palavras_chave"]
    assert len(_versoes(banco)) == 1


def test_temas_e_trilha(banco, ana):
    doc = documento_v0()
    temas = list(reversed(_temas(doc)))  # a ordem do corpo não importa: o documento segue a do perfil
    temas[-1]["ativo"] = False  # o primeiro tema do perfil
    r = _post(ana, "/api/perfil/secoes/temas", {"numero_base": 0, "justificativa": "Desativa um tema", "temas": temas})
    assert r.status_code == 200, r.text
    v1 = _versoes(banco)[1]["conteudo"]
    assert v1["temas"][0]["ativo"] is False and [t["codigo"] for t in v1["temas"]] == [
        t["codigo"] for t in doc["temas"]
    ]

    # tema sem palavra-chave: erro no campo do tema (índice do corpo)
    temas[0]["palavras_chave"] = [" "]
    r = _post(ana, "/api/perfil/secoes/temas", {"numero_base": 1, "justificativa": "Motivo teste", "temas": temas})
    assert r.status_code == 422 and set(r.json()["campos"]) == {"temas.0.palavras_chave"}
    # tema omitido, inexistente ou seção trocada
    r = _post(ana, "/api/perfil/secoes/temas", {"numero_base": 1, "justificativa": "Motivo teste", "temas": temas[1:]})
    assert r.status_code == 422 and "Envie todos os temas" in r.json()["campos"]["temas"]
    novo = [*_temas(doc), {"codigo": "novo_tema", "ativo": True, "palavras_chave": ["a"]}]
    r = _post(ana, "/api/perfil/secoes/temas", {"numero_base": 1, "justificativa": "Motivo teste", "temas": novo})
    assert r.status_code == 422 and f"temas.{len(novo) - 1}.codigo" in r.json()["campos"]
    r = _post(ana, "/api/perfil/secoes/temas", {"numero_base": 1, "justificativa": "Motivo teste", "termos": ["a"]})
    assert r.status_code == 422 and set(r.json()["campos"]) == {"temas", "termos"}

    termos = [*doc["trilha_zona_franca"]["termos"], "área de livre comércio demo"]
    corpo = {"numero_base": 1, "justificativa": "Termo novo", "termos": termos}
    assert _post(ana, "/api/perfil/secoes/trilha_zona_franca", corpo).status_code == 200
    assert _versoes(banco)[2]["conteudo"]["trilha_zona_franca"]["termos"][-1] == "área de livre comércio demo"
    r = _post(ana, "/api/perfil/secoes/trilha_zona_franca", corpo | {"numero_base": 2, "termos": ["\n "]})
    assert r.status_code == 422 and set(r.json()["campos"]) == {"termos"}


def test_conflito_de_versao(banco, ana):
    exclusoes = _exclusoes(documento_v0())
    exclusoes[0]["nome"] = "Primeiro nome"
    corpo = {"numero_base": 0, "justificativa": "Primeira edição", "exclusoes": exclusoes}
    assert _post(ana, "/api/perfil/secoes/exclusoes", corpo).status_code == 200
    exclusoes[0]["nome"] = "Segundo nome"
    r = _post(ana, "/api/perfil/secoes/exclusoes", corpo | {"justificativa": "Sobre a versão antiga"})
    assert r.status_code == 409 and r.json()["erro"] == "conflito" and "Recarregue" in r.json()["mensagem"]
    assert len(_versoes(banco)) == 2
    # sem alteração em relação à vigente: 422 em `geral`
    iguais = _exclusoes(_versoes(banco)[1]["conteudo"])
    r = _post(ana, "/api/perfil/secoes/exclusoes", corpo | {"numero_base": 1, "exclusoes": iguais})
    assert r.status_code == 422 and "nenhuma alteração" in r.json()["campos"]["geral"]
