"""API JSON das tabelas de referência (003; `/api/referencias/*`): as mesmas regras das telas (CA003-08 a 12; D003-14,
D003-15), com CSRF no cabeçalho, upload multipart (411/413/vazio), 422 com `campos`, 503 da fonte e a privacidade do
JSON visto pela leitura (sem CNPJ, razão social nem erros por linha)."""

from __future__ import annotations

import json
import random
from pathlib import Path

import pytest
from fastapi.routing import APIRoute

from painel.acesso.perfis import Permissao
from painel.nucleo.arquivos import Armazenamento
from painel.referencia import cnpj, csv_contrato
from painel.referencia.fontes import FonteIndisponivel
from painel.web.api import esquemas
from tests.apoio.gerar_cnpj import cnpj_numerico
from tests.apoio.web import URL_BASE, ClienteWeb, app_de_teste, permissoes_da_rota, rotas_com_caminho
from tests.integracao.perfil_aux import consulta, semear

# PRESUMIDO(fis-d003-justificativa-10): o mínimo de 10 caracteres da 004/006 vale também para a 003
MSG_MINIMO = "A justificativa precisa de pelo menos 10 caracteres."

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "referencia"
JUSTIFICATIVA = "Conferido com a planilha do fiscal"


def cliente_003(banco, tmp_path: Path, usuario: str | None = "ana") -> ClienteWeb:
    """App com armazenamento em diretório temporário (como `apoio_003`), aceitando a entrada pela API (200)."""
    app = app_de_teste(banco.url_app)
    app.state.armazenamento = Armazenamento(tmp_path / "arquivos")
    c = ClienteWeb(app)
    if usuario:
        resposta = c.entrar(usuario)
        assert resposta.status_code in (200, 303), resposta.text
    return c


def _fixture(nome: str) -> bytes:
    return (FIXTURES / nome).read_bytes()


@pytest.fixture
def ana(banco, tmp_path):
    return cliente_003(banco, tmp_path)


@pytest.fixture
def leo(banco, tmp_path):
    return cliente_003(banco, tmp_path, "leo")


def _cab(c, *, csrf: bool = True) -> dict[str, str]:
    cab = {"Origin": URL_BASE}
    if csrf:
        cab["X-CSRF-Token"] = c.csrf_token
    return cab


def _upload(c, tabela: str, conteudo: bytes, nome: str = "carga.csv", *, csrf: bool = True, **extra):
    return c.post(
        "/api/referencias/cargas",
        data={"tabela": tabela, **extra},
        files={"arquivo": (nome, conteudo, "text/csv")},
        headers=_cab(c, csrf=csrf),
    )


def _carga_id(resposta) -> int:
    assert resposta.status_code == 201, resposta.text
    return esquemas.ResultadoCargaReferencia.model_validate(resposta.json()).carga.carga.id


def _decidir(c, carga_id: int, decisao: str = "aprovada", **extra):
    corpo = {"decisao": decisao, "justificativa": JUSTIFICATIVA, **extra}
    return c.post(f"/api/referencias/cargas/{carga_id}/decisao", json=corpo, headers=_cab(c))


def _vigentes(banco, visao="cliente_publico_vigente") -> int:
    return consulta(banco, f"SELECT count(*) AS n FROM referencia.{visao}")[0]["n"]


def _cargas(banco) -> int:
    return consulta(banco, "SELECT count(*) AS n FROM referencia.carga")[0]["n"]


def test_rotas_declaram_a_permissao_certa(ana):
    por_rota = {
        (m, caminho): set(permissoes_da_rota(r))
        for caminho, r in rotas_com_caminho(ana.app.routes)
        if isinstance(r, APIRoute) and caminho.startswith("/api/referencias")
        for m in r.methods
    }
    assert por_rota == {
        ("GET", "/api/referencias"): {Permissao.VER},
        ("POST", "/api/referencias/cargas"): {Permissao.UPLOAD_REFERENCIA},
        ("GET", "/api/referencias/cargas/{carga_id}"): {Permissao.VER},
        ("POST", "/api/referencias/cargas/{carga_id}/decisao"): {Permissao.UPLOAD_REFERENCIA},
        ("GET", "/api/referencias/pendencias"): {Permissao.VER_REFERENCIA_INDIVIDUAL},
        ("GET", "/api/referencias/tabelas/{tabela}"): {Permissao.VER_REFERENCIA_INDIVIDUAL},
    }


