"""Revisão e plano de ação (006) sobre a semente da demo (data fixa): fila, decisão, ajuste, geração do plano,
andamento, evidência e download, pela API que o React usa, e os endereços antigos redirecionando ao React (as telas
Jinja2 e os formulários saíram em 20/12/2026, ADR-100). `test_api_f2` cobre o contrato da API em mais detalhe."""

from __future__ import annotations

import uuid
from datetime import date

import pytest
from fastapi import HTTPException

from painel import demo
from painel.coleta import catalogo
from painel.demo.etapa_006 import pdf_ficticio
from painel.nucleo import banco as nbanco
from painel.nucleo.arquivos import Armazenamento
from painel.web.rotas.acoes import limite_corpo
from tests.apoio.web import URL_BASE, ClienteWeb, cliente
from tests.integracao.perfil_aux import RAIZ

pytestmark = pytest.mark.integracao
HOJE = date(2026, 12, 1)
JUSTIFICATIVA = "Análise confere com a resolução."


@pytest.fixture
def semeado(banco, tmp_path, monkeypatch):
    monkeypatch.chdir(RAIZ)
    monkeypatch.setenv("PAINEL_AMBIENTE", "demo")
    monkeypatch.setenv("PAINEL_ARQUIVOS_DIR", str(tmp_path / "arquivos"))
    monkeypatch.delenv("PAINEL_ADMINISTRADORAS", raising=False)
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        with con.transaction():
            catalogo.sincronizar(con, RAIZ / "config" / "fontes.yaml", ator="teste", justificativa="carga de teste")
        demo.semear(con, ["006"], HOJE, armazenamento=Armazenamento(tmp_path / "arquivos"))
    return banco


def _q(banco, sql, params=()):
    with nbanco.conectar(banco.url_app) as con:
        return con.execute(sql, params).fetchall()


def _diag(banco, prefixo: str) -> str:
    return str(
        _q(
            banco,
            "SELECT d.id FROM diagnostico.diagnostico d JOIN coleta.item i ON i.id = d.item_id WHERE i.titulo LIKE %s",
            (prefixo + "%",),
        )[0]["id"]
    )


def _acao(banco, origem: str | None = None, contem: str | None = None) -> dict:
    linhas = _q(banco, "SELECT * FROM revisao.acao_vigente")
    return next(
        a for a in linhas if (origem is None or a["origem"] == origem) and (contem is None or contem in a["descricao"])
    )


def _post(c: ClienteWeb, url: str, corpo: dict | None = None, *, csrf: bool = True):
    cabecalhos = {"Origin": URL_BASE, **({"X-CSRF-Token": c.csrf_token} if csrf else {})}
    return c.post(url, json=corpo or {}, headers=cabecalhos)


def _anexar(c: ClienteWeb, aid: str, dados: dict, arquivo: tuple | None = None):
    return c.post(
        f"/api/acoes/{aid}/evidencias",
        data=dados,
        files={"arquivo": arquivo} if arquivo else None,
        headers={"Origin": URL_BASE, "X-CSRF-Token": c.csrf_token},
    )


def _aprovar(c: ClienteWeb, did: str):
    numero = c.get(f"/api/revisao/{did}").json()["numero_base"]
    return _post(c, f"/api/revisao/{did}/aprovar", {"justificativa": JUSTIFICATIVA, "numero_base": numero})


