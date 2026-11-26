"""Porta `FonteReferencia`, pendências e resumo agregado (003-T07/T08; CA003-12, 13 e 14)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from painel.nucleo import banco as nbanco
from painel.nucleo.arquivos import Armazenamento
from painel.nucleo.ia.privacidade import GuardaPrivacidade
from painel.referencia import cargas, cnpj, csv_contrato, resumo
from painel.referencia.fontes import FonteIndisponivel, criar_fonte
from painel.referencia.pendencias import pendencias
from tests.servidor_falso import RespostaFalsa

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "referencia"
ADMS = frozenset({"bianca"})
AGORA = datetime(2026, 11, 26, 14, 30, tzinfo=UTC)


def fixture(nome: str) -> bytes:
    return (FIXTURES / nome).read_bytes()


def carregar_aprovado(con, arm, nome: str, tabela: str, conteudo: bytes | None = None) -> int:
    carga_id = cargas.carregar(
        con, arm, tabela=tabela, conteudo=conteudo if conteudo is not None else fixture(nome), nome_arquivo=nome,
        ator="bianca", agora=AGORA, administradoras=ADMS,
    )  # fmt: skip
    cargas.decidir(con, carga_id=carga_id, decisao="aprovada", ator="bianca", justificativa="conferida",
                   agora=AGORA, administradoras=ADMS)  # fmt: skip
    return carga_id


@pytest.fixture
def con(banco, tmp_path):
    with nbanco.conectar(banco.url_app) as conexao:
        conexao.arm = Armazenamento(tmp_path / "originais")  # type: ignore[attr-defined]
        yield conexao


@pytest.fixture
def carregado(con):
    """Fixtures com pendências aprovadas: 2 clientes sem esfera e 3 fornecedores DESCONHECIDO."""
    carregar_aprovado(con, con.arm, "clientes_publicos.pendencias.csv", "clientes_publicos")
    carregar_aprovado(con, con.arm, "fornecedores.csv", "fornecedores")
    return con


def test_ca003_12_cinco_pendencias_que_somem_com_a_carga_corrigida(carregado):
    con = carregado
    fonte = criar_fonte("tabelas")
    lista = pendencias(con, fonte)
    assert [p.tipo for p in lista] == ["cliente_sem_esfera"] * 2 + ["fornecedor_regime_desconhecido"] * 3
    sem_esfera = {r["cnpj"] for r in csv_contrato.ler("clientes_publicos", fixture("clientes_publicos.pendencias.csv"))
                  .registros if r["esfera"] is None}  # fmt: skip
    assert {p.cnpj for p in lista[:2]} == sem_esfera
    assert all(p.descricao for p in lista)
    cargas_ = con.execute("SELECT tabela, pendencias FROM referencia.carga ORDER BY id").fetchall()
    assert [(c["tabela"], c["pendencias"]) for c in cargas_] == [("clientes_publicos", 2), ("fornecedores", 3)]
    con.commit()

    carregar_aprovado(con, con.arm, "clientes_publicos.validos.csv", "clientes_publicos")
    corrigido = fixture("fornecedores.csv").replace(b",DESCONHECIDO,", b",REGULAR,")
    carregar_aprovado(con, con.arm, "fornecedores.corrigido.csv", "fornecedores", corrigido)
    assert pendencias(con, fonte) == []


def test_ca003_13_resumo_sem_dado_individual(carregado):
    con = carregado
    carregar_aprovado(con, con.arm, "clientes_publicos.validos.csv", "clientes_publicos")
    r = resumo.resumo_agregado(con, criar_fonte("tabelas"), k_minimo=3)
    texto = r.como_texto()
    dados = r.model_dump_json()
    assert r.clientes_por_esfera == {"UNIAO": 6, "ESTADO": 6, "DF": "menos_de_3", "MUNICIPIO": 6}
    assert r.fornecedores_por_regime == {"SIMPLES": 3, "SIMPLES_HIBRIDO": "menos_de_3", "REGULAR": "menos_de_3",
                                         "MEI": "menos_de_3", "DESCONHECIDO": 3}  # fmt: skip
    assert r.compras_por_regime_pct["SIMPLES"] == Decimal("30.75")
    assert r.pendencias == {"cliente_sem_esfera": 0, "fornecedor_regime_desconhecido": 3}
    assert r.atualizado_em.isoformat() == "2026-11-26"
    assert "menos de 3" in texto and "menos_de_3" in dados

    sensiveis: set[str] = set()
    for arquivo in FIXTURES.glob("*.csv"):
        tabela = "fornecedores" if arquivo.name.startswith("fornecedores") else "clientes_publicos"
        bruto = arquivo.read_bytes()
        texto_arq = (
            bruto.decode("utf-8") if not arquivo.name.endswith("cp1252_ponto_virgula.csv") else bruto.decode("cp1252")
        )
        for linha in texto_arq.splitlines()[1:]:
            sensiveis.add(linha.split(",")[0].split(";")[0])  # como está no arquivo (com ou sem máscara)
        for reg in csv_contrato.ler(tabela, bruto).registros:
            sensiveis |= {reg["cnpj"], cnpj.formatar(reg["cnpj"]), reg["cnpj"].lower(), reg["razao_social"]}
            if tabela == "clientes_publicos":
                sensiveis.add(reg["municipio"])
    assert len(sensiveis) > 150
    for alvo in (texto, dados):
        assert [s for s in sensiveis if s and s in alvo] == []
    guarda = GuardaPrivacidade()
    guarda.exigir_limpo("resumo_referencia", texto)
    guarda.exigir_limpo("resumo_referencia_json", dados)


def test_resumo_sem_cargas(con):
    r = resumo.resumo_agregado(con, criar_fonte("tabelas"))
    assert r.atualizado_em is None and "Sem dados de referência carregados." in r.como_texto()


def _servir(servidor, con, fonte_tabelas):
    """Servidor falso com o mesmo conteúdo das fixtures (lido do CSV, não do banco)."""
    clientes = csv_contrato.ler("clientes_publicos", fixture("clientes_publicos.pendencias.csv")).registros
    forn = csv_contrato.ler("fornecedores", fixture("fornecedores.csv")).registros
    situacao = fonte_tabelas.situacao(con)
    s = servidor()
    js = {"Content-Type": "application/json"}

    def corpo(registros):
        def valor(v):
            return str(v) if isinstance(v, Decimal) else v

        sem_linha = [{k: valor(v) for k, v in r.items() if k != "linha"} for r in registros]
        return RespostaFalsa(200, json.dumps(sem_linha, ensure_ascii=False), js)

    s.definir("/clientes_publicos", corpo(clientes))
    s.definir("/fornecedores", corpo(forn))
    situacao_json = {"atualizado_em": situacao.atualizado_em.isoformat(), "versao": "api-1"}
    s.definir("/situacao", RespostaFalsa(200, json.dumps(situacao_json), js))
    return s


def test_ca003_14_api_ficticia_da_o_mesmo_resumo_e_pendencias(carregado, servidor, monkeypatch):
    con = carregado
    tabelas = criar_fonte("tabelas")
    esperado_resumo = resumo.resumo_agregado(con, tabelas)
    esperado_pend = pendencias(con, tabelas)
    s = _servir(servidor, con, tabelas)

    monkeypatch.setenv("PAINEL_REFERENCIA_FONTE", "api_ficticia")
    monkeypatch.setenv("PAINEL_REFERENCIA_API_URL", s.base)
    api = criar_fonte(ambiente="homologacao")
    assert api.nome == "api_ficticia"
    assert resumo.resumo_agregado(con, api) == esperado_resumo
    assert resumo.resumo_agregado(con, api).como_texto() == esperado_resumo.como_texto()
    assert pendencias(con, api) == esperado_pend and len(esperado_pend) == 5
    assert {"/clientes_publicos", "/fornecedores", "/situacao"} <= set(s.caminhos())


def test_api_ficticia_falha_alto(servidor):
    s = servidor()
    s.definir("/clientes_publicos", RespostaFalsa(500, "erro"))
    s.definir("/fornecedores", RespostaFalsa(200, '{"nao": "lista"}', {"Content-Type": "application/json"}))
    from painel.referencia.fontes.api_ficticia import FonteApiFicticia

    fonte = FonteApiFicticia(s.base)
    with pytest.raises(FonteIndisponivel):
        list(fonte.clientes_publicos(None))
    with pytest.raises(FonteIndisponivel, match="lista de objetos"):
        list(fonte.fornecedores(None))
