"""Telas da 006 sobre a semente da demo: fila, decisão, ajuste, geração do plano, andamento, evidência e download."""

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
from tests.apoio.web import cliente
from tests.integracao.perfil_aux import RAIZ

pytestmark = pytest.mark.integracao
HOJE = date(2026, 12, 1)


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


def test_telas_renderizam_para_leitura_e_administradora(semeado):
    for usuario in ("ana", "leo"):
        c = cliente(semeado.url_app, usuario=usuario)
        fila = c.get("/revisao")
        assert fila.status_code == 200 and "Baixa confiança" in fila.text and "Contorno com contrato" in fila.text
        acoes = c.get("/acoes")
        assert acoes.status_code == 200 and "Comece por aqui" in acoes.text
        assert "Prioridade por esforço (sugestão da IA)" in acoes.text and "escalar" in acoes.text
        for d in _q(semeado, "SELECT id FROM diagnostico.diagnostico"):
            r = c.get(f"/revisao/{d['id']}")
            assert r.status_code == 200 and "Undefined" not in r.text and ">None<" not in r.text
            assert c.get(f"/revisao/diagnosticos/{d['id']}").status_code == 200  # rota da 005 intacta
        for a in _q(semeado, "SELECT id FROM revisao.acao"):
            r = c.get(f"/acoes/{a['id']}")
            assert r.status_code == 200 and "Undefined" not in r.text
    assert c.get(f"/acoes/{uuid.uuid4()}").status_code == 404
    assert c.get(f"/revisao/{uuid.uuid4()}").status_code == 404


def test_aprovar_exige_justificativa_e_e_definitivo(semeado):
    did = _diag(semeado, "Resolução CGIBS nº 38")
    c = cliente(semeado.url_app)
    r = c.enviar(f"/revisao/{did}/aprovar", {"justificativa": "curta"})
    assert r.status_code == 422 and "pelo menos 10" in r.text
    assert not _q(semeado, "SELECT 1 FROM revisao.decisao WHERE diagnostico_id = %s", (did,))
    assert (
        cliente(semeado.url_app, usuario="leo")
        .enviar(f"/revisao/{did}/aprovar", {"justificativa": "x" * 20})
        .status_code
        == 403
    )
    r = c.enviar(f"/revisao/{did}/aprovar", {"justificativa": "Análise confere com a resolução."})
    assert r.status_code == 303 and r.headers["location"] == f"/revisao/{did}?msg=diagnostico_aprovado"
    assert c.enviar(f"/revisao/{did}/descartar", {"justificativa": "Outra pessoa tenta decidir."}).status_code == 409
    ev = _q(semeado, "SELECT payload FROM nucleo.evento WHERE tipo = 'revisao.decidida' ORDER BY id DESC LIMIT 1")
    assert ev[0]["payload"]["decisao"] == "aprovado" and ev[0]["payload"]["diagnostico_id"] == did

    # gerar o plano: acompanhante obrigatório; depois cria; repetir → 409
    tela = c.get(f"/revisao/{did}/gerar-acoes")
    assert tela.status_code == 200 and "Acompanhante fiscal" in tela.text
    base = {
        "qtd_linhas": "1",
        "linha-0-origem": "ia",
        "linha-0-indice": "0",
        "linha-0-incluir": "true",
        "linha-0-descricao": "Definir a rotina mensal de conferência",
        "linha-0-executor_area": "fiscal",
        "linha-0-prazo": "2026-12-20",
        "linha-0-esforco": "medio",
        "justificativa": "Plano conforme o diagnóstico aprovado.",
    }
    assert c.enviar(f"/revisao/{did}/acoes", base).status_code == 422
    r = c.enviar(f"/revisao/{did}/acoes", {**base, "linha-0-acompanhante": "ana"})
    assert r.status_code == 303 and r.headers["location"] == "/acoes?msg=acoes_criadas"
    assert c.enviar(f"/revisao/{did}/acoes", {**base, "linha-0-acompanhante": "ana"}).status_code == 409


def test_gerar_acoes_recusa_cpf_ou_cnpj_e_nao_grava(semeado):  # privacidade, como na decisão
    did = _diag(semeado, "Resolução CGIBS nº 38")
    c = cliente(semeado.url_app)
    r = c.enviar(f"/revisao/{did}/aprovar", {"justificativa": "Análise confere com a resolução."})
    assert r.status_code == 303
    base = {
        "qtd_linhas": "1",
        "linha-0-origem": "ia",
        "linha-0-indice": "0",
        "linha-0-incluir": "true",
        "linha-0-descricao": "Definir a rotina mensal de conferência",
        "linha-0-executor_area": "fiscal",
        "linha-0-acompanhante": "ana",
        "linha-0-prazo": "2026-12-20",
        "linha-0-esforco": "medio",
        "justificativa": "Plano conforme o diagnóstico aprovado.",
    }
    cnpj = "11.222.333/0001-81"  # fictício de exemplo, como nos demais testes
    for campo, valor in (
        ("linha-0-descricao", "Conferir as notas do CPF 529.982.247-25"),
        ("linha-0-descricao", f"Conferir as notas do CNPJ {cnpj}"),
        ("justificativa", f"Plano do cliente de CNPJ {cnpj}"),
    ):
        r = c.enviar(f"/revisao/{did}/acoes", {**base, campo: valor})
        assert r.status_code == 422 and "Reescreva sem o documento" in r.text, campo
    assert not _q(semeado, "SELECT 1 FROM revisao.acao WHERE diagnostico_id = %s", (did,))
    assert c.enviar(f"/revisao/{did}/acoes", base).status_code == 303


