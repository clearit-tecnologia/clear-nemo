"""Texto extraído do item (PRESUMIDO fis-d008-visualizador-texto) e originais fictícios da semente.

`GET /api/itens/{id}/texto[?extracao=|?versao=]`: só texto puro; a extração tem de ser do item, direto ou pelo
capítulo (LC 214: o capítulo é do item-capítulo, o documento é do item-pai); arquivo ausente ou corrompido → 404.
A semente (003/004/008) arquiva o original de cada item oficial fictício (documento + versão 1) e extrai dele.
"""

from __future__ import annotations

import hashlib
import json
import logging

import pytest

from painel import demo
from painel.acesso import perfis
from painel.coleta import catalogo
from painel.demo import etapa_008, id_demo
from painel.nucleo import banco as nbanco
from painel.nucleo import tempo
from painel.nucleo.arquivos import Armazenamento
from painel.nucleo.tempo import RelogioFalso
from tests.apoio.web import INICIO, ClienteWeb, app_de_teste
from tests.integracao.perfil_aux import RAIZ

pytestmark = pytest.mark.integracao

HOJE = tempo.hoje_local(RelogioFalso(INICIO))
ALTA = etapa_008.item_id(etapa_008.ID_ALTA)
SEM_VIGENCIA = etapa_008.item_id(etapa_008.ID_SEM_VIGENCIA)
MANCHETE = str(id_demo("004", "03-noticia-credito-presumido-zfm"))
TEXTO_CAPITULO = "Art. 1º <b>Texto</b> fictício do capítulo & <script>alert('x')</script> do teste."


def _q(url: str, sql: str, params: tuple = ()) -> list[dict]:
    with nbanco.conectar(url, autocommit=True) as con:
        return con.execute(sql, params).fetchall()


@pytest.fixture
def semeado(banco, tmp_path, monkeypatch):
    """Semente 008 (com 004 e 005) e um texto compilado fictício com um capítulo e o seu item-capítulo."""
    monkeypatch.chdir(RAIZ)
    monkeypatch.setenv("PAINEL_AMBIENTE", "demo")
    monkeypatch.setenv("PAINEL_ARQUIVOS_DIR", str(tmp_path / "arquivos"))
    arm = Armazenamento(tmp_path / "arquivos")
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        with con.transaction():
            catalogo.sincronizar(con, RAIZ / "config" / "fontes.yaml", ator="teste", justificativa="carga de teste")
        demo.semear(con, ["008"], HOJE, armazenamento=arm)
    with nbanco.conectar(banco.url_admin, autocommit=True) as con, con.transaction():
        cap = con.execute("SELECT captura_id FROM coleta.item WHERE id = %s", (ALTA,)).fetchone()["captura_id"]

        def item(titulo: str, natureza: str) -> str:
            return con.execute(
                """INSERT INTO coleta.item (papel, natureza, trilha, titulo, captura_id)
                   VALUES ('oficial', %s, 'geral', %s, %s) RETURNING id::text""",
                (natureza, titulo, cap),
            ).fetchone()["id"]

        lc = item("Texto compilado — LC fictícia do visualizador", "documento")
        doc = con.execute(
            "INSERT INTO coleta.documento (url, item_id) VALUES (%s, %s) RETURNING id",
            ("https://demo.invalid/teste/lc-ficticia.html", lc),
        ).fetchone()["id"]
        original = arm.salvar(con, b"<html><body>LC ficticia</body></html>", tipo_mime="text/html")
        dv = con.execute(
            """INSERT INTO coleta.documento_versao (documento_id, numero, sha256, captura_id, capturado_em)
               VALUES (%s, 1, %s, %s, now()) RETURNING id""",
            (doc, original, cap),
        ).fetchone()["id"]
        sha_cap = arm.salvar(con, TEXTO_CAPITULO.encode(), tipo_mime="text/plain")
        capitulo = con.execute(
            """INSERT INTO coleta.capitulo_versao (documento_versao_id, ordem, rotulo, titulo, hash_normalizado,
                 texto_sha256, trilha) VALUES (%s, 1, 'CAPÍTULO I', 'Disposições fictícias', %s, %s, 'geral')
               RETURNING id""",
            (dv, hashlib.sha256(TEXTO_CAPITULO.encode()).hexdigest(), sha_cap),
        ).fetchone()["id"]
        item_cap = item("Alteração — CAPÍTULO I da LC fictícia", "alteracao_capitulo")
        con.execute(
            "INSERT INTO coleta.item_capitulo (item_id, capitulo_novo_id) VALUES (%s, %s)", (item_cap, capitulo)
        )
        corpo = {"paginas": [{"n": 1, "texto": TEXTO_CAPITULO, "tabelas": [[["a", "b"]]]}]}
        sha = arm.salvar(con, json.dumps(corpo, ensure_ascii=False).encode(), tipo_mime="application/json")
        extracao = con.execute(
            """INSERT INTO classificacao.extracao (item_id, capitulo_versao_id, origem_texto, metodo, extrator_versao,
                 resultado, texto_sha256, paginas, caracteres)
               VALUES (%s, %s, 'capitulo', 'texto', 'teste-1', 'sucesso', %s, 1, %s) RETURNING id""",
            (item_cap, capitulo, sha, len(TEXTO_CAPITULO)),
        ).fetchone()["id"]
    lc214 = {"lc": lc, "dv": dv, "item_cap": item_cap, "extracao": extracao}
    return banco, arm, lc214


