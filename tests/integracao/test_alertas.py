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
from tests.apoio.web import ClienteWeb, app_de_teste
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


def test_continuacao_so_com_link_e_in_reply_to(semeado):
    banco, saida, _ = semeado
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        ev = _evento_alta(con)
        p = ev["payload"]
        diag = str(uuid.uuid4())
        with con.transaction():
            eventos.publicar(
                con,
                esquemas.DiagnosticoGerado(
                    item_id=p["item_id"],
                    diagnostico_id=diag,
                    versao_id=str(uuid.uuid4()),
                    pedido_id=str(uuid.uuid4()),
                    relevancia="alta",
                    efeito="negativo",
                    nivel="alta",
                    requer_juridico=False,
                    baixa_confianca=False,
                    vigencia_pendente=False,
                    tem_briefing=False,
                    rn19_aplicada=False,
                    qtd_sugestoes_beneficio=0,
                    linha_de_base=False,
                    titulo="Conteúdo que não pode ir no alerta",
                ),
                origem="teste",
            )
            agora = _agora(con)
            assert motor.processar(con, agora).falhas == 0
            entrega.entregar(con, agora, CanalArquivo(saida))
        a = con.execute("SELECT * FROM alertas.alerta WHERE chave_dedup = %s", (f"continuacao:{diag}",)).fetchone()
        pai = con.execute(
            "SELECT id FROM alertas.alerta WHERE chave_dedup = %s", (f"alta:{p['item_id']}:fiscal",)
        ).fetchone()
        assert a["alerta_pai_id"] == pai["id"]
        assert a["link"] == f"/revisao/diagnosticos/{diag}"
        assert "Pré-diagnóstico pronto para revisão" in a["corpo_texto"]
        assert "Conteúdo que não pode ir" not in a["corpo_texto"] + a["corpo_html"]
        arquivos = list(saida.rglob(f"{a['id']}-*.eml"))
        assert len(arquivos) == 1
        msg = email.message_from_bytes(arquivos[0].read_bytes(), policy=policy.default)
        assert msg["In-Reply-To"] == entrega.id_mensagem(str(pai["id"]))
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
    assert c.entrar(usuario).status_code == 303
    return c


def test_web_lista_fiscal_e_leitura(semeado):
    banco, _, _ = semeado
    c = _cliente(banco)
    r = c.get("/alertas")
    assert r.status_code == 200, r.text[:500]
    html = r.text
    assert "Falha de coleta" in html and "Resumo semanal" in html
    assert "Segurança: acesso bloqueado" not in html  # P10: a lista da equipe ClearAI não aparece
    assert "{'" not in html and ">None<" not in html and "Undefined" not in html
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
    assert c.get(f"/alertas/{seg}").status_code == 404
    assert c.get(f"/alertas/{uuid.uuid4()}").status_code == 404
    if alheio:
        assert c.get(f"/alertas/{alheio['id']}").status_code == 404
    d = c.get(f"/alertas/{fiscal}")
    assert d.status_code == 200 and "Marcar como não lido" in d.text
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        assert consultas.listar(con, "teste:ana").nao_lidos == total - 1
        assert consultas.listar(con, "teste:leo").nao_lidos == total  # leitura é por pessoa
    assert c.enviar(f"/alertas/{fiscal}/nao-lido", com_csrf=False).status_code == 403
    r = c.enviar(f"/alertas/{fiscal}/nao-lido")
    assert r.status_code == 303 and r.headers["location"].startswith("/alertas")
    r = c.enviar("/alertas/marcar-lidos")
    assert r.status_code == 303
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        assert consultas.listar(con, "teste:ana").nao_lidos == 0
    assert "Nenhum alerta não lido." in c.get("/alertas?estado=nao_lidos").text


def test_web_resumo_mostra_previa(semeado):
    banco, _, _ = semeado
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        rid = con.execute("SELECT id FROM alertas.alerta WHERE tipo_alerta = 'resumo_semanal'").fetchone()["id"]
    r = _cliente(banco, "leo").get(f"/alertas/{rid}")
    assert r.status_code == 200 and "Prévia do e-mail" in r.text and "Novidades da semana" in r.text


def test_sem_sessao_nao_mostra(semeado):
    banco, _, _ = semeado
    r = ClienteWeb(app_de_teste(banco.url_app)).get("/alertas")
    assert r.status_code in (303, 401) and "Falha de coleta" not in r.text
