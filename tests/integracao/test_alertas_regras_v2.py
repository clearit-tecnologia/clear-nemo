"""Regras novas da 009 (plano §6.1; T02) com o banco: CA009-06, 07, 10, 11, episódios de infraestrutura, silêncio,
credenciais e falha alta para evento sem regra."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from psycopg.types.json import Jsonb

from painel.alertas import motor
from painel.coleta import catalogo
from painel.nucleo import banco as nbanco
from painel.nucleo import eventos
from painel.nucleo.eventos import esquemas as e
from painel.nucleo.ia.privacidade import GuardaPrivacidade
from tests.integracao.perfil_aux import RAIZ

pytestmark = pytest.mark.integracao

ANTES = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
CNPJ = "12.345.678/0001-90"


@pytest.fixture
def con(banco, monkeypatch):
    monkeypatch.chdir(RAIZ)
    with nbanco.conectar(banco.url_app, autocommit=True) as conexao:
        with conexao.transaction():
            catalogo.sincronizar(conexao, RAIZ / "config" / "fontes.yaml", ator="teste", justificativa="carga")
        for lista, endereco in (("fiscal", "fiscal@demo.invalid"), ("equipe_clearai", "alertas@demo.invalid")):
            conexao.execute(
                "INSERT INTO alertas.destinatario (lista, endereco, nome, criado_por) VALUES (%s, %s, 'x', 'teste')",
                (lista, endereco),
            )
        yield conexao


def _fonte(con) -> dict:
    return con.execute("SELECT codigo, nome FROM coleta.fonte_saude WHERE ativa ORDER BY codigo LIMIT 1").fetchone()


def _pub(con, *eventos_) -> None:
    with con.transaction():
        for ev in eventos_:
            eventos.publicar(con, ev, origem="teste")


def _proc(con) -> motor.ResultadoPassada:
    agora = con.execute("SELECT now() AS a").fetchone()["a"]
    return motor.processar(con, agora, fechar_janelas=True)


def _alertas(con, **filtro) -> list[dict]:
    where = " AND ".join(f"{k} = %({k})s" for k in filtro) or "true"
    return con.execute(f"SELECT * FROM alertas.alerta WHERE {where} ORDER BY criado_em, id", filtro).fetchall()


def _por_lista(con, tipo: str) -> dict[str, int]:
    saida: dict[str, int] = {}
    for a in _alertas(con, tipo_alerta=tipo):
        saida[a["lista"]] = saida.get(a["lista"], 0) + 1
    return saida


# ---- CA009-07 e CA009-10: falha de coleta ------------------------------------------------------------------------


def test_ca009_07_e_10_falha_isolada_episodio_e_corpo_da_equipe(con):
    f = _fonte(con)
    versao = con.execute(
        "SELECT max(id) AS id FROM coleta.fonte_versao WHERE fonte_codigo = %s", (f["codigo"],)
    ).fetchone()["id"]
    cap = con.execute(
        """INSERT INTO coleta.captura (fonte_versao_id, fonte_codigo, url, disparo, iniciada_em, capturada_em,
                                       resultado, tipo_falha, duracao_ms)
           VALUES (%s, %s, 'https://fonte.invalid/lista', 'agendado', now(), now(), 'falha', 'seletor_ausente', 5)
           RETURNING id""",
        (versao, f["codigo"]),
    ).fetchone()["id"]
    falha = {
        "fonte_codigo": f["codigo"],
        "fonte_nome": f["nome"],
        "url": "https://fonte.invalid/lista",
        "tipo_falha": "seletor_ausente",
        "tentativas": 3,
        "ocorrido_em": ANTES,
        "ultimo_sucesso_em": ANTES - timedelta(days=2),
        "captura_id": cap,
    }
    _pub(con, *(e.ColetaFalha(**falha) for _ in range(4)))
    _proc(con)
    assert _alertas(con) == []  # a falha isolada só aparece no painel (D001-16)

    sem = e.SemSucesso24h(
        fonte_codigo=f["codigo"], fonte_nome=f["nome"], ultimo_sucesso_em=ANTES - timedelta(days=2), limiar_horas=24
    )
    _pub(con, sem, sem)
    _proc(con)
    assert _por_lista(con, "falha_coleta") == {"fiscal": 1, "equipe_clearai": 1}
    [equipe] = _alertas(con, tipo_alerta="falha_coleta", lista="equipe_clearai")
    for campo in ("https://fonte.invalid/lista", "Tipo de falha", "Tentativas", "Último sucesso", "Última falha"):
        assert campo in equipe["corpo_texto"], campo
    assert equipe["link"] is None and "/itens/" not in equipe["corpo_texto"]
    [fiscal] = _alertas(con, tipo_alerta="falha_coleta", lista="fiscal")
    assert fiscal["link"] == "/" and "https://fonte.invalid" not in fiscal["corpo_texto"]

    _pub(con, e.FonteNormalizada(fonte_codigo=f["codigo"], fonte_nome=f["nome"], voltou_em=ANTES, falhou_desde=ANTES))
    _proc(con)
    assert _por_lista(con, "normalizacao") == {"fiscal": 1, "equipe_clearai": 1}


# ---- infraestrutura: processo, IA, fila --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("abre", "fecha"),
    [
        (
            e.ProcessoParado(processo="despachante", ultimo_batimento_em=ANTES),
            e.ProcessoRetomado(processo="despachante", parado_desde=ANTES, voltou_em=ANTES),
        ),
        (
            e.IaIndisponivel(adaptador="local", url_servico="http://ia.invalid", desde=ANTES, tentativas=3),
            e.IaNormalizada(adaptador="local", voltou_em=ANTES, indisponivel_desde=ANTES),
        ),
        (
            e.FilaAtrasada(fila="ia", pendentes=40, idade_mais_antigo_min=95, limiar_min=60, trabalho_mais_antigo_id=1),
            e.FilaNormalizada(fila="ia", pendentes=2, atrasada_desde=ANTES, voltou_em=ANTES),
        ),
    ],
)
def test_episodios_de_infraestrutura(con, abre, fecha):
    _pub(con, abre, abre)
    _proc(con)
    assert _por_lista(con, "infraestrutura") == {"fiscal": 1, "equipe_clearai": 1}
    equipe = _alertas(con, tipo_alerta="infraestrutura", lista="equipe_clearai")[0]
    assert equipe["link"] is None and "http://ia.invalid" not in equipe["corpo_texto"]
    _pub(con, fecha)
    _proc(con)
    assert _por_lista(con, "normalizacao") == {"fiscal": 1, "equipe_clearai": 1}
    _pub(con, fecha)  # normalização sem episódio aberto: nada
    _proc(con)
    assert _por_lista(con, "normalizacao") == {"fiscal": 1, "equipe_clearai": 1}


# ---- silêncio da fonte -------------------------------------------------------------------------------------------


def test_silencio_um_aviso_por_episodio_a_equipe_e_item_novo_encerra(con):
    f = _fonte(con)
    silencio = e.FonteEmSilencio(
        fonte_codigo=f["codigo"],
        fonte_nome=f["nome"],
        ultimo_item_novo_em=ANTES - timedelta(days=10),
        publicacao_esperada="semanal",
        limite_horas=168,
        decorrido_horas=240,
        dias_uteis=False,
    )
    _pub(con, silencio, silencio)
    _proc(con)
    assert _por_lista(con, "silencio_fonte") == {"equipe_clearai": 1}  # o fiscal vê no resumo diário
    item = e.ItemCriado(
        item_id="00000000-0000-0000-0000-000000000001",
        papel="oficial",
        natureza="ato",
        trilha="geral",
        fonte_codigo=f["codigo"],
        linha_de_base=False,
    )
    _pub(con, item)
    _proc(con)
    assert (
        con.execute("SELECT count(*) AS n FROM alertas.episodio_aberto WHERE chave LIKE 'silencio:%'").fetchone()["n"]
        == 0
    )
    assert _por_lista(con, "normalizacao") == {}  # encerra sem aviso
    _pub(con, silencio)
    _proc(con)
    assert _por_lista(con, "silencio_fonte") == {"equipe_clearai": 2}


# ---- credenciais e falha alta ------------------------------------------------------------------------------------


def test_credencial_so_equipe_agrupada_em_24h(con):
    cred = e.CredencialRecusada(fonte_codigo="x-fonte", dominio="x.invalid", ocorrido_em=ANTES, motivo="401")
    _pub(
        con, cred, cred, e.CredencialAusente(fonte_codigo="x-fonte", dominio="x.invalid", ocorrido_em=ANTES, motivo="-")
    )
    _proc(con)
    alertas = _alertas(con, tipo_alerta="seguranca")
    assert {a["lista"] for a in alertas} == {"equipe_clearai"} and len(alertas) == 2  # recusada (agrupada) + ausente
    assert {a["titulo"] for a in alertas} == {
        "Segurança: credencial recusada pela fonte x-fonte",
        "Segurança: credencial ausente para a fonte x-fonte",
    }


def test_evento_sem_regra_vira_falha_alta_a_equipe(con):
    with con.transaction():
        con.execute(
            "INSERT INTO nucleo.evento (tipo, categoria, versao_esquema, payload, origem) "
            "VALUES ('teste.sem_regra', 'operacional', 1, %s, 'teste')",
            (Jsonb({}),),
        )
    _proc(con)  # registra `sem_regra` e publica `alertas.sem_rota`
    _proc(con)
    [a] = _alertas(con, tipo_alerta="infraestrutura")
    assert a["lista"] == "equipe_clearai" and a["titulo"] == "Evento sem regra de alerta: teste.sem_regra"
    assert _alertas(con, lista="fiscal") == []


# ---- CA009-06 e CA009-11 -----------------------------------------------------------------------------------------


def test_ca009_06_tipos_novos_passam_pela_guarda(con):
    f = _fonte(con)
    vazado = e.FonteEmSilencio(
        fonte_codigo=f["codigo"],
        fonte_nome=f"Fornecedor {CNPJ}",
        ultimo_item_novo_em=None,
        publicacao_esperada="diária",
        limite_horas=48,
        decorrido_horas=72,
        dias_uteis=True,
    )
    _pub(con, vazado)
    _proc(con)  # barrado → `alertas.bloqueado_privacidade`
    _proc(con)
    [a] = _alertas(con, tipo_alerta="infraestrutura")
    assert a["titulo"] == "Alerta barrado pela guarda de privacidade: coleta.fonte_em_silencio"
    guarda = GuardaPrivacidade()
    for x in _alertas(con):
        assert guarda.encontrar(" ".join((x["titulo"], x["corpo_texto"], x["corpo_html"]))) == []


def test_ca009_11_conteudo_so_ao_fiscal(con):
    _pub(
        con,
        e.FilaAtrasada(fila="geral", pendentes=10, idade_mais_antigo_min=70, limiar_min=60, trabalho_mais_antigo_id=1),
    )
    _proc(con)
    for a in _alertas(con, lista="equipe_clearai"):
        assert a["categoria"] != "conteudo"


def test_falha_confirmada_depois_da_normalizacao(con, banco):
    with nbanco.conectar(banco.url_app, autocommit=True) as atrasada:
        with atrasada.transaction():
            falha = e.IaIndisponivel(adaptador="local", url_servico="http://ia.invalid", desde=ANTES, tentativas=3)
            _pub(atrasada, falha)
            _pub(con, e.IaNormalizada(adaptador="local", voltou_em=ANTES, indisponivel_desde=ANTES))
            _proc(con)
        assert _proc(con).resultados["suprimido_normalizado"] == 1
        assert not _alertas(con)
        _pub(con, falha)
        _proc(con)
        assert _por_lista(con, "infraestrutura") == {"fiscal": 1, "equipe_clearai": 1}