def test_painel_vazio_com_rotulos_e_permissoes(ana, leo):
    r = ana.get("/api/referencias")
    assert r.status_code == 200, r.text
    p = esquemas.PainelReferencias.model_validate(r.json())
    assert [(s.tabela, s.atualizado_em, s.href) for s in p.situacao] == [
        ("clientes_publicos", None, "/referencias/tabelas/clientes_publicos"),
        ("fornecedores", None, "/referencias/tabelas/fornecedores"),
    ]
    assert {t.codigo: (t.rotulo, t.cabecalhos) for t in p.tabelas} == {
        "clientes_publicos": ("Clientes públicos", "cnpj,razao_social,esfera,uf,municipio"),
        "fornecedores": ("Fornecedores", "cnpj,razao_social,regime,percentual_compras"),
    }
    assert p.cargas == [] and p.max_mb == 5 and p.pode_upload and p.pode_individual
    assert not p.fonte_indisponivel and p.resumo is not None and "Resumo agregado" in (p.resumo_texto or "")
    assert [x.id for x in p.presumidos] == ["003-d009-ufs"]
    lp = esquemas.PainelReferencias.model_validate(leo.get("/api/referencias").json())
    assert not lp.pode_upload and not lp.pode_individual and all(s.href is None for s in lp.situacao)


def test_upload_proposta_e_aprovacao(banco, ana):  # CA003-08
    r = _upload(ana, "clientes_publicos", _fixture("clientes_publicos.validos.csv"), "clientes.csv")
    corpo = esquemas.ResultadoCargaReferencia.model_validate(r.json())
    assert r.status_code == 201
    assert corpo.mensagem == "Carga recebida como proposta; ela só passa a valer depois de aprovada."
    carga = corpo.carga.carga
    assert carga.resultado == "aguardando_aprovacao" and carga.resultado_selo.rotulo == "Aguardando aprovação"
    assert carga.href == f"/referencias/cargas/{carga.id}" and carga.tabela_rotulo == "Clientes públicos"
    assert corpo.carga.pode_decidir and corpo.carga.limite_queda_pct == 50 and corpo.carga.erros_linha == []
    assert corpo.carga.comparacao is not None and corpo.carga.comparacao.incluidos == 20
    assert _vigentes(banco) == 0  # nada vale no upload

    sem_justificativa = ana.post(
        f"/api/referencias/cargas/{carga.id}/decisao", json={"decisao": "aprovada"}, headers=_cab(ana)
    )
    assert sem_justificativa.status_code == 422
    assert sem_justificativa.json()["campos"] == {"justificativa": "Informe a justificativa (obrigatória)."}
    invalida = ana.post(
        f"/api/referencias/cargas/{carga.id}/decisao",
        json={"decisao": "talvez", "justificativa": JUSTIFICATIVA},
        headers=_cab(ana),
    )
    assert invalida.status_code == 422 and set(invalida.json()["campos"]) == {"decisao"}

    aprovada = _decidir(ana, carga.id)
    assert aprovada.status_code == 200, aprovada.text
    resultado = esquemas.ResultadoCargaReferencia.model_validate(aprovada.json())
    assert resultado.mensagem == "Carga aprovada; a tabela vigente foi atualizada."
    assert resultado.carga.carga.decisao == "aprovada" and resultado.carga.carga.decisao_selo.rotulo == "Aprovada"
    assert _vigentes(banco) == 20
    auds = consulta(
        banco, "SELECT operacao, ator, origem FROM nucleo.auditoria WHERE entidade = 'referencia.carga' ORDER BY id"
    )
    assert auds == [
        {"operacao": "upload", "ator": "ana", "origem": "web"},
        {"operacao": "aprovacao", "ator": "ana", "origem": "web"},
    ]
    de_novo = _decidir(ana, carga.id)
    assert de_novo.status_code == 422 and "já foi decidida" in de_novo.json()["campos"]["geral"]

    p = esquemas.PainelReferencias.model_validate(ana.get("/api/referencias").json())
    assert [c.numero for c in p.cargas] == [1] and p.situacao[0].atualizado_em is not None


