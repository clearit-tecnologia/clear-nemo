"""Cartões por tema (spec 008 CA008-04, CA008-20; T04) sobre a semente 004 → 005 → 008.

A contagem de novidades de cada cartão leva à lista dos mesmos itens (`/temas/{codigo}` e `/api/temas/{codigo}`),
cada um com o link da fonte, a versão do documento e a data de captura.
"""

from __future__ import annotations

import hashlib

import pytest

from painel import demo
from painel.coleta import catalogo
from painel.dashboard import servico
from painel.nucleo import banco as nbanco
from painel.nucleo import tempo
from painel.nucleo.arquivos import Armazenamento
from painel.nucleo.tempo import RelogioFalso
from tests.apoio.web import INICIO, ClienteWeb, app_de_teste
from tests.integracao.perfil_aux import RAIZ

pytestmark = pytest.mark.integracao

HOJE = tempo.hoje_local(RelogioFalso(INICIO))


@pytest.fixture
def semeado(banco, tmp_path, monkeypatch):
    monkeypatch.chdir(RAIZ)
    monkeypatch.setenv("PAINEL_AMBIENTE", "demo")
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        with con.transaction():
            catalogo.sincronizar(con, RAIZ / "config" / "fontes.yaml", ator="teste", justificativa="carga de teste")
        demo.semear(con, ["008"], HOJE, armazenamento=Armazenamento(tmp_path / "arquivos"))
    return banco


def _cliente(banco) -> ClienteWeb:
    c = ClienteWeb(app_de_teste(banco.url_app))
    assert c.entrar("ana").status_code == 303
    return c


def test_ca008_04_e_20_contagem_igual_a_lista_em_todos_os_temas(semeado):
    with nbanco.conectar(semeado.url_app, autocommit=True) as con:
        temas = servico.temas(con, HOJE)
        cartoes = temas.cartoes + temas.recolhidos
        assert cartoes and any(c.novidades for c in cartoes)
        for cartao in cartoes:
            assert cartao.href_novidades == f"/temas/{cartao.codigo}"
            lista = servico.novidades_tema(con, cartao.codigo, hoje=HOJE)
            assert lista is not None and len(lista.itens) == cartao.novidades, cartao.codigo
            for n in lista.itens:
                assert n.item.url_fonte and n.item.capturado_em, n.item.item_id
                assert n.item.relevancia != "nao_se_aplica"  # descartado não conta
    c = _cliente(semeado)
    cheio = next(x for x in cartoes if x.novidades)
    dados = c.get(f"/api/temas/{cheio.codigo}").json()
    assert len(dados["itens"]) == cheio.novidades and dados["atualizacao"]
    assert all(n["item"]["url_fonte"] for n in dados["itens"])  # "Abrir na fonte" em cada um
    painel = c.get("/api/dashboard").json()["temas"]
    cartao = next(x for x in painel["cartoes"] if x["codigo"] == cheio.codigo)
    assert cartao["href_novidades"] == f"/temas/{cheio.codigo}" and cartao["novidades"] == cheio.novidades


def test_versao_do_documento_na_lista(semeado):
    """A semente não arquiva documentos; com uma versão arquivada, a lista mostra o número e a captura."""
    with nbanco.conectar(semeado.url_app, autocommit=True) as con:
        cheio = next(x for x in servico.temas(con, HOJE).cartoes if x.novidades)
        primeiro = servico.novidades_tema(con, cheio.codigo, hoje=HOJE).itens[0].item
        cap = con.execute("SELECT captura_id FROM coleta.item WHERE id = %s", (primeiro.item_id,)).fetchone()[
            "captura_id"
        ]
        sha = hashlib.sha256(b"documento de teste da T04").hexdigest()
        with con.transaction():
            con.execute(
                "INSERT INTO nucleo.arquivo (sha256, tamanho, tipo_mime) VALUES (%s, 25, 'text/html') "
                "ON CONFLICT DO NOTHING",
                (sha,),
            )
            doc = con.execute(
                "INSERT INTO coleta.documento (url, item_id) VALUES (%s, %s) RETURNING id",
                (f"https://demo.invalid/t04/{primeiro.item_id}", primeiro.item_id),
            ).fetchone()["id"]
            for numero in (1, 2):
                con.execute(
                    """INSERT INTO coleta.documento_versao (documento_id, numero, sha256, captura_id, capturado_em)
                       VALUES (%s, %s, %s, %s, now() - make_interval(days => 2 - %s))""",
                    (doc, numero, sha, cap, numero),
                )
        n = next(
            x for x in servico.novidades_tema(con, cheio.codigo, hoje=HOJE).itens if x.item.item_id == primeiro.item_id
        )
    assert n.versao_numero == 2 and n.versao_capturada_em is not None
    dados = _cliente(semeado).get(f"/api/temas/{cheio.codigo}").json()
    api = next(x for x in dados["itens"] if x["item"]["item_id"] == primeiro.item_id)
    assert api["versao_numero"] == 2 and api["versao_capturada_em"]


def test_tema_fora_do_perfil_e_sem_sessao(semeado):
    c = _cliente(semeado)
    assert c.get("/api/temas/nao-existe").status_code == 404
    anonimo = ClienteWeb(app_de_teste(semeado.url_app))
    assert anonimo.get("/api/temas/locacao").status_code == 401