def test_enderecos_antigos_redirecionam_ao_react_com_a_permissao_de_antes(semeado):
    """ADR-100: `/revisao`, `/revisao/{id}` (e `/ajustar`), `/revisao/{id}/gerar-acoes`,
    `/revisao/diagnosticos/{id}`, `/acoes` e `/acoes/{id}` só levam ao React, com a consulta."""
    did = _diag(semeado, "Resolução CGIBS nº 38")
    aid = str(_acao(semeado)["id"])
    ana = cliente(semeado.url_app)
    casos = {
        "/revisao": "/app/revisao",
        "/revisao?estado=aprovado&relevancia=alta": "/app/revisao?estado=aprovado&relevancia=alta",
        f"/revisao/{did}": f"/app/revisao/{did}",
        f"/revisao/{did}?msg=diagnostico_aprovado": f"/app/revisao/{did}?msg=diagnostico_aprovado",
        f"/revisao/{did}/ajustar": f"/app/revisao/{did}",
        f"/revisao/{did}/gerar-acoes": f"/app/revisao/{did}/gerar-acoes",
        f"/revisao/diagnosticos/{did}": f"/app/revisao/{did}",
        "/acoes": "/app/acoes",
        "/acoes?estado=abertas&acompanhante=ana": "/app/acoes?estado=abertas&acompanhante=ana",
        f"/acoes/{aid}": f"/app/acoes/{aid}",
    }
    for origem, destino in casos.items():
        r = ana.get(origem)
        assert (r.status_code, r.headers["location"]) == (303, destino), origem
    # mesma permissão de antes: leitura vê a fila e o detalhe, mas não o ajuste nem a geração do plano
    leo = cliente(semeado.url_app, usuario="leo")
    for origem in ("/revisao", f"/revisao/{did}", f"/revisao/diagnosticos/{did}", "/acoes", f"/acoes/{aid}"):
        assert leo.get(origem).status_code == 303, origem
    assert leo.get(f"/revisao/{did}/ajustar").status_code == 403
    assert leo.get(f"/revisao/{did}/gerar-acoes").status_code == 403
    anonima = ClienteWeb(ana.app)
    for origem in casos:
        r = anonima.get(origem)
        assert r.status_code == 303 and r.headers["location"].startswith("/app/entrar?destino="), origem
    # os formulários Jinja2 saíram: decidir e mudar o status só pela API
    assert ana.enviar(f"/revisao/{did}/aprovar", {"justificativa": JUSTIFICATIVA}).status_code in (404, 405)
    assert ana.enviar(f"/acoes/{aid}/cancelar", {"justificativa": JUSTIFICATIVA}).status_code in (404, 405)
    assert not _q(semeado, "SELECT 1 FROM revisao.decisao WHERE diagnostico_id = %s", (did,))


def test_fila_e_detalhes_para_leitura_e_administradora(semeado):
    for usuario in ("ana", "leo"):
        c = cliente(semeado.url_app, usuario=usuario)
        fila = c.get("/api/revisao")
        assert fila.status_code == 200
        destaques = {d["codigo"] for x in fila.json()["diagnosticos"] for d in x["destaques"]}
        assert {"baixa_confianca", "contrato_licitacao"} <= destaques
        acoes = c.get("/api/acoes")
        assert acoes.status_code == 200 and acoes.json()["sugestao_ia"]
        assert any(a["posicao"] == 1 and a["comece_por_aqui"] for a in acoes.json()["acoes"])
        assert any(a["situacao_prazo"] == "escalar" for a in acoes.json()["acoes"])
        for d in _q(semeado, "SELECT id FROM diagnostico.diagnostico"):
            assert c.get(f"/api/revisao/{d['id']}").status_code == 200
        for a in _q(semeado, "SELECT id FROM revisao.acao"):
            assert c.get(f"/api/acoes/{a['id']}").status_code == 200
    assert c.get(f"/api/acoes/{uuid.uuid4()}").status_code == 404
    assert c.get(f"/api/revisao/{uuid.uuid4()}").status_code == 404


def _linha(**extra) -> dict:
    return {
        "origem": "ia",
        "indice": 0,
        "incluir": True,
        "descricao": "Definir a rotina mensal de conferência",
        "executor_area": "fiscal",
        "prazo": "2026-12-20",
        "esforco": "medio",
        **extra,
    }