def _cliente(banco, usuario: str = "leo") -> ClienteWeb:
    c = ClienteWeb(app_de_teste(banco.url_app))
    assert c.entrar(usuario).status_code == 200
    return c


def _extracao_da_semente(banco, item_id: str) -> dict:
    return _q(
        banco.url_app,
        """SELECT e.id, e.origem_texto, e.documento_versao_id, e.texto_sha256, d.url
             FROM classificacao.extracao e
             JOIN coleta.documento_versao dv ON dv.id = e.documento_versao_id
             JOIN coleta.documento d ON d.id = dv.documento_id
            WHERE e.item_id = %s""",
        (item_id,),
    )[0]


# ---- semente: originais fictícios -----------------------------------------------------------------------------


def test_semente_arquiva_o_original_dos_oficiais_e_extrai_dele(semeado, tmp_path):
    banco, arm, _ = semeado
    oficiais = _q(
        banco.url_app,
        """SELECT i.id::text, i.papel, count(d.id) AS documentos,
                  bool_and(e.origem_texto = 'documento' AND e.documento_versao_id IS NOT NULL) AS do_documento
             FROM coleta.item i
             JOIN coleta.ocorrencia o ON o.item_id = i.id AND o.url LIKE 'https://demo.invalid/00%%'
             LEFT JOIN coleta.documento d ON d.item_id = i.id
             LEFT JOIN classificacao.extracao e ON e.item_id = i.id
            GROUP BY i.id, i.papel""",
    )
    com_texto = [r for r in oficiais if r["papel"] == "oficial" and r["do_documento"] is not None]
    assert len(com_texto) >= 3 and all(r["documentos"] == 1 and r["do_documento"] for r in com_texto)
    assert all(r["documentos"] == 0 for r in oficiais if r["papel"] == "complementar")  # notícia sem documento
    e = _extracao_da_semente(banco, ALTA)
    assert e["url"].startswith("https://demo.invalid/cgibs-resolucoes/")

    # idempotente: rodar de novo não cria documento nem extração
    antes = _q(banco.url_app, "SELECT count(*) AS d, (SELECT count(*) FROM classificacao.extracao) AS e "
                              "FROM coleta.documento")[0]  # fmt: skip
    with nbanco.conectar(banco.url_app, autocommit=True) as con:
        demo.semear(con, ["008"], HOJE, armazenamento=arm)
    assert _q(banco.url_app, "SELECT count(*) AS d, (SELECT count(*) FROM classificacao.extracao) AS e "
                             "FROM coleta.documento")[0] == antes  # fmt: skip

    # o original da semente abre na aba (texto puro) e é o mesmo texto da extração
    c = _cliente(banco)
    r = c.get(f"/itens/{ALTA}/versoes/{e['documento_versao_id']}/original")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/plain")
    assert r.headers["content-disposition"].startswith("inline;")
    paginas = json.loads(arm.abrir(e["texto_sha256"]))["paginas"]
    assert r.content.decode() == paginas[0]["texto"]


def test_detalhe_traz_documento_e_links_do_texto(semeado):
    banco, _, _ = semeado
    e = _extracao_da_semente(banco, ALTA)
    d = _cliente(banco).get(f"/api/itens/{ALTA}").json()
    assert d["url_documento"] == e["url"] and d["item"]["url_fonte"] == f"https://demo.invalid/004/{etapa_008.ID_ALTA}"
    assert d["texto_href"] == f"/itens/{ALTA}/texto"
    v = d["origem"]["versoes"][0]
    assert v["texto_href"] == f"/itens/{ALTA}/texto?versao={e['documento_versao_id']}"
    sem_doc = _cliente(banco).get(f"/api/itens/{MANCHETE}").json()
    assert sem_doc["url_documento"] is None and sem_doc["origem"]["versoes"] == []


# ---- endpoint ---------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("usuario", ["ana", "leo"])
def test_texto_do_documento(semeado, usuario):
    banco, arm, _ = semeado
    e = _extracao_da_semente(banco, ALTA)
    c = _cliente(banco, usuario)
    r = c.get(f"/api/itens/{ALTA}/texto")
    assert r.status_code == 200, r.text
    t = r.json()
    assert t["item_id"] == ALTA and t["extracao_id"] == e["id"] and t["origem_texto"] == "documento"
    assert t["metodo"] == "texto" and t["extrator_versao"] == "semente-demo-1" and t["capitulo"] is None
    assert t["documento_url"] == e["url"] and t["fonte_codigo"] == "cgibs-resolucoes" and t["fonte_nome"]
    assert t["versao"]["numero"] == 1 and len(t["versao"]["sha256_curto"]) == 12
    assert t["versao"]["href_original"] == f"/itens/{ALTA}/versoes/{e['documento_versao_id']}/original"
    assert t["paginas"] == [{"n": 1, "texto": json.loads(arm.abrir(e["texto_sha256"]))["paginas"][0]["texto"]}]
    assert c.get(f"/api/itens/{ALTA}/texto?versao={e['documento_versao_id']}").json() == t
    assert c.get(f"/api/itens/{ALTA}/texto?extracao={e['id']}").json() == t