def test_recusa(banco, ana):
    carga_id = _carga_id(_upload(ana, "fornecedores", _fixture("fornecedores.csv")))
    curta = _decidir(ana, carga_id, "recusada", justificativa="Não serve")  # 9 caracteres
    assert curta.status_code == 422 and curta.json()["campos"] == {"justificativa": MSG_MINIMO}
    r = _decidir(ana, carga_id, "recusada")
    assert r.status_code == 200 and r.json()["mensagem"] == "Carga recusada; a tabela vigente não mudou."
    assert _vigentes(banco, "fornecedor_vigente") == 0


def test_upload_rejeitado_validacoes_e_404(banco, ana):  # CA003-09
    r = _upload(ana, "clientes_publicos", _fixture("clientes_publicos.cabecalho_errado.csv"))
    assert r.status_code == 201
    corpo = esquemas.ResultadoCargaReferencia.model_validate(r.json())
    assert corpo.mensagem == "Carga rejeitada na validação; corrija o arquivo e envie de novo."
    assert corpo.carga.carga.resultado == "rejeitada" and corpo.carga.carga.motivo_rejeicao
    decidir = _decidir(ana, corpo.carga.carga.id)
    assert decidir.status_code == 422 and "rejeitada na validação" in decidir.json()["campos"]["geral"]

    antes = _cargas(banco)
    r = _upload(ana, "tabela_x", b"a,b\n1,2\n")
    assert r.status_code == 422 and r.json()["campos"] == {"tabela": "Escolha a tabela da carga."}
    r = _upload(ana, "fornecedores", b"")
    assert r.status_code == 422 and r.json()["campos"] == {"arquivo": "O arquivo está vazio."}
    r = ana.post("/api/referencias/cargas", data={"tabela": "fornecedores"}, headers=_cab(ana))
    assert r.status_code == 422 and r.json()["campos"] == {"arquivo": "Escolha o arquivo CSV."}
    r = _upload(ana, "fornecedores", _fixture("fornecedores.csv"), justificativa="x" * 1001)
    assert r.status_code == 422 and "o limite é 1000" in r.json()["campos"]["justificativa"]
    # PRESUMIDO(fis-d003-justificativa-10): a observação do envio é opcional, mas, se vier, tem o mínimo de 10
    r = _upload(ana, "fornecedores", _fixture("fornecedores.csv"), justificativa="Curta")
    assert r.status_code == 422 and r.json()["campos"] == {"justificativa": MSG_MINIMO}
    assert _cargas(banco) == antes
    assert _carga_id(_upload(ana, "fornecedores", _fixture("fornecedores.csv"), justificativa="   "))  # vazia passa

    assert ana.get("/api/referencias/cargas/999").status_code == 404
    assert ana.get("/api/referencias/cargas/abc").json()["mensagem"] == "Carga inexistente."
    assert _decidir(ana, 999).status_code == 404


def test_csrf_no_cabecalho(banco, ana):
    r = _upload(ana, "fornecedores", _fixture("fornecedores.csv"), csrf=False, csrf_token=ana.csrf_token)
    assert r.status_code == 403 and r.json()["erro"] == "csrf"
    carga_id = _carga_id(_upload(ana, "fornecedores", _fixture("fornecedores.csv")))
    r = ana.post(
        f"/api/referencias/cargas/{carga_id}/decisao",
        json={"decisao": "aprovada", "justificativa": JUSTIFICATIVA},
        headers=_cab(ana, csrf=False),
    )
    assert r.status_code == 403 and r.json()["erro"] == "csrf"
    assert _cargas(banco) == 1 and _vigentes(banco, "fornecedor_vigente") == 0


