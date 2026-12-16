"""Semeador de volume e medição (spec 008, T10; base do CA008-16).

`painel dev semear` grava N meses fictícios em SQL de massa (`painel/dev/volume.sql`). Aqui, com um volume pequeno
(1 mês, 6 oficiais e 3 complementares por dia útil): contagens, determinismo dos ids, idempotência, travas
(ambiente e perfil), invariantes do domínio (ação concluída com evidência, nenhum pedido de complementar, decisão
só depois de 3 dias), `ANALYZE` só com o dono das tabelas e o dashboard montando em cima do volume. A medição
roda contra o app de teste (sem navegador).
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import timedelta

import psycopg
import pytest

from painel import demo
from painel.coleta import catalogo
from painel.dev import medicao, volume
from painel.nucleo import banco as nbanco
from painel.nucleo import tempo
from painel.nucleo.arquivos import Armazenamento
from painel.nucleo.tempo import RelogioFalso
from tests.apoio.web import INICIO, SENHA, ClienteWeb, app_de_teste
from tests.integracao.perfil_aux import RAIZ

pytestmark = pytest.mark.integracao

HOJE = tempo.hoje_local(RelogioFalso(INICIO))
P = volume.ParametrosVolume(meses=1, oficiais_por_dia=6, complementares_por_dia=3)


def _dias_uteis() -> list:
    inicio = HOJE.replace(month=HOJE.month - 1) if HOJE.month > 1 else HOJE.replace(year=HOJE.year - 1, month=12)
    d, dias = inicio + timedelta(days=1), []
    while d <= HOJE:
        if d.isoweekday() < 6:
            dias.append(d)
        d += timedelta(days=1)
    return dias


def _id(chave: str) -> uuid.UUID:
    return uuid.UUID(hashlib.md5(f"volume:{chave}".encode(), usedforsecurity=False).hexdigest())  # id, como o SQL


@pytest.fixture
def base(banco, tmp_path, monkeypatch):
    """Fontes do catálogo + Perfil Fiscal (etapa 003 da demo): os pré-requisitos do semeador."""
    monkeypatch.chdir(RAIZ)
    monkeypatch.setenv("PAINEL_AMBIENTE", "demo")
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        with con.transaction():
            catalogo.sincronizar(con, RAIZ / "config" / "fontes.yaml", ator="teste", justificativa="carga de teste")
        demo.semear(con, ["003"], HOJE, armazenamento=Armazenamento(tmp_path / "arquivos"))
    return banco


def _volume(con: psycopg.Connection) -> int:
    return con.execute(
        "SELECT count(DISTINCT item_id) AS n FROM coleta.ocorrencia WHERE url LIKE 'https://volume.invalid/%'"
    ).fetchone()["n"]


def test_semeia_com_o_papel_da_aplicacao(base):
    dias = _dias_uteis()
    with nbanco.conectar(base.url_app, autocommit=True) as con:
        r = volume.semear(con, HOJE, P)
        assert r["ja_semeado"] is False
        assert (r["oficiais"], r["complementares"]) == (6 * len(dias), 3 * len(dias))
        assert r["itens"] == _volume(con) == 9 * len(dias)
        assert r["analisado"] is False  # painel_app não é dono das tabelas: avisa em vez de falhar

        # ids determinísticos: md5 de chaves estáveis (dia, papel, posição)
        chave = f"{dias[0].isoformat()}:oficial:1"
        assert con.execute("SELECT 1 FROM coleta.item WHERE id = %s", (_id(f"item:{chave}"),)).fetchone()

        # tudo dentro da janela e em dia útil (São Paulo)
        datas = con.execute(
            """SELECT DISTINCT (o.publicado_em AT TIME ZONE 'America/Sao_Paulo')::date AS d FROM coleta.ocorrencia o
                WHERE o.url LIKE 'https://volume.invalid/%'"""
        ).fetchall()
        assert {x["d"] for x in datas} == set(dias)

        # invariantes do domínio
        assert (
            con.execute(
                """SELECT count(*) AS n FROM diagnostico.pedido p JOIN coleta.item i ON i.id = p.item_id
                WHERE i.papel <> 'oficial'"""
            ).fetchone()["n"]
            == 0
        )
        assert (
            r["diagnosticos"]
            == con.execute(
                """SELECT count(*) AS n FROM relevancia.feed WHERE papel = 'oficial' AND relevancia IN ('alta', 'media')
                  AND url_fonte LIKE 'https://volume.invalid/%'"""
            ).fetchone()["n"]
        )
        assert (
            con.execute(
                """SELECT count(*) AS n FROM revisao.acao_vigente a
                WHERE a.status = 'concluida' AND a.qtd_evidencias = 0"""
            ).fetchone()["n"]
            == 0
        )
        assert (
            con.execute(
                """SELECT count(*) AS n FROM revisao.decisao d JOIN coleta.item i ON i.id = d.item_id
                WHERE (i.publicado_em AT TIME ZONE 'America/Sao_Paulo')::date > %s""",
                (HOJE - timedelta(days=3),),
            ).fetchone()["n"]
            == 0
        )
        # a fonte continua com a saúde real: as capturas do volume são refiltragem
        assert (
            con.execute(
                """SELECT count(*) AS n FROM coleta.captura WHERE url LIKE 'https://volume.invalid/%'
                  AND disparo <> 'refiltragem'"""
            ).fetchone()["n"]
            == 0
        )


def test_segunda_rodada_nao_grava_nada(base):
    with nbanco.conectar(base.url_app, autocommit=True) as con:
        primeira = volume.semear(con, HOJE, P)
        segunda = volume.semear(con, HOJE, P)
        assert segunda["ja_semeado"] is True
        assert segunda["itens"] == primeira["itens"] == _volume(con)
        assert segunda["diagnosticos"] == primeira["diagnosticos"]


def test_analyze_com_o_dono_das_tabelas(base):
    with nbanco.conectar(base.url_admin, autocommit=True) as con:
        r = volume.semear(con, HOJE, P)
        assert r["analisado"] is True
        tuplas = con.execute("SELECT reltuples FROM pg_class WHERE oid = 'coleta.item'::regclass").fetchone()
        assert tuplas["reltuples"] >= r["itens"]  # estatística atualizada pelo ANALYZE


def test_recusa_fora_de_dev_ou_demo(base, monkeypatch):
    monkeypatch.setenv("PAINEL_AMBIENTE", "producao")
    with nbanco.conectar(base.url_app, autocommit=True) as con:
        with pytest.raises(demo.SementeDemoRecusada):
            volume.semear(con, HOJE, P)
        assert _volume(con) == 0


def test_sem_perfil_nao_grava(banco, monkeypatch):
    monkeypatch.chdir(RAIZ)
    monkeypatch.setenv("PAINEL_AMBIENTE", "demo")
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        with con.transaction():
            catalogo.sincronizar(con, RAIZ / "config" / "fontes.yaml", ator="teste", justificativa="carga de teste")
        with pytest.raises(psycopg.errors.RaiseException, match="Perfil Fiscal ausente"):
            volume.semear(con, HOJE, P)
        assert _volume(con) == 0


def test_parametros_fora_do_intervalo(base):
    with nbanco.conectar(base.url_app, autocommit=True) as con:
        with pytest.raises(psycopg.errors.RaiseException, match="meses fora do intervalo"):
            volume.semear(con, HOJE, volume.ParametrosVolume(meses=25))
        assert _volume(con) == 0


def test_dashboard_e_medicao_sobre_o_volume(base):
    with nbanco.conectar(base.url_app, autocommit=True) as con:
        volume.semear(con, HOJE, P)
    c = ClienteWeb(app_de_teste(base.url_app))
    medicao.entrar(c, "ana", SENHA)  # o mesmo fluxo que o `painel dev medir` usa contra o servidor no ar
    for rota in ("/api/dashboard", "/api/prioridades", "/api/vigencias", "/api/zona-franca"):
        assert c.get(rota).status_code == 200, rota
    prioridades = c.get("/api/dashboard").json()["prioridades"]
    assert prioridades["total"] > 0, "com o volume, a semana tem prioridades (6 diagnósticos aguardando revisão)"
    assert len(prioridades["linhas"]) <= prioridades["limite"]
    series = medicao.medir_servidor(c, 5, rotas=("/api/dashboard",))
    assert len(series) == 1 and len(series[0].amostras_s) == 5
    assert all(x >= 0 for x in series[0].amostras_s)


def test_medicao_recusa_login_errado(base):
    c = ClienteWeb(app_de_teste(base.url_app))
    with pytest.raises(medicao.MedicaoRecusada, match="login recusado"):
        medicao.entrar(c, "ana", "senha-errada-de-teste")