def test_texto_do_capitulo_e_puro(semeado):
    banco, _, lc214 = semeado
    c = _cliente(banco)
    r = c.get(f"/api/itens/{lc214['item_cap']}/texto")
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("application/json")
    t = r.json()
    assert t["origem_texto"] == "capitulo" and t["extracao_id"] == lc214["extracao"]
    assert t["capitulo"] == {"rotulo": "CAPÍTULO I", "titulo": "Disposições fictícias"}
    assert t["versao"]["versao_id"] == lc214["dv"]
    # o original é do item-pai (a LC inteira); a rota do original confere a posse por ele
    assert t["versao"]["href_original"] == f"/itens/{lc214['lc']}/versoes/{lc214['dv']}/original"
    assert t["documento_url"] == "https://demo.invalid/teste/lc-ficticia.html"
    assert t["paginas"] == [{"n": 1, "texto": TEXTO_CAPITULO}]  # texto puro, sem tabelas nem HTML interpretado
    assert c.get(f"/api/itens/{lc214['item_cap']}/texto?versao={lc214['dv']}").json() == t
    # o documento é do item-pai: a extração do capítulo também é dele
    assert c.get(f"/api/itens/{lc214['lc']}/texto?extracao={lc214['extracao']}").status_code == 200
    # mas a versão inteira do item-pai não tem extração do documento (capítulo é só do item-capítulo)
    assert c.get(f"/api/itens/{lc214['lc']}/texto?versao={lc214['dv']}").status_code == 404
    assert c.get(f"/api/itens/{lc214['lc']}/texto").status_code == 404


def test_extracao_ou_versao_de_outro_item_da_404(semeado):
    banco, _, lc214 = semeado
    e = _extracao_da_semente(banco, ALTA)
    c = _cliente(banco)
    for url in (
        f"/api/itens/{SEM_VIGENCIA}/texto?extracao={e['id']}",
        f"/api/itens/{SEM_VIGENCIA}/texto?versao={e['documento_versao_id']}",
        f"/api/itens/{ALTA}/texto?extracao={lc214['extracao']}",
        f"/api/itens/{ALTA}/texto?extracao=999999999",
        f"/api/itens/{MANCHETE}/texto",
        "/api/itens/00000000-0000-0000-0000-000000000000/texto",
        "/api/itens/nao-e-uuid/texto",
    ):
        r = c.get(url)
        assert r.status_code == 404 and r.json()["erro"] == "nao_encontrado", url
    assert c.get(f"/api/itens/{ALTA}/texto?extracao={2**63}").status_code == 422
    r = c.get(f"/api/itens/{ALTA}/texto?extracao={e['id']}&versao={e['documento_versao_id']}")
    assert r.status_code == 422 and "geral" in r.json()["campos"]


def test_arquivo_corrompido_ou_ausente_da_404_e_loga(semeado, caplog):
    banco, arm, lc214 = semeado
    e = _extracao_da_semente(banco, ALTA)
    caminho = arm.caminho(e["texto_sha256"])
    caminho.unlink()
    caminho.write_bytes(b'{"paginas": [{"n": 1, "texto": "adulterado"}]}')
    c = _cliente(banco)
    with caplog.at_level(logging.ERROR):
        r = c.get(f"/api/itens/{ALTA}/texto")
    assert r.status_code == 404 and "adulterado" not in r.text
    assert any("texto extraído ausente ou corrompido" in x.getMessage() for x in caplog.records)
    sha = _q(banco.url_app, "SELECT texto_sha256 FROM classificacao.extracao WHERE id = %s", (lc214["extracao"],))
    arm.caminho(sha[0]["texto_sha256"]).unlink()
    assert c.get(f"/api/itens/{lc214['item_cap']}/texto").status_code == 404


def test_sem_ver_403_e_sem_sessao_401(semeado, monkeypatch):
    banco, _, _ = semeado
    c = _cliente(banco)
    monkeypatch.setitem(
        perfis.MATRIZ, perfis.Perfil.LEITURA, perfis.MATRIZ[perfis.Perfil.LEITURA] - {perfis.Permissao.VER}
    )
    r = c.get(f"/api/itens/{ALTA}/texto")
    assert r.status_code == 403 and r.json()["erro"] == "perfil"
    assert ClienteWeb(app_de_teste(banco.url_app)).get(f"/api/itens/{ALTA}/texto").status_code == 401
