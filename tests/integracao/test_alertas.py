"""Alertas (spec 009) com o banco: semente 009, dedup (CA009-08), continuação com In-Reply-To (C3), episódio de
falha de coleta (CA009-07), travas no banco, privacidade (CA009-06) e a tela `/alertas` (lista fiscal, leitura)."""

from __future__ import annotations

import email
import uuid
from datetime import UTC, date, datetime, timedelta
from email import policy

import psycopg
import pytest

from painel import demo
from painel.alertas import consultas, entrega, motor
from painel.alertas.canais.arquivo import CanalArquivo
from painel.coleta import catalogo
from painel.nucleo import banco as nbanco
from painel.nucleo import eventos
from painel.nucleo.arquivos import Armazenamento
from painel.nucleo.eventos import esquemas
from painel.nucleo.ia.privacidade import GuardaPrivacidade
from tests.apoio.web import URL_BASE, ClienteWeb, app_de_teste
from tests.integracao.perfil_aux import RAIZ

pytestmark = pytest.mark.integracao

HOJE = date(2026, 12, 1)


@pytest.fixture
def semeado(banco, tmp_path, monkeypatch):
    monkeypatch.chdir(RAIZ)
    monkeypatch.setenv("PAINEL_AMBIENTE", "demo")
    monkeypatch.setenv("PAINEL_ALERTAS_SAIDA_DIR", str(tmp_path / "saida"))
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        with con.transaction():
            catalogo.sincronizar(con, RAIZ / "config" / "fontes.yaml", ator="teste", justificativa="carga de teste")
        resumo = demo.semear(con, ["009"], HOJE, armazenamento=Armazenamento(tmp_path / "arquivos"))
        # destinatários das contas de teste da web (ana = administradora)
        con.execute(
            "INSERT INTO alertas.destinatario (lista, endereco, nome, ator_id, criado_por) "
            "VALUES ('fiscal', 'ana@demo.invalid', 'Ana (teste)', 'teste:ana', 'teste')"
        )
    return banco, tmp_path / "saida", resumo


def _contar(con, **filtro) -> int:
    where = " AND ".join(f"{k} = %({k})s" for k in filtro) or "true"
    return con.execute(f"SELECT count(*) AS n FROM alertas.alerta WHERE {where}", filtro).fetchone()["n"]


def _agora(con) -> datetime:
    return con.execute("SELECT now() AS agora").fetchone()["agora"]


def test_semente_009_e_idempotente(semeado, tmp_path):
    banco, saida, resumo = semeado
    r = resumo["009"]
    assert r["eventos_publicados"] == 2 and r["previa_semanal"]
    assert r["entregas"].get("sucesso", 0) >= 1
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        antes = _contar(con)
        assert _contar(con, lista="fiscal", tipo_alerta="falha_coleta") == 1
        assert _contar(con, lista="equipe_clearai", tipo_alerta="falha_coleta") == 1
        assert _contar(con, lista="equipe_clearai", tipo_alerta="seguranca") == 1
        assert _contar(con, lista="fiscal", tipo_alerta="seguranca") == 0
        assert _contar(con, lista="equipe_clearai", categoria="conteudo") == 0
        assert _contar(con, tipo_alerta="resumo_semanal", previa=True) == 1
        # a prévia não gera entrega
        assert not con.execute(
            "SELECT 1 FROM alertas.entrega e JOIN alertas.alerta a ON a.id = e.alerta_id WHERE a.previa"
        ).fetchone()
        assert list((saida / "fiscal").rglob("*.eml"))
        segunda = demo.semear(con, ["009"], HOJE, armazenamento=Armazenamento(tmp_path / "arquivos"))["009"]
        assert segunda["eventos_publicados"] == 0 and segunda["destinatarios_novos"] == 0
        assert _contar(con) == antes


def _evento_alta(con) -> dict:
    return con.execute(
        """SELECT e.* FROM nucleo.evento e JOIN alertas.alerta a ON a.chave_dedup = 'alta:' || (e.payload->>'item_id')
                                                                                 || ':fiscal'
            WHERE e.tipo = 'relevancia.avaliada' AND e.payload->>'relevancia_final' = 'alta' ORDER BY e.id LIMIT 1"""
    ).fetchone()


def test_ca009_08_sem_duplicidade(semeado):
    banco, _, _ = semeado
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        ev = _evento_alta(con)
        assert ev is not None, "a semente devia ter um alerta alta individual"
        antes = _contar(con)
        with con.transaction():
            payload = dict(ev["payload"])
            payload["avaliacao_id"] = str(uuid.uuid4())
            payload["numero"] = payload["numero"] + 1
            eventos.publicar(con, esquemas.RelevanciaAvaliada.model_validate(payload), origem="teste")
            r = motor.processar(con, _agora(con))
        assert r.resultados["deduplicado"] == 1 and r.falhas == 0
        assert _contar(con) == antes