def test_upload_411_e_413(banco, ana):
    cab = {**_cab(ana), "Content-Type": "multipart/form-data; boundary=x"}
    r = ana.post("/api/referencias/cargas", content=b"x", headers={**cab, "Content-Length": str(6 * 1024 * 1024)})
    assert r.status_code == 413 and r.json()["erro"] == "corpo_grande"
    # sem Content-Length (corpo em streaming): recusado antes de ler o corpo
    r = ana.post("/api/referencias/cargas", content=iter([b"x"]), headers=cab)
    assert r.status_code == 411 and r.json()["mensagem"] == "Informe o tamanho do envio (Content-Length)."
    # arquivo acima de 5 MB dentro de um corpo abaixo de 5,5 MB
    grande = b"cnpj,razao_social,regime,percentual_compras\n" + b"x" * (5 * 1024 * 1024 + 10)
    r = _upload(ana, "fornecedores", grande)
    assert r.status_code == 413 and r.json()["mensagem"] == "Arquivo grande demais."
    assert _cargas(banco) == 0


def test_upload_acima_do_limite_global_de_64kb(banco, ana):
    """A rota tem limite próprio (5 MB): o limite global de 64 KB não vale para ela."""
    rng = random.Random(3)  # noqa: S311 (CNPJs fictícios determinísticos)
    cnpjs = sorted({cnpj_numerico(rng) for _ in range(3000)})
    linhas = [f"{c},Fornecedor Fictício de Teste {i:04d},REGULAR," for i, c in enumerate(cnpjs)]
    conteudo = ("cnpj,razao_social,regime,percentual_compras\n" + "\n".join(linhas) + "\n").encode()
    assert len(conteudo) > 64 * 1024
    corpo = esquemas.ResultadoCargaReferencia.model_validate(_upload(ana, "fornecedores", conteudo).json())
    assert corpo.carga.carga.resultado == "aguardando_aprovacao" and corpo.carga.carga.aceitas == len(cnpjs)


def test_queda_exige_confirmacao(banco, ana):  # D003-15
    primeira = _carga_id(_upload(ana, "clientes_publicos", _fixture("clientes_publicos.validos.csv")))
    assert _decidir(ana, primeira).status_code == 200
    poucas = b"\n".join(_fixture("clientes_publicos.validos.csv").splitlines()[:4]) + b"\n"
    nova = _carga_id(_upload(ana, "clientes_publicos", poucas))
    detalhe = esquemas.DetalheCargaReferencia.model_validate(ana.get(f"/api/referencias/cargas/{nova}").json())
    assert detalhe.comparacao is not None and detalhe.comparacao.ausentes == 17 and detalhe.comparacao.acima_do_limite
    r = _decidir(ana, nova, remover_ausentes=True)
    assert r.status_code == 422 and set(r.json()["campos"]) == {"confirmar_queda"}
    assert _vigentes(banco) == 20
    r = _decidir(ana, nova, remover_ausentes=True, confirmar_queda=True)
    assert r.status_code == 200, r.text
    assert _vigentes(banco) == 3


def test_leitura_nao_envia_nem_decide_nem_ve_individual(banco, ana, leo):
    carga_id = _carga_id(_upload(ana, "fornecedores", _fixture("fornecedores.csv")))
    r = _upload(leo, "fornecedores", _fixture("fornecedores.csv"))
    assert r.status_code == 403 and r.json()["erro"] == "perfil"
    assert _decidir(leo, carga_id).status_code == 403
    assert leo.get("/api/referencias/pendencias").status_code == 403
    assert leo.get("/api/referencias/tabelas/clientes_publicos").status_code == 403
    assert _cargas(banco) == 1 and _vigentes(banco, "fornecedor_vigente") == 0
    detalhe = esquemas.DetalheCargaReferencia.model_validate(leo.get(f"/api/referencias/cargas/{carga_id}").json())
    assert detalhe.erros_linha is None and not detalhe.pode_decidir


def test_sem_sessao_401(banco, tmp_path):
    anonimo = cliente_003(banco, tmp_path, None)
    r = anonimo.get("/api/referencias")
    assert r.status_code == 401 and r.json()["erro"] == "sem_sessao"