def test_aprovar_exige_justificativa_e_e_definitivo(semeado):
    did = _diag(semeado, "Resolução CGIBS nº 38")
    c = cliente(semeado.url_app)
    numero = c.get(f"/api/revisao/{did}").json()["numero_base"]
    r = _post(c, f"/api/revisao/{did}/aprovar", {"justificativa": "curta", "numero_base": numero})
    assert r.status_code == 422 and "pelo menos 10" in r.json()["campos"]["justificativa"]
    assert not _q(semeado, "SELECT 1 FROM revisao.decisao WHERE diagnostico_id = %s", (did,))
    leo = cliente(semeado.url_app, usuario="leo")
    assert (
        _post(leo, f"/api/revisao/{did}/aprovar", {"justificativa": "x" * 20, "numero_base": numero}).status_code == 403
    )
    r = _aprovar(c, did)
    assert r.status_code == 200 and r.json()["revisao"]["decisao"]["decisao"] == "aprovado"
    outra = {"justificativa": "Outra pessoa tenta decidir.", "numero_base": numero}
    assert _post(c, f"/api/revisao/{did}/descartar", outra).status_code == 409
    ev = _q(semeado, "SELECT payload FROM nucleo.evento WHERE tipo = 'revisao.decidida' ORDER BY id DESC LIMIT 1")
    assert ev[0]["payload"]["decisao"] == "aprovado" and ev[0]["payload"]["diagnostico_id"] == did

    # gerar o plano: acompanhante obrigatório; depois cria; repetir → 409
    proposta = c.get(f"/api/revisao/{did}/gerar-acoes")
    assert proposta.status_code == 200 and "ana" in {a["valor"] for a in proposta.json()["acompanhantes"]}
    corpo = {"justificativa": "Plano conforme o diagnóstico aprovado.", "linhas": [_linha()]}
    assert _post(c, f"/api/revisao/{did}/acoes", corpo).status_code == 422
    corpo = {**corpo, "linhas": [_linha(acompanhante="ana")]}
    r = _post(c, f"/api/revisao/{did}/acoes", corpo)
    assert r.status_code == 200 and r.json()["href"] == "/acoes"
    assert _post(c, f"/api/revisao/{did}/acoes", corpo).status_code == 409


def test_gerar_acoes_recusa_cpf_ou_cnpj_e_nao_grava(semeado):  # privacidade, como na decisão
    did = _diag(semeado, "Resolução CGIBS nº 38")
    c = cliente(semeado.url_app)
    assert _aprovar(c, did).status_code == 200
    base = {"justificativa": "Plano conforme o diagnóstico aprovado.", "linhas": [_linha(acompanhante="ana")]}
    cnpj = "11.222.333/0001-81"  # fictício de exemplo, como nos demais testes
    for corpo in (
        {**base, "linhas": [_linha(acompanhante="ana", descricao="Conferir as notas do CPF 529.982.247-25")]},
        {**base, "linhas": [_linha(acompanhante="ana", descricao=f"Conferir as notas do CNPJ {cnpj}")]},
        {**base, "justificativa": f"Plano do cliente de CNPJ {cnpj}"},
    ):
        r = _post(c, f"/api/revisao/{did}/acoes", corpo)
        assert r.status_code == 422 and "Reescreva sem o documento" in r.text, corpo
    assert not _q(semeado, "SELECT 1 FROM revisao.acao WHERE diagnostico_id = %s", (did,))
    assert _post(c, f"/api/revisao/{did}/acoes", base).status_code == 200


def test_ajuste_recusa_valor_e_cria_versao_humana(semeado):
    did = _diag(semeado, "Resolução CGIBS nº 38")
    c = cliente(semeado.url_app)
    corpo = {"como_contornar": "", "justificativa": "Texto mais claro para o time.", "numero_base": 1}
    r = _post(c, f"/api/revisao/{did}/ajustar", {**corpo, "como_afeta": "Custo de R$ 10 mil por mês."})
    assert r.status_code == 422 and "valor monetário" in r.json()["campos"]["como_afeta"]
    r = _post(c, f"/api/revisao/{did}/ajustar", {**corpo, "como_afeta": "A rotina mensal de apuração muda."})
    assert r.status_code == 200, r.text
    v = _q(
        semeado,
        "SELECT numero, origem FROM diagnostico.diagnostico_versao WHERE diagnostico_id = %s ORDER BY numero",
        (did,),
    )
    assert [(x["numero"], x["origem"]) for x in v] == [(1, "ia"), (2, "humano")]
    assert (
        _q(semeado, "SELECT decisao FROM revisao.decisao WHERE diagnostico_id = %s", (did,))[0]["decisao"] == "ajustado"
    )