def test_complemento_com_pre_diagnostico_e_in_reply_to(semeado):
    banco, saida, _ = semeado
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        a = con.execute("""SELECT a.*,v.conteudo AS diagnostico,v.diagnostico_id FROM alertas.alerta a
          JOIN diagnostico.vigente v ON a.chave_dedup='complemento:' || v.diagnostico_id LIMIT 1""").fetchone()
        assert a and a["lista"] == "fiscal"
        pai = {"id": a["alerta_pai_id"]}
        assert pai["id"] and a["link"] == f"/revisao/{a['diagnostico_id']}"
        d = a["diagnostico"]
        for texto in (
            "Pré-diagnóstico — aguardando revisão, não é conclusão",
            d["efeito"],
            d["como_afeta"],
            *(x["acao"] for x in d["o_que_fazer"]),
            *(x["trecho"] for x in d["fundamento"]),
            a["link"],
        ):
            assert texto in a["corpo_texto"]
        arquivos = list(saida.rglob(f"{a['id']}-*.eml"))
        assert len(arquivos) == 1
        msg = email.message_from_bytes(arquivos[0].read_bytes(), policy=policy.default)
        assert msg["In-Reply-To"] == entrega.id_mensagem(str(pai["id"]))
        assert msg["References"] == msg["In-Reply-To"]
        assert msg["Subject"].startswith("Re: ")
        assert "@demo.invalid" in msg["To"]


def test_episodio_falha_de_coleta(semeado):
    banco, _, _ = semeado
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        fonte = con.execute("SELECT nome FROM coleta.fonte_vigente WHERE fonte_codigo = 'cgibs-resolucoes'").fetchone()
        agora = _agora(con)
        with con.transaction():
            eventos.publicar(
                con,
                esquemas.SemSucesso24h(
                    fonte_codigo="cgibs-resolucoes",
                    fonte_nome=fonte["nome"],
                    ultimo_sucesso_em=agora - timedelta(hours=40),
                    limiar_horas=24.0,
                ),
                origem="teste",
            )
            r = motor.processar(con, agora)
        assert r.resultados["suprimido_episodio"] == 1
        assert _contar(con, tipo_alerta="falha_coleta") == 2  # um por lista, no episódio inteiro
        with con.transaction():
            eventos.publicar(
                con,
                esquemas.FonteNormalizada(
                    fonte_codigo="cgibs-resolucoes",
                    fonte_nome=fonte["nome"],
                    voltou_em=agora,
                    falhou_desde=agora - timedelta(hours=40),
                ),
                origem="teste",
            )
            motor.processar(con, agora)
        assert _contar(con, tipo_alerta="normalizacao") == 2
        assert not con.execute(
            "SELECT 1 FROM alertas.episodio_aberto WHERE chave = 'falha:cgibs-resolucoes'"
        ).fetchone()


def test_c4_operacional_clearai_fora_do_horario_fica_agendado(semeado):
    banco, saida, _ = semeado
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        noite = datetime(2026, 12, 2, 2, 0, tzinfo=UTC)  # 23h de 01/12 em São Paulo
        with con.transaction():
            eventos.publicar(
                con,
                esquemas.SemSucesso24h(
                    fonte_codigo="cgibs-comunicados",
                    fonte_nome="Fonte de teste",
                    ultimo_sucesso_em=None,
                    limiar_horas=24.0,
                ),
                origem="teste",
            )
            motor.processar(con, noite)
            entrega.entregar(con, noite, CanalArquivo(saida))
        linhas = {
            r["lista"]: r
            for r in con.execute(
                """SELECT a.lista, s.resultado, s.agendada_para FROM alertas.alerta a
                     JOIN alertas.situacao_entrega s ON s.alerta_id = a.id
                    WHERE a.chave_agrupamento = 'falha:cgibs-comunicados'"""
            ).fetchall()
        }
        assert linhas["fiscal"]["resultado"] == "sucesso"
        assert linhas["equipe_clearai"]["resultado"] == "agendada"
        assert linhas["equipe_clearai"]["agendada_para"] == datetime(2026, 12, 2, 11, 0, tzinfo=UTC)  # 8h SP


def test_travas_no_banco(semeado):
    banco, _, _ = semeado
    with psycopg.connect(banco.url_app) as con:
        with pytest.raises(psycopg.errors.CheckViolation):
            con.execute(
                """INSERT INTO alertas.alerta (tipo_alerta, categoria, lista, chave_dedup, titulo, corpo_texto,
                                               corpo_html, modelo_versao)
                   VALUES ('relevancia_alta', 'conteudo', 'equipe_clearai', 'x', 't', 't', 't', 'v')"""
            )


def test_privacidade_nenhum_corpo_com_cnpj_ou_razao_social(semeado):
    banco, _, _ = semeado
    guarda = GuardaPrivacidade()
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        nomes = [
            r["n"].casefold()
            for r in con.execute(
                """SELECT razao_social AS n FROM referencia.cliente_publico_vigente
                   UNION SELECT razao_social FROM referencia.fornecedor_vigente"""
            ).fetchall()
            if r["n"] and len(r["n"]) > 5
        ]
        for a in con.execute("SELECT titulo, corpo_texto, corpo_html FROM alertas.alerta").fetchall():
            texto = " ".join((a["titulo"], a["corpo_texto"], a["corpo_html"]))
            from painel.alertas.corpo import _sem_ids_de_link

            assert guarda.encontrar(_sem_ids_de_link(texto)) == [], a["titulo"]
            assert not any(n in texto.casefold() for n in nomes), a["titulo"]
            assert "style=" not in a["corpo_html"].lower()


