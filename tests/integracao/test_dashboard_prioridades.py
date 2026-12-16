"""Prioridades da semana com a 006 (spec 008 CA008-01, CA008-21; T02) sobre as sementes 005 → 006 → 008.

- Entre as ações vale a ordem sugerida da 006: a mesma ordem relativa do bloco "Plano de ação" (D008-11).
- Diagnóstico que substitui outro aprovado ou ajustado vem logo depois das atrasadas, com o selo; se o anterior não
  foi aprovado nem ajustado, segue a ordem comum, sem selo (D008-12, D006-28).
- `/prioridades` e `/api/prioridades` mostram a lista completa, sem o limite de 15.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from painel import demo
from painel.coleta import catalogo
from painel.dashboard import servico
from painel.diagnostico import persistencia
from painel.nucleo import banco as nbanco
from painel.nucleo import tempo
from painel.nucleo.arquivos import Armazenamento
from painel.nucleo.tempo import RelogioFalso
from painel.revisao import consultas as consultas_006
from tests.apoio.web import INICIO, ClienteWeb, app_de_teste
from tests.integracao.perfil_aux import RAIZ

pytestmark = pytest.mark.integracao

HOJE = tempo.hoje_local(RelogioFalso(INICIO))
# As ações da semente 006 vencem em 10 e 12 dias: seis dias depois, as duas entram na janela com a atrasada RN19.
DEPOIS = HOJE + timedelta(days=6)
SELO = "substitui diagnóstico anterior"


@pytest.fixture
def semeado(banco, tmp_path, monkeypatch):
    monkeypatch.chdir(RAIZ)
    monkeypatch.setenv("PAINEL_AMBIENTE", "demo")
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        with con.transaction():
            catalogo.sincronizar(con, RAIZ / "config" / "fontes.yaml", ator="teste", justificativa="carga de teste")
        demo.semear(con, ["006", "008"], HOJE, armazenamento=Armazenamento(tmp_path / "arquivos"))
    return banco


def _novo_diagnostico_do_item(con, anterior: dict, sufixo: str) -> str:
    """Um novo diagnóstico do mesmo item, copiando a versão 1 do anterior (o gatilho da 0021 liga os dois)."""
    pedido = persistencia.criar_pedido(
        con,
        item_id=str(anterior["item_id"]),
        relevancia="alta",
        motivo="relevancia",
        referencia_sla_em=datetime.now(UTC),
        agora=datetime.now(UTC),
        sla_min=60,
        chave_trabalho=f"diagnostico:{anterior['item_id']}:{sufixo}",
    )
    novo = con.execute(  # depois de todos os da semente (o relógio da semente pode estar à frente de now())
        """INSERT INTO diagnostico.diagnostico (item_id, pedido_id, criado_em)
           SELECT %s, %s, greatest(now(), max(criado_em) + interval '1 minute') FROM diagnostico.diagnostico
           RETURNING id""",
        (anterior["item_id"], pedido),
    ).fetchone()["id"]
    colunas = [
        r["column_name"]
        for r in con.execute(
            """SELECT column_name FROM information_schema.columns
                WHERE table_schema = 'diagnostico' AND table_name = 'diagnostico_versao'
                  AND column_name NOT IN ('id', 'diagnostico_id', 'criado_em') ORDER BY ordinal_position"""
        ).fetchall()
    ]
    lista = ", ".join(colunas)
    con.execute(
        f"""INSERT INTO diagnostico.diagnostico_versao (diagnostico_id, criado_em, {lista})
            SELECT %s, now(), {lista} FROM diagnostico.diagnostico_versao WHERE diagnostico_id = %s AND numero = 1""",
        (novo, anterior["diagnostico_id"]),
    )
    return str(novo)


def _anterior(con, estado: str) -> dict:
    return con.execute(
        """SELECT v.diagnostico_id, v.item_id FROM diagnostico.vigente v
             JOIN diagnostico.situacao s ON s.pedido_id = v.pedido_id
            WHERE s.estado_revisao = %s ORDER BY v.criado_em, v.diagnostico_id LIMIT 1""",
        (estado,),
    ).fetchone()


@pytest.fixture
def com_substituicoes(semeado):
    with nbanco.conectar(semeado.url_app, autocommit=True) as con:
        with con.transaction():
            aprovado, aguardando = _anterior(con, "aprovado"), _anterior(con, "aguardando_revisao")
            substituto = _novo_diagnostico_do_item(con, aprovado, "substituto")
            comum = _novo_diagnostico_do_item(con, aguardando, "comum")
    return semeado, substituto, comum


def test_ca008_21_ordem_da_006_e_selo_do_substituto(com_substituicoes):
    banco, substituto, comum = com_substituicoes
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        pr = servico.prioridades(con, DEPOIS, completo=True)
        plano = [a["id"] for a in consultas_006.acoes(con, DEPOIS, estado="abertas")]
    refs = [ln.ref_id for ln in pr.linhas]
    acoes = [ln for ln in pr.linhas if ln.tipo == "acao"]
    assert len(acoes) >= 3 and any(a.atrasada for a in acoes)
    # mesma ordem relativa do bloco "Plano de ação" (a 006 chama `ordem.ordenar`; a 008 não recalcula)
    assert [a.ref_id for a in acoes] == [x for x in plano if x in {a.ref_id for a in acoes}]
    assert all(a.motivo.startswith("Ordem do plano de ação: ") for a in acoes)
    # o substituto vem logo depois das atrasadas (se ele mesmo estiver atrasado, abre o grupo), com selo e razão
    linha = pr.linhas[refs.index(substituto)]
    atrasadas = [ln for ln in pr.linhas if ln.atrasada and ln.ref_id != substituto]
    assert refs.index(substituto) == (0 if linha.atrasada else len(atrasadas))
    assert linha.substitui_anterior and linha.razoes[0] == servico.RAZAO_SUBSTITUICAO
    # anterior aguardando revisão: substituição não conta (D006-28)
    outro = pr.linhas[refs.index(comum)]
    assert not outro.substitui_anterior and "substitui" not in outro.motivo


def test_selo_no_dashboard_e_lista_completa(com_substituicoes):
    banco, substituto, _comum = com_substituicoes
    c = ClienteWeb(app_de_teste(banco.url_app))
    assert c.entrar("ana").status_code == 303
    html = c.get("/").text
    bloco = html[html.index('id="bloco-prioridades"') : html.index('id="bloco-feed-governo"')]
    assert bloco.count(SELO) == 1 and f'href="/revisao/{substituto}"' in bloco
    pagina = c.get("/prioridades")
    assert pagina.status_code == 200 and "faixa-atualizacao" in pagina.text and pagina.text.count(SELO) == 1
    assert "Mostrando" not in pagina.text
    api = c.get("/api/prioridades")
    assert api.status_code == 200
    dados = api.json()
    linhas = dados["prioridades"]["linhas"]
    assert len(linhas) == dados["prioridades"]["total"] and dados["atualizacao"]
    assert [ln["ref_id"] for ln in linhas if ln["substitui_anterior"]] == [substituto]
    assert c.get("/api/dashboard").json()["prioridades"]["linhas"][0].keys() >= {"substitui_anterior"}


def test_prioridades_exige_sessao(semeado):
    c = ClienteWeb(app_de_teste(semeado.url_app))
    assert c.get("/prioridades").status_code in (303, 401)
    assert c.get("/api/prioridades").status_code == 401