def test_pendencias_e_tabela_para_administradora(banco, ana):  # CA003-12
    for tabela, nome in (
        ("clientes_publicos", "clientes_publicos.pendencias.csv"),
        ("fornecedores", "fornecedores.csv"),
    ):
        assert _decidir(ana, _carga_id(_upload(ana, tabela, _fixture(nome)))).status_code == 200
    r = ana.get("/api/referencias/pendencias")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    pend = {p.tipo: p for p in esquemas.PendenciasReferencia.model_validate(r.json()).pendencias}
    sem_esfera = pend["cliente_sem_esfera"]
    assert sem_esfera.quantidade == 2 and sem_esfera.rotulo == "Cliente público sem esfera"
    assert pend["fornecedor_regime_desconhecido"].rotulo == "Fornecedor sem regime ou com regime DESCONHECIDO"

    r = ana.get("/api/referencias/tabelas/clientes_publicos?so_pendentes=1")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    t = esquemas.RegistrosReferencia.model_validate(r.json())
    nomes = [x.razao_social for x in t.linhas]
    assert t.so_pendentes and "Prefeitura Fictícia de Teste 03" in nomes
    assert "Órgão Federal Fictício de Teste 01" not in nomes
    assert all(x.pendencia == "Pendente: sem esfera" for x in t.linhas)
    todos = esquemas.RegistrosReferencia.model_validate(ana.get("/api/referencias/tabelas/clientes_publicos").json())
    assert not todos.so_pendentes and any(x.esfera_rotulo for x in todos.linhas) and todos.limite == 500
    forn = ana.get("/api/referencias/tabelas/fornecedores")
    assert forn.status_code == 200 and all(x["esfera"] is None for x in forn.json()["linhas"])
    assert ana.get("/api/referencias/tabelas/outra").status_code == 404


class _FonteFora:
    nome = "fora"

    def __getattr__(self, nome):
        def falhar(*_a, **_k):
            raise FonteIndisponivel("fora do ar")

        return falhar


def test_fonte_indisponivel(banco, ana):
    ana.app.state.fonte = _FonteFora()
    for caminho in ("/api/referencias/pendencias", "/api/referencias/tabelas/fornecedores"):
        r = ana.get(caminho)
        assert r.status_code == 503, caminho
        assert r.json()["mensagem"] == "Fonte das tabelas de referência indisponível."
    p = esquemas.PainelReferencias.model_validate(ana.get("/api/referencias").json())
    assert p.fonte_indisponivel and p.resumo is None and p.resumo_texto is None


def _identificadores(nomes: list[tuple[str, str]]) -> set[str]:
    saida: set[str] = set()
    for tabela, nome in nomes:
        for r in csv_contrato.ler(tabela, _fixture(nome)).registros:
            saida |= {r["cnpj"], cnpj.formatar(r["cnpj"]), r["razao_social"]}
    return saida


def test_leitura_nao_ve_cnpj_nem_razao_social(banco, ana, leo):  # privacidade (Princípio 4; D003-14)
    semear(banco)
    arquivos = [("clientes_publicos", "clientes_publicos.pendencias.csv"), ("fornecedores", "fornecedores.csv")]
    ids = [_carga_id(_upload(ana, t, _fixture(n))) for t, n in arquivos]
    for carga_id in ids:
        assert _decidir(ana, carga_id).status_code == 200
    rejeitada = _carga_id(_upload(ana, "clientes_publicos", _fixture("clientes_publicos.dv_errado.csv")))
    assert ana.get(f"/api/referencias/cargas/{rejeitada}").json()["erros_linha"]  # a administradora vê
    proibidos = _identificadores([*arquivos, ("clientes_publicos", "clientes_publicos.validos.csv")])
    caminhos = [
        "/api/referencias",
        "/api/mapa",
        "/api/perfil",
        *(f"/api/referencias/cargas/{i}" for i in [*ids, rejeitada]),
    ]
    for caminho in caminhos:
        resposta = leo.get(caminho)
        assert resposta.status_code == 200, caminho
        texto = json.dumps(resposta.json(), ensure_ascii=False)
        vazou = sorted(p for p in proibidos if p in texto)
        assert not vazou, f"{caminho} mostra dado individual: {vazou[:3]}"
        if "/cargas/" in caminho:
            assert resposta.json()["erros_linha"] is None