def _cliente(banco, usuario="ana") -> ClienteWeb:
    c = ClienteWeb(app_de_teste(banco.url_app))
    assert c.entrar(usuario).status_code == 200
    return c


def _post(c: ClienteWeb, url: str, corpo: dict | None = None, *, csrf: bool = True):
    cabecalhos = {"Origin": URL_BASE, **({"X-CSRF-Token": c.csrf_token} if csrf else {})}
    return c.post(url, json=corpo, headers=cabecalhos)


def test_web_lista_fiscal_e_leitura(semeado):
    """Pela API que o React usa (a tela Jinja2 saiu em 20/12/2026, ADR-100)."""
    banco, _, _ = semeado
    c = _cliente(banco)
    r = c.get("/api/alertas")
    assert r.status_code == 200, r.text[:500]
    rotulos = {a["tipo_rotulo"] for a in r.json()["alertas"]} | {x["tipo_rotulo"] for x in r.json()["resumos"]}
    assert "Falha de coleta" in rotulos and "Resumo semanal" in rotulos
    assert "Segurança: acesso bloqueado" not in r.text  # P10: a lista da equipe ClearAI não aparece
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        seg = con.execute("SELECT id FROM alertas.alerta WHERE lista = 'equipe_clearai' LIMIT 1").fetchone()["id"]
        fiscal = con.execute(
            "SELECT id FROM alertas.alerta WHERE lista = 'fiscal' AND NOT previa AND para_ator IS NULL"
            " ORDER BY criado_em LIMIT 1"
        ).fetchone()["id"]
        alheio = con.execute(  # aviso pessoal de outra pessoa (T17 da 009): não aparece para a ana
            "SELECT id FROM alertas.alerta WHERE lista = 'fiscal' AND para_ator IS NOT NULL"
            " AND para_ator <> 'teste:ana' LIMIT 1"
        ).fetchone()
        total = consultas.listar(con, "teste:ana").total
    assert c.get(f"/api/alertas/{seg}").status_code == 404
    assert c.get(f"/api/alertas/{uuid.uuid4()}").status_code == 404
    if alheio:
        assert c.get(f"/api/alertas/{alheio['id']}").status_code == 404
    d = c.get(f"/api/alertas/{fiscal}")
    assert d.status_code == 200 and d.json()["alerta"]["lido"] is True
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        assert consultas.listar(con, "teste:ana").nao_lidos == total - 1
        assert consultas.listar(con, "teste:leo").nao_lidos == total  # leitura é por pessoa
    assert _post(c, f"/api/alertas/{fiscal}/nao-lido", csrf=False).status_code == 403
    r = _post(c, f"/api/alertas/{fiscal}/nao-lido")
    assert r.status_code == 200 and r.json()["nao_lidos"] == total
    r = _post(c, "/api/alertas/marcar-lidos", {})
    assert r.status_code == 200 and r.json()["nao_lidos"] == 0
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        assert consultas.listar(con, "teste:ana").nao_lidos == 0
    assert c.get("/api/alertas?estado=nao_lidos").json()["alertas"] == []


def test_web_resumo_mostra_previa(semeado):
    banco, _, _ = semeado
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        rid = con.execute("SELECT id FROM alertas.alerta WHERE tipo_alerta = 'resumo_semanal'").fetchone()["id"]
    r = _cliente(banco, "leo").get(f"/api/alertas/{rid}")
    assert r.status_code == 200 and r.json()["alerta"]["previa"] is True
    assert "Novidades da semana" in r.json()["corpo_html"]


def test_enderecos_antigos_redirecionam_ao_react(semeado):
    """ADR-100: `/alertas` e `/alertas/{id}` (links dos e-mails e do Teams) só levam ao React, exigindo sessão; os
    formulários de leitura saíram (só a API)."""
    banco, _, _ = semeado
    c = _cliente(banco, "leo")
    aid = str(uuid.uuid4())
    casos = {
        "/alertas": "/app/alertas",
        "/alertas?estado=lidos&tipo=falha_coleta&pagina=2": "/app/alertas?estado=lidos&tipo=falha_coleta&pagina=2",
        f"/alertas/{aid}": f"/app/alertas/{aid}",
    }
    for origem, destino in casos.items():
        r = c.get(origem)
        assert (r.status_code, r.headers["location"]) == (303, destino), origem
    assert c.enviar("/alertas/marcar-lidos").status_code in (404, 405)
    assert c.enviar(f"/alertas/{aid}/nao-lido").status_code in (404, 405)


def test_sem_sessao_nao_mostra(semeado):
    banco, _, _ = semeado
    anonima = ClienteWeb(app_de_teste(banco.url_app))
    r = anonima.get("/alertas")
    assert r.status_code == 303 and r.headers["location"].startswith("/app/entrar?destino=")
    assert anonima.get("/api/alertas").status_code == 401
