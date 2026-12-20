"""API JSON da fase F2 (revisão, plano de ação, alertas e chatbot) sobre a semente completa da demo, com a
administradora (`ana`) e a leitura (`leo`): CSRF no cabeçalho, 409 por `numero_base`, 422 com `campos`, 403 auditado,
upload multipart, máscara de CPF, leitura de alertas, contagens do resumo e privacidade do JSON visto pela leitura."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest
from fastapi.routing import APIRoute

from painel import demo
from painel.acesso.perfis import Permissao
from painel.coleta import catalogo
from painel.demo.etapa_006 import pdf_ficticio
from painel.nucleo import banco as nbanco
from painel.nucleo import tempo
from painel.nucleo.arquivos import Armazenamento
from painel.nucleo.tempo import RelogioFalso
from painel.referencia import cnpj
from painel.web.api import esquemas
from painel.web.app import criar_app
from tests.apoio.web import URL_BASE, ClienteWeb, config, permissoes_da_rota, rotas_com_caminho
from tests.integracao.perfil_aux import RAIZ

pytestmark = pytest.mark.integracao

# Meio da tarde em São Paulo (16h), no dia real: a semente usa o "hoje" do sistema.
AGORA = datetime.now(UTC).replace(hour=19, minute=0, second=0, microsecond=0)
CPF_FICTICIO = "529.982.247-25"  # DV válido, número de exemplo amplamente usado em documentação
JUSTIFICATIVA = "Conferido com o texto oficial da norma."


@pytest.fixture
def semeado(banco, tmp_path, monkeypatch):
    monkeypatch.chdir(RAIZ)
    monkeypatch.setenv("PAINEL_AMBIENTE", "demo")
    monkeypatch.delenv("PAINEL_ADMINISTRADORAS", raising=False)
    arm = Armazenamento(tmp_path / "arquivos")
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        with con.transaction():
            catalogo.sincronizar(con, RAIZ / "config" / "fontes.yaml", ator="teste", justificativa="carga de teste")
        demo.semear(con, None, tempo.hoje_local_de(AGORA), armazenamento=arm)
    return banco, arm


def _cliente(semeado, usuario: str = "ana") -> ClienteWeb:
    banco, arm = semeado
    c = ClienteWeb(criar_app(config(banco.url_app), RelogioFalso(AGORA), armazenamento=arm))
    assert c.entrar(usuario).status_code == 303
    return c


def _post(c: ClienteWeb, url: str, corpo: dict | None = None, *, csrf: bool = True):
    cabecalhos = {"Origin": URL_BASE}
    if csrf:
        cabecalhos["X-CSRF-Token"] = c.csrf_token
    return c.post(url, json=corpo if corpo is not None else {}, headers=cabecalhos)


def _q(semeado, sql: str, params=()) -> list[dict]:
    with nbanco.conectar(semeado[0].url_app, autocommit=True) as con:
        return con.execute(sql, params).fetchall()


def _diag(semeado, prefixo: str) -> str:
    return str(
        _q(
            semeado,
            "SELECT d.id FROM diagnostico.diagnostico d JOIN coleta.item i ON i.id = d.item_id WHERE i.titulo LIKE %s",
            (prefixo + "%",),
        )[0]["id"]
    )


def _acao(semeado, *, origem: str | None = None, contem: str | None = None) -> dict:
    return next(
        a
        for a in _q(semeado, "SELECT * FROM revisao.acao_vigente ORDER BY id")
        if (origem is None or a["origem"] == origem) and (contem is None or contem in a["descricao"])
    )


def _negados(semeado, motivo: str) -> int:
    return _q(
        semeado,
        "SELECT count(*) AS n FROM nucleo.auditoria WHERE operacao = 'acesso_negado' AND depois->>'motivo' = %s",
        (motivo,),
    )[0]["n"]


# ---- cobertura -----------------------------------------------------------------------------------------


def test_rotas_f2_declaram_a_permissao_certa(semeado):
    app = criar_app(config(semeado[0].url_app), RelogioFalso(AGORA), armazenamento=semeado[1])
    por_rota = {
        (m, caminho): set(permissoes_da_rota(r))
        for caminho, r in rotas_com_caminho(app.routes)
        if isinstance(r, APIRoute) and caminho.startswith("/api/")
        for m in r.methods
    }
    esperado = {
        ("GET", "/api/revisao"): Permissao.VER,
        ("GET", "/api/revisao/{diagnostico_id}"): Permissao.VER,
        ("POST", "/api/revisao/{diagnostico_id}/aprovar"): Permissao.REVISAR_DIAGNOSTICO,
        ("POST", "/api/revisao/{diagnostico_id}/descartar"): Permissao.REVISAR_DIAGNOSTICO,
        ("POST", "/api/revisao/{diagnostico_id}/ajustar"): Permissao.REVISAR_DIAGNOSTICO,
        ("GET", "/api/revisao/{diagnostico_id}/gerar-acoes"): Permissao.GERIR_ACOES,
        ("POST", "/api/revisao/{diagnostico_id}/acoes"): Permissao.GERIR_ACOES,
        ("GET", "/api/acoes"): Permissao.VER,
        ("GET", "/api/acoes/{acao_id}"): Permissao.VER,
        ("POST", "/api/acoes/{acao_id}/status"): Permissao.GERIR_ACOES,
        ("POST", "/api/acoes/{acao_id}/concluir"): Permissao.GERIR_ACOES,
        ("POST", "/api/acoes/{acao_id}/cancelar"): Permissao.GERIR_ACOES,
        ("POST", "/api/acoes/{acao_id}/evidencias"): Permissao.GERIR_ACOES,
        ("GET", "/api/alertas"): Permissao.VER,
        ("GET", "/api/alertas/{alerta_id}"): Permissao.VER,
        ("POST", "/api/alertas/{alerta_id}/nao-lido"): Permissao.VER,
        ("POST", "/api/alertas/marcar-lidos"): Permissao.VER,
        ("POST", "/api/chat/perguntas"): Permissao.USAR_CHATBOT,
        ("GET", "/api/chat/historico"): Permissao.USAR_CHATBOT,  # escopo=global exige VER_AUDITORIA (D007-03)
        ("GET", "/api/chat/perguntas/{pergunta_id}"): Permissao.USAR_CHATBOT,  # só a dona (404 para as demais)
    }
    for chave, permissao in esperado.items():
        assert por_rota.get(chave) == {permissao}, chave


# ---- revisão -------------------------------------------------------------------------------------------


@pytest.mark.parametrize("usuario", ["ana", "leo"])
def test_fila_e_detalhe_da_revisao(semeado, usuario):
    c = _cliente(semeado, usuario)
    fila = c.get("/api/revisao")
    assert fila.status_code == 200, fila.text
    linhas = fila.json()["diagnosticos"]
    assert linhas and all(x["href"] == f"/revisao/{x['id']}" for x in linhas)
    estados = [x["estado"] for x in linhas]
    assert estados == sorted(estados, key=lambda e: e != "aguardando_revisao")
    assert any(x["razoes"] for x in linhas)
    assert {"baixa_confianca", "contrato_licitacao"} <= {d["codigo"] for x in linhas for d in x["destaques"]}
    assert all(x["estado"] == "aprovado" for x in c.get("/api/revisao?estado=aprovado").json()["diagnosticos"])
    r = c.get("/api/revisao?estado=outro")
    assert r.status_code == 422 and set(r.json()["campos"]) == {"estado"}
    for x in linhas:
        d = c.get(x["href"].replace("/revisao", "/api/revisao", 1))
        assert d.status_code == 200, d.text
        d = esquemas.DetalheRevisao.model_validate(d.json())
        assert d.diag.id == x["id"] and d.numero_base == d.diag.versao.numero and d.versoes[0].vigente
        assert d.razoes == x["razoes"]
        assert d.pode_decidir is (usuario == "ana" and d.decisao is None)
        if usuario == "leo":
            assert d.pode_gerar is False
    assert c.get("/api/revisao/nao-e-uuid").status_code == 404
    assert c.get("/api/revisao/00000000-0000-0000-0000-000000000000").json()["erro"] == "nao_encontrado"


def test_decisao_com_csrf_conflito_justificativa_e_plano(semeado):
    did = _diag(semeado, "Resolução CGIBS nº 38")
    ana = _cliente(semeado)
    numero = ana.get(f"/api/revisao/{did}").json()["numero_base"]
    url = f"/api/revisao/{did}/aprovar"

    r = _post(ana, url, {"justificativa": JUSTIFICATIVA, "numero_base": numero}, csrf=False)
    assert r.status_code == 403 and r.json()["erro"] == "csrf"
    r = _post(ana, url, {"justificativa": "curta", "numero_base": numero})
    assert r.status_code == 422 and list(r.json()["campos"]) == ["justificativa"]
    assert "pelo menos 10" in r.json()["campos"]["justificativa"]
    r = _post(ana, url, {"justificativa": JUSTIFICATIVA, "numero_base": numero + 1})
    assert r.status_code == 409 and r.json()["erro"] == "conflito" and "mudou" in r.json()["mensagem"]
    r = _post(ana, url, {"justificativa": JUSTIFICATIVA})
    assert r.status_code == 422 and r.json()["campos"] == {"numero_base": "Campo obrigatório."}
    assert not _q(semeado, "SELECT 1 FROM revisao.decisao WHERE diagnostico_id = %s", (did,))

    r = _post(ana, url, {"justificativa": JUSTIFICATIVA, "numero_base": numero})
    assert r.status_code == 200, r.text
    corpo = esquemas.ResultadoRevisao.model_validate(r.json())
    assert corpo.revisao.decisao.decisao == "aprovado" and corpo.revisao.pode_decidir is False
    assert corpo.revisao.pode_gerar is True and "aprovado" in corpo.mensagem
    r = _post(ana, f"/api/revisao/{did}/descartar", {"justificativa": JUSTIFICATIVA, "numero_base": numero})
    assert r.status_code == 409 and "já decidiu" in r.json()["mensagem"]
    aud = _q(
        semeado,
        "SELECT ator, perfil FROM nucleo.auditoria "
        "WHERE entidade = 'revisao.decisao' AND depois->>'diagnostico_id' = %s",
        (did,),
    )
    assert [(a["ator"], a["perfil"]) for a in aud] == [("ana", "administradora")]

    # plano de ação: as linhas propostas (RN16/RN19 obrigatórias), editadas e enviadas
    p = ana.get(f"/api/revisao/{did}/gerar-acoes")
    assert p.status_code == 200, p.text
    proposta = esquemas.PropostaAcoes.model_validate(p.json())
    assert proposta.linhas and {o.valor for o in proposta.acompanhantes} >= {"ana"}
    assert {a.valor for a in proposta.areas} >= {"fiscal", "juridico"} and proposta.presumidos[0].id == "fis-d006-01"
    linhas = [
        {
            "origem": x.origem,
            "indice": x.indice,
            "incluir": True,
            "descricao": x.descricao,
            "executor_area": x.executor_area or "fiscal",
            "acompanhante": "ana",
            "prazo": (x.prazo or tempo.hoje_local_de(AGORA)).isoformat(),
            "esforco": x.esforco,
        }
        for x in proposta.linhas
    ]
    sem_acompanhante = [dict(linhas[0], acompanhante=None), *linhas[1:]]
    r = _post(
        ana, f"/api/revisao/{did}/acoes", {"justificativa": "Plano conforme o diagnóstico.", "linhas": sem_acompanhante}
    )
    assert r.status_code == 422 and "acompanhante" in r.json()["campos"]["linhas.0"]
    r = _post(ana, f"/api/revisao/{did}/acoes", {"justificativa": "Plano conforme o diagnóstico.", "linhas": linhas})
    assert r.status_code == 200, r.text
    assert len(r.json()["acao_ids"]) == len(linhas) and r.json()["href"] == "/acoes"
    assert ana.get(f"/api/revisao/{did}/gerar-acoes").status_code == 409
    r = _post(ana, f"/api/revisao/{did}/acoes", {"justificativa": "Plano conforme o diagnóstico.", "linhas": linhas})
    assert r.status_code == 409


def test_ajuste_recusa_valor_e_cria_versao_humana(semeado):
    did = _diag(semeado, "Resolução CGIBS nº 38")
    ana = _cliente(semeado)
    numero = ana.get(f"/api/revisao/{did}").json()["numero_base"]
    corpo = {"como_contornar": "", "justificativa": "Texto mais claro para o time.", "numero_base": numero}
    r = _post(ana, f"/api/revisao/{did}/ajustar", {**corpo, "como_afeta": "Custo de R$ 10 mil por mês."})
    assert r.status_code == 422 and "valor monetário" in r.json()["campos"]["como_afeta"]
    r = _post(ana, f"/api/revisao/{did}/ajustar", {**corpo, "como_afeta": "x" * 5001})
    assert r.status_code == 422 and "limite é 5000" in r.json()["campos"]["como_afeta"]
    r = _post(ana, f"/api/revisao/{did}/ajustar", {**corpo, "como_afeta": "A rotina mensal de apuração muda."})
    assert r.status_code == 200, r.text
    rev = r.json()["revisao"]
    assert rev["decisao"]["decisao"] == "ajustado" and rev["numero_base"] == numero + 1
    assert [(v["numero"], v["origem"]) for v in rev["versoes"]] == [(numero + 1, "humano"), (numero, "ia")]


def test_leitura_recebe_403_nos_posts_com_auditoria(semeado):
    did = _diag(semeado, "Resolução CGIBS nº 38")
    a = _acao(semeado, origem="regra_rn16")
    leo = _cliente(semeado, "leo")
    antes = _negados(semeado, "perfil")
    decisao = {"justificativa": JUSTIFICATIVA, "numero_base": 1}
    tentativas = [
        (f"/api/revisao/{did}/aprovar", decisao),
        (f"/api/revisao/{did}/descartar", decisao),
        (f"/api/revisao/{did}/ajustar", {**decisao, "como_afeta": "Muda a rotina."}),
        (f"/api/revisao/{did}/acoes", {"justificativa": JUSTIFICATIVA, "linhas": []}),
        (f"/api/acoes/{a['id']}/status", {"status": "em_andamento", "numero_base": a["numero"]}),
        (f"/api/acoes/{a['id']}/concluir", {"justificativa": JUSTIFICATIVA, "numero_base": a["numero"]}),
        (f"/api/acoes/{a['id']}/cancelar", {"justificativa": JUSTIFICATIVA, "numero_base": a["numero"]}),
    ]
    for url, corpo in tentativas:
        r = _post(leo, url, corpo)
        assert r.status_code == 403 and r.json()["erro"] == "perfil", url
    r = leo.post(
        f"/api/acoes/{a['id']}/evidencias",
        data={"tipo": "link", "url": "https://exemplo.invalid/x", "descricao": "Tentativa"},
        headers={"Origin": URL_BASE, "X-CSRF-Token": leo.csrf_token},
    )
    assert r.status_code == 403 and r.json()["erro"] == "perfil"
    assert leo.get(f"/api/revisao/{did}/gerar-acoes").status_code == 403
    assert _negados(semeado, "perfil") - antes == len(tentativas) + 2
    rotas = {
        x["depois"]["rota"] for x in _q(semeado, "SELECT depois FROM nucleo.auditoria WHERE operacao = 'acesso_negado'")
    }
    # o modelo da rota sai sem o prefixo `/api` do roteador pai (FastAPI 0.165), sem o `:uuid` das telas
    assert {"/revisao/{diagnostico_id}/aprovar", "/acoes/{acao_id}/evidencias"} <= rotas
    assert not _q(semeado, "SELECT 1 FROM revisao.decisao WHERE diagnostico_id = %s", (did,))


# ---- plano de ação -------------------------------------------------------------------------------------


@pytest.mark.parametrize("usuario", ["ana", "leo"])
def test_lista_de_acoes_na_ordem_da_regra_com_sugestao(semeado, usuario):
    c = _cliente(semeado, usuario)
    r = c.get("/api/acoes")
    assert r.status_code == 200, r.text
    lista = esquemas.ListaAcoes.model_validate(r.json())
    abertas = [x for x in lista.acoes if x.posicao is not None]
    assert [x.posicao for x in abertas] == list(range(1, len(abertas) + 1))
    assert abertas[0].comece_por_aqui and all(x.motivo for x in abertas)
    assert all(x.href == f"/acoes/{x.id}" and x.item_href.startswith("/itens/") for x in lista.acoes)
    assert any(x.situacao_prazo == "escalar" for x in lista.acoes)
    s = lista.sugestao_ia
    assert s is not None and s.diverge and s.por_prazo and s.por_esforco and s.por_prazo.id != s.por_esforco.id
    assert lista.pode_gerir is (usuario == "ana")
    assert {p.id for p in lista.presumidos} == {"fis-d006-13", "fis-d006-05", "ti-antivirus"}
    so_abertas = c.get("/api/acoes?estado=abertas").json()["acoes"]
    assert so_abertas and all(x["status"] in ("a_fazer", "em_andamento") for x in so_abertas)
    acomp = lista.acompanhantes[0]
    assert all(x["acompanhante"] == acomp for x in c.get(f"/api/acoes?acompanhante={acomp}").json()["acoes"])
    assert set(c.get("/api/acoes?acompanhante=ninguem&estado=x").json()["campos"]) == {"estado"}
    assert c.get("/api/acoes?acompanhante=ninguem").json()["campos"] == {
        "acompanhante": "Nenhuma ação tem este acompanhante fiscal."
    }
    d = c.get(f"/api/acoes/{abertas[0].id}")
    assert d.status_code == 200
    d = esquemas.DetalheAcao.model_validate(d.json())
    assert d.acao.id == abertas[0].id and d.versoes[0].vigente and d.limites.max_mb == 25
    assert "jpeg" not in d.limites.aceita and d.transicoes


def test_iniciar_pela_sugestao_conflito_e_cancelar(semeado):
    d = _acao(semeado, contem="Testar a emissão")
    ana = _cliente(semeado)
    url = f"/api/acoes/{d['id']}/status"
    r = _post(ana, url, {"status": "concluida", "numero_base": d["numero"]})
    assert r.status_code == 422 and set(r.json()["campos"]) == {"status"}
    r = _post(ana, url, {"status": "em_andamento", "escolha": "ia", "numero_base": d["numero"]})
    assert r.status_code == 200, r.text
    acao = r.json()["acao"]
    assert acao["acao"]["status"] == "em_andamento" and acao["acao"]["numero_base"] == d["numero"] + 1
    assert acao["transicoes"] == ["concluir", "cancelar"]
    assert _q(semeado, "SELECT escolha FROM revisao.acao_vigente WHERE id = %s", (d["id"],))[0]["escolha"] == "ia"
    r = _post(ana, url, {"status": "em_andamento", "numero_base": d["numero"]})
    assert r.status_code == 409 and r.json()["erro"] == "conflito"
    m = _acao(semeado, contem="modelo de nota")
    r = _post(ana, f"/api/acoes/{m['id']}/cancelar", {"justificativa": "curta", "numero_base": m["numero"]})
    assert r.status_code == 422 and "pelo menos 10" in r.json()["campos"]["justificativa"]
    r = _post(
        ana,
        f"/api/acoes/{m['id']}/cancelar",
        {"justificativa": "Fica a cargo do fornecedor.", "numero_base": m["numero"]},
    )
    assert r.status_code == 200 and r.json()["acao"]["acao"]["status"] == "cancelada"
    assert (
        _post(
            ana, f"/api/acoes/{m['id']}/cancelar", {"justificativa": JUSTIFICATIVA, "numero_base": m["numero"] + 1}
        ).status_code
        == 409
    )
    assert ana.get("/api/acoes/00000000-0000-0000-0000-000000000000").status_code == 404


def test_upload_de_evidencia_multipart_pela_api(semeado):
    a = _acao(semeado, origem="regra_rn16")
    aid = str(a["id"])
    ana = _cliente(semeado)
    url = f"/api/acoes/{aid}/evidencias"
    cab = {"Origin": URL_BASE, "X-CSRF-Token": ana.csrf_token}
    pdf = pdf_ficticio("Parecer ficticio")

    # CSRF só no corpo (como o formulário das telas) não vale na API
    r = ana.post(
        url,
        data={"tipo": "link", "url": "https://exemplo.invalid/p", "descricao": "Parecer", "csrf_token": ana.csrf_token},
        headers={"Origin": URL_BASE},
    )
    assert r.status_code == 403 and r.json()["erro"] == "csrf"
    r = ana.post(
        url,
        data={"tipo": "arquivo", "descricao": "Parecer"},
        files={"arquivo": ("parecer.pdf", b"isto nao e pdf", "application/pdf")},
        headers=cab,
    )
    assert r.status_code == 422 and "não corresponde" in r.json()["campos"]["arquivo"]
    r = ana.post(url, data={"tipo": "arquivo", "descricao": "Parecer"}, headers=cab)
    assert r.status_code == 422 and r.json()["campos"] == {"arquivo": "Escolha o arquivo da evidência."}
    r = ana.post(url, data={"tipo": "link", "url": "http://inseguro.invalid", "descricao": "x"}, headers=cab)
    assert r.status_code == 422 and "https://" in r.json()["campos"]["url"]
    r = ana.post(url, data={"tipo": "outro", "descricao": "x"}, headers=cab)
    assert r.status_code == 422 and set(r.json()["campos"]) == {"tipo"}
    r = ana.post(
        url,
        content=b"x",
        headers={**cab, "Content-Type": "multipart/form-data; boundary=x", "Content-Length": str(27 * 1024 * 1024)},
    )
    assert r.status_code == 413 and r.json()["erro"] == "corpo_grande"
    # concluir a do jurídico exige arquivo (RN16)
    r = ana.post(
        url,
        data={"tipo": "link", "url": "https://exemplo.invalid/parecer", "descricao": "Link do parecer"},
        headers=cab,
    )
    assert r.status_code == 200, r.text
    r = _post(
        ana,
        f"/api/acoes/{aid}/concluir",
        {"justificativa": "Parecer recebido do jurídico.", "numero_base": a["numero"]},
    )
    assert r.status_code == 422 and "arquivo" in r.json()["campos"]["geral"]

    r = ana.post(
        url,
        data={"tipo": "arquivo", "descricao": "Parecer do jurídico (fictício)"},
        files={"arquivo": ("parecer.pdf", pdf, "application/pdf")},
        headers=cab,
    )
    assert r.status_code == 200, r.text
    corpo = esquemas.ResultadoAcao.model_validate(r.json())
    assert corpo.mensagem == "Evidência anexada."
    ev = next(e for e in corpo.acao.evidencias if e.tipo == "arquivo")
    assert ev.href == f"/acoes/{aid}/evidencias/{ev.id}" and ev.sem_antivirus and ev.nome_original == "parecer.pdf"
    baixado = ana.get(ev.href)  # o download continua na rota atual
    assert baixado.status_code == 200 and baixado.content == pdf
    assert baixado.headers["content-disposition"].startswith("attachment;")
    aud = _q(
        semeado,
        "SELECT ator FROM nucleo.auditoria "
        "WHERE entidade = 'revisao.evidencia' AND operacao = 'upload' AND entidade_id = %s",
        (ev.id,),
    )
    assert [x["ator"] for x in aud] == ["ana"]
    r = _post(
        ana,
        f"/api/acoes/{aid}/concluir",
        {"justificativa": "Parecer recebido do jurídico.", "numero_base": a["numero"]},
    )
    assert r.status_code == 200 and r.json()["acao"]["acao"]["status"] == "concluida"
    r = ana.post(
        url,
        data={"tipo": "link", "url": "https://exemplo.invalid/depois", "descricao": "Depois de concluída"},
        headers=cab,
    )
    assert r.status_code == 409


# ---- alertas -------------------------------------------------------------------------------------------


def test_alertas_lista_detalhe_e_leitura(semeado):
    ana = _cliente(semeado)
    r = ana.get("/api/alertas")
    assert r.status_code == 200, r.text
    lista = esquemas.ListaAlertas.model_validate(r.json())
    assert lista.alertas and lista.contagem.nao_lidos == lista.contagem.total > 0
    assert lista.resumos and all(x.href == f"/alertas/{x.id}" for x in lista.resumos)
    assert "resumo_diario" not in {t.valor for t in lista.tipos} and lista.presumidos
    alvo = lista.alertas[0]
    assert alvo.lido is False and alvo.href == f"/alertas/{alvo.id}"

    d = ana.get(f"/api/alertas/{alvo.id}")
    assert d.status_code == 200, d.text
    d = esquemas.DetalheAlerta.model_validate(d.json())
    assert d.alerta.lido is True  # abrir marca como lido
    assert d.corpo_html and d.corpo_blocos and d.corpo_blocos.titulo
    assert "<" not in json.dumps(d.corpo_blocos.model_dump(), ensure_ascii=False)  # texto puro, sem marcação
    depois = ana.get("/api/alertas").json()["contagem"]
    assert depois["nao_lidos"] == lista.contagem.nao_lidos - 1
    assert ana.get("/api/alertas?estado=lidos").json()["alertas"][0]["id"] == alvo.id

    r = _post(ana, f"/api/alertas/{alvo.id}/nao-lido")
    assert r.status_code == 200 and r.json()["nao_lidos"] == lista.contagem.nao_lidos
    assert _post(ana, f"/api/alertas/{alvo.id}/nao-lido", csrf=False).status_code == 403

    ids = [a.id for a in lista.alertas[:2]]
    r = _post(ana, "/api/alertas/marcar-lidos", {"ids": ids})
    assert r.status_code == 200 and r.json()["marcados"] == 2 and r.json()["nao_lidos"] == lista.contagem.nao_lidos - 2
    r = _post(ana, "/api/alertas/marcar-lidos", {"ids": ids, "filtros": {"tipo": "falha_coleta"}})
    assert r.status_code == 422 and set(r.json()["campos"]) == {"geral"}
    r = _post(ana, "/api/alertas/marcar-lidos", {"filtros": {"tipo": "inexistente"}})
    assert r.status_code == 422 and set(r.json()["campos"]) == {"filtros.tipo"}
    assert ana.get("/api/alertas?tipo=inexistente").status_code == 422
    r = _post(ana, "/api/alertas/marcar-lidos", {})
    assert r.status_code == 200 and r.json()["nao_lidos"] == 0
    # a leitura é por pessoa: o leo continua com tudo não lido
    leo = _cliente(semeado, "leo")
    assert leo.get("/api/alertas").json()["contagem"]["nao_lidos"] == lista.contagem.total

    clearai = _q(semeado, "SELECT id FROM alertas.alerta WHERE lista <> 'fiscal' LIMIT 1")
    if clearai:
        assert ana.get(f"/api/alertas/{clearai[0]['id']}").status_code == 404
    assert ana.get("/api/alertas/nao-e-uuid").status_code == 404


# ---- chatbot -------------------------------------------------------------------------------------------


def test_chat_mascara_cpf_e_historico_proprio_ou_global(semeado):
    leo = _cliente(semeado, "leo")
    r = _post(leo, "/api/chat/perguntas", {"pergunta": f"O cliente {CPF_FICTICIO} entra no split payment?"})
    assert r.status_code == 200, r.text
    assert CPF_FICTICIO not in r.text and "52998224725" not in r.text
    corpo = esquemas.ResultadoPergunta.model_validate(r.json())
    assert corpo.pergunta == "O cliente [CPF] entra no split payment?" and corpo.modo_demo
    assert corpo.mascaras.model_dump() == {"cnpj": 0, "cpf": 1, "cliente_publico": 0, "cliente_privado": 0,
                                           "fornecedor": 0}  # fmt: skip
    assert "sinais" not in r.json()["resposta"]
    assert any("mascarad" in m for m in corpo.resposta.mensagens_fixas)
    r = _post(leo, "/api/chat/perguntas", {"pergunta": "   "})
    assert r.status_code == 422 and r.json()["campos"] == {"pergunta": "Escreva a pergunta."}
    assert _post(leo, "/api/chat/perguntas", {"pergunta": "Oi"}, csrf=False).status_code == 403

    ana = _cliente(semeado)
    r = _post(ana, "/api/chat/perguntas", {"pergunta": "Quando começa o split payment do IBS?"})
    assert r.status_code == 200
    resp = r.json()["resposta"]
    if resp["resultado"] == "respondida":
        ns = {c["n"] for c in resp["citacoes"]}
        assert resp["frases"] and all(set(f["citacoes"]) <= ns for f in resp["frases"])
        assert all(c["vigente"] and c["origem"] in ("norma", "diagnostico") for c in resp["citacoes"])
        assert all((c["origem"] == "diagnostico") == (c["rotulo"] is not None) for c in resp["citacoes"])

    # D007-03/D007-12: cada pessoa vê o próprio histórico; o global é só das administradoras
    h = leo.get("/api/chat/historico")
    assert h.status_code == 200 and h.json()["escopo"] == "proprio"
    perguntas = [x["pergunta"] for x in h.json()["linhas"]]
    assert "O cliente [CPF] entra no split payment?" in perguntas and CPF_FICTICIO not in h.text
    assert "Quando começa o split payment do IBS?" not in perguntas
    assert all(x["ator_nome"] == h.json()["linhas"][0]["ator_nome"] for x in h.json()["linhas"])
    proibido = leo.get("/api/chat/historico?escopo=global")
    assert proibido.status_code == 403 and proibido.json()["erro"] == "perfil"
    assert leo.get("/api/chat/historico?escopo=outro").status_code == 422
    g = ana.get("/api/chat/historico?escopo=global")
    assert g.status_code == 200 and g.json()["escopo"] == "global"
    glob = esquemas.HistoricoChat.model_validate(g.json())
    perguntas = [x.pergunta for x in glob.linhas]
    assert {"O cliente [CPF] entra no split payment?", "Quando começa o split payment do IBS?"} <= set(perguntas)
    respondida = next(x for x in glob.linhas if x.resultado == "respondida" and x.fontes)
    assert respondida.config_sha256 and respondida.prompt_versao in (1, 2, 3, 4)
    assert all("trecho" not in f for x in g.json()["linhas"] for f in x["fontes"])  # sem o texto do trecho


# ---- resumo do dia -------------------------------------------------------------------------------------


def test_resumo_do_dia_contagens_e_todas(semeado):
    ana = _cliente(semeado)
    r = ana.get("/api/resumo-do-dia").json()
    n = r["contagens"]
    pendentes = _q(
        semeado,
        "SELECT count(*) AS n FROM diagnostico.vigente v JOIN diagnostico.situacao s ON s.pedido_id = v.pedido_id "
        "WHERE s.estado_revisao = 'aguardando_revisao'",
    )[0]["n"]
    assert n["revisoes_pendentes"] == pendentes > 0
    assert n["alertas_nao_lidos"] == ana.get("/api/alertas").json()["contagem"]["nao_lidos"] > 0
    acoes = ana.get("/api/acoes?estado=abertas").json()["acoes"]
    hoje = tempo.hoje_local_de(AGORA).isoformat()
    assert n["acoes_atrasadas"] == sum(x["prazo"] < hoje for x in acoes) > 0
    assert n["normas_alta_novas"] >= 1
    todas = ana.get("/api/resumo-do-dia?todas=1").json()
    assert len(todas["frases"]) == todas["total_frases"] == r["total_frases"] and todas["ha_mais"] is False
    assert todas["frases"][: len(r["frases"])] == r["frases"]
    if r["total_frases"] > 7:
        assert len(r["frases"]) == 7 and r["ha_mais"]


# ---- privacidade ---------------------------------------------------------------------------------------


def _sensiveis(semeado) -> list[str]:
    """CNPJ (cru e com máscara) e razão social das cargas de referência semeadas (as fixtures da 003)."""
    saida: set[str] = set()
    for r in _q(
        semeado,
        """SELECT cnpj, razao_social FROM referencia.cliente_publico_vigente
           UNION SELECT cnpj, razao_social FROM referencia.fornecedor_vigente""",
    ):
        saida |= {r["cnpj"], cnpj.formatar(r["cnpj"]), r["razao_social"]}
    return sorted(s.casefold() for s in saida if s and len(s) > 5)


def test_leitura_nao_ve_cnpj_nem_razao_social(semeado):
    sensiveis = _sensiveis(semeado)
    assert sensiveis, "a semente da 003 deveria ter cargas de referência"
    leo = _cliente(semeado, "leo")
    respostas = [leo.get(u) for u in ("/api/revisao", "/api/acoes", "/api/alertas", "/api/resumo-do-dia?todas=1")]
    respostas += [leo.get(f"/api/revisao/{x['id']}") for x in respostas[0].json()["diagnosticos"]]
    respostas += [leo.get(f"/api/acoes/{x['id']}") for x in respostas[1].json()["acoes"]]
    respostas += [leo.get(f"/api/alertas/{x['id']}") for x in respostas[2].json()["alertas"]]
    respostas.append(_post(leo, "/api/chat/perguntas", {"pergunta": "Quais fornecedores do Simples são afetados?"}))
    assert all(r.status_code == 200 for r in respostas), [r.status_code for r in respostas]
    texto = " ".join(r.text for r in respostas).casefold()
    vazados = [s for s in sensiveis if s in texto]
    assert vazados == [], f"{len(vazados)} valores sensíveis no JSON da leitura"