def test_juridico_so_conclui_com_arquivo_e_download_seguro(semeado):
    a = _acao(semeado, origem="regra_rn16")
    aid = str(a["id"])
    c = cliente(semeado.url_app)
    r = _anexar(c, aid, {"tipo": "link", "url": "https://exemplo.invalid/parecer", "descricao": "Link do parecer"})
    assert r.status_code == 200, r.text
    concluir = {"justificativa": "Parecer recebido do jurídico.", "numero_base": a["numero"]}
    r = _post(c, f"/api/acoes/{aid}/concluir", concluir)
    assert r.status_code == 422 and "arquivo" in r.text
    assert _anexar(c, aid, {"tipo": "link", "url": "http://inseguro.invalid", "descricao": "x"}).status_code == 422
    falso = _anexar(
        c, aid, {"tipo": "arquivo", "descricao": "Parecer"}, ("parecer.pdf", b"isto nao e pdf", "application/pdf")
    )
    assert falso.status_code == 422 and "não corresponde" in falso.text
    pdf = pdf_ficticio("Parecer ficticio")
    r = _anexar(
        c,
        aid,
        {"tipo": "arquivo", "descricao": "Parecer do jurídico (fictício)"},
        ("parecer.pdf", pdf, "application/pdf"),
    )
    assert r.status_code == 200, r.text[:300]
    r = _post(c, f"/api/acoes/{aid}/concluir", concluir)
    assert r.status_code == 200, r.text
    assert not _q(semeado, "SELECT 1 FROM revisao.juridico_pendente WHERE acao_id = %s", (aid,))
    depois = {"justificativa": "Tentativa depois de concluída.", "numero_base": a["numero"] + 1}
    assert _post(c, f"/api/acoes/{aid}/cancelar", depois).status_code == 409

    ev = _q(semeado, "SELECT id FROM revisao.evidencia WHERE acao_id = %s AND tipo = 'arquivo'", (aid,))[0]
    d = c.get(f"/acoes/{aid}/evidencias/{ev['id']}")  # o download continua no servidor (não é tela)
    assert d.status_code == 200 and d.content == pdf
    assert (
        d.headers["content-disposition"].startswith("attachment;") and d.headers["x-content-type-options"] == "nosniff"
    )
    assert cliente(semeado.url_app, usuario="leo").get(f"/acoes/{aid}/evidencias/{ev['id']}").status_code == 200
    assert c.get(f"/acoes/{aid}/evidencias/{uuid.uuid4()}").status_code == 404


def test_iniciar_pela_sugestao_e_cancelar_com_justificativa(semeado):
    d = _acao(semeado, contem="Testar a emissão")
    c = cliente(semeado.url_app)
    url = f"/api/acoes/{d['id']}/status"
    r = _post(c, url, {"status": "em_andamento", "escolha": "ia", "numero_base": 1})
    assert r.status_code == 200, r.text
    v = _q(semeado, "SELECT escolha, status FROM revisao.acao_vigente WHERE id = %s", (d["id"],))[0]
    assert v["escolha"] == "ia" and v["status"] == "em_andamento"
    assert _post(c, url, {"status": "em_andamento", "numero_base": 1}).status_code == 409
    m = _acao(semeado, contem="modelo de nota")
    cancelar = f"/api/acoes/{m['id']}/cancelar"
    assert _post(c, cancelar, {"justificativa": "curta", "numero_base": m["numero"]}).status_code == 422
    r = _post(c, cancelar, {"justificativa": "Fica a cargo do fornecedor.", "numero_base": m["numero"]})
    assert r.status_code == 200, r.text
    assert not _q(semeado, "SELECT 1 FROM revisao.acao_vigente WHERE id = %s AND destaque", (m["id"],))


class _Req:
    def __init__(self, cabecalhos):
        self.headers = cabecalhos


def test_limite_do_corpo_antes_do_exige():
    with pytest.raises(HTTPException) as e:
        limite_corpo(_Req({}))
    assert e.value.status_code == 411
    with pytest.raises(HTTPException) as e:
        limite_corpo(_Req({"content-length": str(27 * 1024 * 1024)}))
    assert e.value.status_code == 413
    limite_corpo(_Req({"content-length": "1000"}))