def test_ajuste_recusa_valor_e_cria_versao_humana(semeado):
    did = _diag(semeado, "Resolução CGIBS nº 38")
    c = cliente(semeado.url_app)
    assert c.get(f"/revisao/{did}/ajustar").status_code == 200
    form = {"como_contornar": "", "justificativa": "Texto mais claro para o time.", "numero_base": "1"}
    r = c.enviar(f"/revisao/{did}/ajustar", {**form, "como_afeta": "Custo de R$ 10 mil por mês."})
    assert r.status_code == 422 and "valor monetário" in r.text
    r = c.enviar(f"/revisao/{did}/ajustar", {**form, "como_afeta": "A rotina mensal de apuração muda."})
    assert r.status_code == 303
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
    r = c.enviar(
        f"/acoes/{aid}/evidencias",
        {"tipo": "link", "url": "https://exemplo.invalid/parecer", "descricao": "Link do parecer"},
    )
    assert r.status_code == 303
    r = c.enviar(f"/acoes/{aid}/concluir", {"justificativa": "Parecer recebido do jurídico."})
    assert r.status_code == 422 and "arquivo" in r.text
    assert (
        c.enviar(
            f"/acoes/{aid}/evidencias", {"tipo": "link", "url": "http://inseguro.invalid", "descricao": "x"}
        ).status_code
        == 422
    )
    falso = c.post(
        f"/acoes/{aid}/evidencias",
        data={"tipo": "arquivo", "descricao": "Parecer", "csrf_token": c.csrf_token},
        files={"arquivo": ("parecer.pdf", b"isto nao e pdf", "application/pdf")},
        headers={"Origin": "http://testserver"},
    )
    assert falso.status_code == 422 and "não corresponde" in falso.text
    pdf = pdf_ficticio("Parecer ficticio")
    r = c.post(
        f"/acoes/{aid}/evidencias",
        data={"tipo": "arquivo", "descricao": "Parecer do jurídico (fictício)", "csrf_token": c.csrf_token},
        files={"arquivo": ("parecer.pdf", pdf, "application/pdf")},
        headers={"Origin": "http://testserver"},
    )
    assert r.status_code == 303, r.text[:300]
    r = c.enviar(
        f"/acoes/{aid}/concluir", {"justificativa": "Parecer recebido do jurídico.", "numero_base": str(a["numero"])}
    )
    assert r.status_code == 303
    assert not _q(semeado, "SELECT 1 FROM revisao.juridico_pendente WHERE acao_id = %s", (aid,))
    assert c.enviar(f"/acoes/{aid}/cancelar", {"justificativa": "Tentativa depois de concluída."}).status_code == 409

    ev = _q(semeado, "SELECT id FROM revisao.evidencia WHERE acao_id = %s AND tipo = 'arquivo'", (aid,))[0]
    d = c.get(f"/acoes/{aid}/evidencias/{ev['id']}")
    assert d.status_code == 200 and d.content == pdf
    assert (
        d.headers["content-disposition"].startswith("attachment;") and d.headers["x-content-type-options"] == "nosniff"
    )


def test_iniciar_pela_sugestao_e_cancelar_com_justificativa(semeado):
    d = _acao(semeado, contem="Testar a emissão")
    c = cliente(semeado.url_app)
    r = c.enviar(f"/acoes/{d['id']}/status", {"status": "em_andamento", "escolha": "ia", "numero_base": "1"})
    assert r.status_code == 303
    v = _q(semeado, "SELECT escolha, status FROM revisao.acao_vigente WHERE id = %s", (d["id"],))[0]
    assert v["escolha"] == "ia" and v["status"] == "em_andamento"
    assert c.enviar(f"/acoes/{d['id']}/status", {"status": "em_andamento", "numero_base": "1"}).status_code == 409
    m = _acao(semeado, contem="modelo de nota")
    assert c.enviar(f"/acoes/{m['id']}/cancelar", {"justificativa": "curta"}).status_code == 422
    assert c.enviar(f"/acoes/{m['id']}/cancelar", {"justificativa": "Fica a cargo do fornecedor."}).status_code == 303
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
