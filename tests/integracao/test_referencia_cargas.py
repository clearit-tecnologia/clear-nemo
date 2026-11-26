"""Carga como proposta com aprovação (003-T06/T06b; CA003-08 a 11 e 15; D003-01 e D003-15 do adendo)."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from pathlib import Path

import psycopg
import pytest

from painel.nucleo import banco as nbanco
from painel.nucleo import logs
from painel.nucleo.arquivos import Armazenamento, sha256
from painel.referencia import cargas, cnpj, csv_contrato
from painel.referencia.acesso import AcessoNegado
from tests.apoio import gerar_cnpj
from tests.integracao.coleta_aux import consulta

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "referencia"
ADMS = frozenset({"bianca", "katiane"})
AGORA = datetime(2026, 11, 26, 14, 30, tzinfo=UTC)


def fixture(nome: str) -> bytes:
    return (FIXTURES / nome).read_bytes()


@pytest.fixture
def ctx(banco, tmp_path):
    with nbanco.conectar(banco.url_app) as con:
        yield con, Armazenamento(tmp_path / "originais")


def subir(ctx, nome: str, tabela: str = "clientes_publicos", *, conteudo: bytes | None = None, ator="Bianca") -> int:
    con, arm = ctx
    return cargas.carregar(
        con, arm, tabela=tabela, conteudo=conteudo if conteudo is not None else fixture(nome), nome_arquivo=nome,
        ator=ator, agora=AGORA, administradoras=ADMS,
    )  # fmt: skip


def decidir(ctx, carga_id: int, decisao="aprovada", **kw) -> None:
    con, _ = ctx
    kw.setdefault("justificativa", "conferido com a planilha do fiscal")
    kw.setdefault("ator", "Katiane")
    cargas.decidir(con, carga_id=carga_id, decisao=decisao, agora=AGORA, administradoras=ADMS, **kw)


def vigentes(banco, visao="cliente_publico_vigente") -> set[str]:
    return {r["cnpj"].strip() for r in consulta(banco, f"SELECT cnpj FROM referencia.{visao}")}


def cnpjs_de(nome: str, tabela="clientes_publicos") -> set[str]:
    return {r["cnpj"] for r in csv_contrato.ler(tabela, fixture(nome)).registros}


def carga(banco, carga_id: int) -> dict:
    return consulta(banco, "SELECT * FROM referencia.carga WHERE id = %s", carga_id)[0]


def test_ca003_08_upload_vira_proposta_e_aprovada_vale(ctx, banco):
    conteudo = fixture("clientes_publicos.validos.csv")
    carga_id = subir(ctx, "clientes_publicos.validos.csv")
    c = carga(banco, carga_id)
    assert (c["resultado"], c["numero"], c["aceitas"], c["rejeitadas"], c["linhas_lidas"]) == (
        "aguardando_aprovacao", 1, 20, 0, 20,
    )  # fmt: skip
    assert (c["autor"], c["criado_em"], c["arquivo_sha256"]) == ("Bianca", AGORA, sha256(conteudo))
    assert (c["codificacao"], c["separador"], c["origem"]) == ("utf-8", ",", "csv")
    assert c["comparacao"]["incluidos"] == 20 and c["comparacao"]["ausentes"] == 0
    assert vigentes(banco) == set()  # proposta ainda não vale
    assert [r["id"] for r in consulta(banco, "SELECT id FROM referencia.carga_pendente")] == [carga_id]
    _, arm = ctx
    assert arm.abrir(c["arquivo_sha256"]) == conteudo
    assert consulta(banco, "SELECT tamanho FROM nucleo.arquivo WHERE sha256 = %s", c["arquivo_sha256"])[0][
        "tamanho"
    ] == len(conteudo)

    decidir(ctx, carga_id)
    assert vigentes(banco) == cnpjs_de("clientes_publicos.validos.csv") and len(vigentes(banco)) == 20
    assert consulta(banco, "SELECT * FROM referencia.carga_pendente") == []
    con, _ = ctx
    [hist] = cargas.listar(con, "clientes_publicos")
    assert (hist["autor"], hist["criado_em"], hist["arquivo_sha256"], hist["decisao"], hist["decidida_por"]) == (
        "Bianca", AGORA, sha256(conteudo), "aprovada", "Katiane",
    )  # fmt: skip
    aud = consulta(banco, "SELECT ator, operacao, depois, justificativa FROM nucleo.auditoria ORDER BY id")
    assert [(a["ator"], a["operacao"]) for a in aud] == [("Bianca", "upload"), ("Katiane", "aprovacao")]
    assert aud[0]["depois"]["sha256"] == sha256(conteudo) and aud[0]["depois"]["aceitas"] == 20
    assert aud[1]["depois"]["vigentes"] == 20 and aud[1]["justificativa"] == "conferido com a planilha do fiscal"
    ev = consulta(banco, "SELECT tipo, payload FROM nucleo.evento ORDER BY id")
    assert [e["tipo"] for e in ev] == ["referencia.carga_recebida", "referencia.carga_decidida"]
    esperado = {"tabela": "clientes_publicos", "carga_id": carga_id, "resultado": "aguardando_aprovacao"}
    assert ev[0]["payload"] == esperado | {"aceitas": 20, "rejeitadas": 0, "pendencias": 0}
    assert ev[1]["payload"]["decisao"] == "aprovada" and ev[1]["payload"]["remover_ausentes"] is False


def test_ca003_09_dv_errado_linha_rejeitada_no_relatorio(ctx, banco):
    conteudo = fixture("clientes_publicos.dv_errado.csv")
    carga_id = subir(ctx, "clientes_publicos.dv_errado.csv")
    c = carga(banco, carga_id)
    assert (c["resultado"], c["aceitas"], c["rejeitadas"]) == ("aguardando_aprovacao", 4, 1)
    con, _ = ctx
    [erro] = cargas.erros(con, carga_id)
    assert (erro["linha"], erro["coluna"], erro["codigo"]) == (3, "cnpj", "cnpj_invalido")
    errado = cnpj.normalizar(conteudo.decode().splitlines()[2].split(",")[0])
    assert errado not in erro["mensagem"] and cnpj.formatar(errado) not in erro["mensagem"]


def test_ca003_10_cabecalho_errado_rejeita_e_vigente_inalterada(ctx, banco):
    decidir(ctx, subir(ctx, "clientes_publicos.validos.csv"))
    antes = vigentes(banco)
    carga_id = subir(ctx, "clientes_publicos.cabecalho_errado.csv")
    c = carga(banco, carga_id)
    assert c["resultado"] == "rejeitada" and c["aceitas"] == 0 and c["comparacao"] == {}
    assert "coluna 3: esperado `esfera`, encontrado `esfera_admin`" in c["motivo_rejeicao"]
    assert (
        consulta(banco, "SELECT count(*) AS n FROM referencia.cliente_publico WHERE carga_id = %s", carga_id)[0]["n"]
        == 0
    )
    assert vigentes(banco) == antes
    with pytest.raises(cargas.CargaInvalida, match="rejeitada na validação"):
        decidir(ctx, carga_id)
    ev = consulta(banco, "SELECT payload FROM nucleo.evento WHERE tipo = 'referencia.carga_recebida' ORDER BY id")
    assert ev[-1]["payload"]["resultado"] == "rejeitada"


def test_ca003_11_regime_fora_do_dominio(ctx, banco):
    carga_id = subir(ctx, "fornecedores.lucro_presumido.csv", "fornecedores")
    con, _ = ctx
    [erro] = cargas.erros(con, carga_id)
    assert (erro["linha"], erro["coluna"], erro["codigo"]) == (3, "regime", "valor_fora_do_dominio")
    assert "valores permitidos: SIMPLES, SIMPLES_HIBRIDO, REGULAR, MEI, DESCONHECIDO" in erro["mensagem"]
    assert carga(banco, carga_id)["aceitas"] == 3


def test_ca003_15_arquivo_real_com_remover_ausentes_substitui_as_fixtures(ctx, banco):
    fixtures_id = subir(ctx, "clientes_publicos.validos.csv")
    decidir(ctx, fixtures_id)
    real_id = subir(ctx, "clientes_publicos.cp1252_ponto_virgula.csv")
    c = carga(banco, real_id)
    assert (c["codificacao"], c["separador"], c["aceitas"]) == ("cp1252", ";", 12)
    comp = c["comparacao"]
    assert (comp["vigentes"], comp["proposta"], comp["incluidos"], comp["alterados"], comp["ausentes"]) == (
        20, 12, 12, 0, 20,
    )  # fmt: skip
    assert comp["queda_pct"] == 40.0
    assert comp["resumo"]["ausentes"]["total_clientes"] == 20

    with pytest.raises(cargas.CargaInvalida, match="Remover os ausentes tira 20 registro"):
        decidir(ctx, real_id, remover_ausentes=True)
    assert vigentes(banco) == cnpjs_de("clientes_publicos.validos.csv")

    decidir(ctx, real_id, remover_ausentes=True, confirmar_queda=True, justificativa="arquivo real do fiscal")
    novos = cnpjs_de("clientes_publicos.cp1252_ponto_virgula.csv")
    assert vigentes(banco) == novos and not (novos & cnpjs_de("clientes_publicos.validos.csv"))
    # histórico preservado: a carga das fixtures continua aprovada e com as 20 linhas
    assert (
        consulta(banco, "SELECT count(*) AS n FROM referencia.cliente_publico WHERE carga_id = %s", fixtures_id)[0]["n"]
        == 20
    )
    aprov = consulta(banco, "SELECT carga_id, remover_ausentes, confirmou_queda FROM referencia.carga_aprovacao "
                            "ORDER BY carga_id")  # fmt: skip
    assert aprov == [
        {"carga_id": fixtures_id, "remover_ausentes": False, "confirmou_queda": False},
        {"carga_id": real_id, "remover_ausentes": True, "confirmou_queda": True},
    ]
    aud = consulta(banco, "SELECT depois FROM nucleo.auditoria WHERE operacao = 'aprovacao' ORDER BY id")
    assert aud[-1]["depois"]["vigentes"] == 12 and aud[-1]["depois"]["ausentes"] == 20


def test_mesclagem_sem_remover_ausentes_mantem_os_antigos(ctx, banco):
    decidir(ctx, subir(ctx, "clientes_publicos.validos.csv"))
    decidir(ctx, subir(ctx, "clientes_publicos.cp1252_ponto_virgula.csv"))  # queda de 40%: sem confirmação
    assert vigentes(banco) == cnpjs_de("clientes_publicos.validos.csv") | cnpjs_de(
        "clientes_publicos.cp1252_ponto_virgula.csv"
    )
    assert len(vigentes(banco)) == 32


def test_carga_que_altera_registros_vale_pela_mais_recente(ctx, banco):
    decidir(ctx, subir(ctx, "clientes_publicos.validos.csv"))
    pend_id = subir(ctx, "clientes_publicos.pendencias.csv")
    comp = carga(banco, pend_id)["comparacao"]
    assert (comp["incluidos"], comp["alterados"], comp["inalterados"], comp["ausentes"]) == (0, 2, 18, 0)
    assert comp["resumo"]["alterados"]["pendencias"]["cliente_sem_esfera"] == 2
    assert carga(banco, pend_id)["pendencias"] == 2
    decidir(ctx, pend_id)
    sem_esfera = consulta(banco, "SELECT count(*) AS n FROM referencia.cliente_publico_vigente WHERE esfera IS NULL")
    assert sem_esfera[0]["n"] == 2 and len(vigentes(banco)) == 20


def test_queda_acima_de_50_sem_confirmacao_e_recusada(ctx, banco):
    decidir(ctx, subir(ctx, "clientes_publicos.validos.csv"))
    pequena = subir(ctx, "clientes_publicos.dv_errado.csv")  # 4 válidas contra 20 vigentes = 80% de queda
    assert carga(banco, pequena)["comparacao"]["queda_pct"] == 80.0
    with pytest.raises(cargas.CargaInvalida, match=r"80,0% menos registros que a vigente \(4 contra 20\)"):
        decidir(ctx, pequena)
    assert (
        consulta(banco, "SELECT count(*) AS n FROM referencia.carga_aprovacao WHERE carga_id = %s", pequena)[0]["n"]
        == 0
    )
    decidir(ctx, pequena, confirmar_queda=True)
    assert len(vigentes(banco)) == 20  # mesclagem: a confirmação não remove ninguém


def test_limite_de_queda_configuravel(ctx, banco, monkeypatch):
    decidir(ctx, subir(ctx, "clientes_publicos.validos.csv"))
    monkeypatch.setenv("PAINEL_REFERENCIA_AVISO_QUEDA_PCT", "30")
    real = subir(ctx, "clientes_publicos.cp1252_ponto_virgula.csv")
    with pytest.raises(cargas.CargaInvalida, match="acima do limite de 30,0%"):
        decidir(ctx, real)


def test_recusa_nao_muda_a_vigente(ctx, banco):
    decidir(ctx, subir(ctx, "clientes_publicos.validos.csv"))
    real = subir(ctx, "clientes_publicos.cp1252_ponto_virgula.csv")
    decidir(ctx, real, "recusada", justificativa="arquivo errado")
    assert vigentes(banco) == cnpjs_de("clientes_publicos.validos.csv")
    assert consulta(banco, "SELECT decisao FROM referencia.carga_aprovacao WHERE carga_id = %s", real) == [
        {"decisao": "recusada"}
    ]
    with pytest.raises(cargas.CargaInvalida, match="já foi decidida"):
        decidir(ctx, real)
    with pytest.raises(cargas.CargaInvalida, match="só vale para carga aprovada"):
        decidir(ctx, subir(ctx, "clientes_publicos.validos.csv"), "recusada", remover_ausentes=True)
    ev = consulta(banco, "SELECT payload FROM nucleo.evento WHERE tipo = 'referencia.carga_decidida' ORDER BY id")
    assert ev[-1]["payload"]["decisao"] == "recusada"


@pytest.mark.parametrize("justificativa", ["", "   "])
def test_decisao_exige_justificativa(ctx, banco, justificativa):
    carga_id = subir(ctx, "clientes_publicos.validos.csv")
    with pytest.raises(cargas.CargaInvalida, match="exige justificativa"):
        decidir(ctx, carga_id, justificativa=justificativa)
    assert consulta(banco, "SELECT * FROM referencia.carga_aprovacao") == []


def test_proposta_antiga_nao_passa_por_cima_de_carga_mais_nova(ctx, banco):
    velha = subir(ctx, "clientes_publicos.pendencias.csv")
    nova = subir(ctx, "clientes_publicos.validos.csv")
    decidir(ctx, nova)
    with pytest.raises(cargas.CargaInvalida, match="desatualizada"):
        decidir(ctx, velha)
    decidir(ctx, velha, "recusada", justificativa="substituída pela carga nova")


def test_remover_ausentes_recusado_quando_a_carga_tem_linhas_rejeitadas(ctx, banco):
    decidir(ctx, subir(ctx, "clientes_publicos.validos.csv"))
    antes = vigentes(banco)
    com_erro = subir(ctx, "clientes_publicos.dv_errado.csv")  # 4 aceitas, 1 rejeitada
    with pytest.raises(cargas.CargaInvalida, match=r"tem 1 linha\(s\) rejeitada\(s\); corrija o arquivo") as erro:
        decidir(ctx, com_erro, remover_ausentes=True, confirmar_queda=True)
    assert [s for s in _sensiveis() if s in str(erro.value)] == []
    assert vigentes(banco) == antes
    assert consulta(banco, "SELECT * FROM referencia.carga_aprovacao WHERE carga_id = %s", com_erro) == []
    decidir(ctx, com_erro, confirmar_queda=True)  # sem remover os ausentes, a mesclagem continua possível
    assert len(vigentes(banco)) == 20


def test_evento_carga_decidida_traz_contagens_da_carga_e_da_vigente(ctx, banco):
    decidir(ctx, subir(ctx, "clientes_publicos.validos.csv"))
    com_erro = subir(ctx, "clientes_publicos.dv_errado.csv")  # as 4 aceitas já estão entre as 20 vigentes
    decidir(ctx, com_erro, confirmar_queda=True)
    recusada = subir(ctx, "clientes_publicos.pendencias.csv")
    decidir(ctx, recusada, "recusada", justificativa="arquivo errado")
    ev = consulta(banco, "SELECT payload FROM nucleo.evento WHERE tipo = 'referencia.carga_decidida' ORDER BY id")
    assert [e["payload"] for e in ev[1:]] == [
        {"tabela": "clientes_publicos", "carga_id": com_erro, "decisao": "aprovada", "remover_ausentes": False,
         "aceitas": 4, "rejeitadas": 1, "pendencias": 0, "vigentes_antes": 20, "vigentes_depois": 20},
        {"tabela": "clientes_publicos", "carga_id": recusada, "decisao": "recusada", "remover_ausentes": False,
         "aceitas": 20, "rejeitadas": 0, "pendencias": 2, "vigentes_antes": 20, "vigentes_depois": 20},
    ]  # fmt: skip
    assert (ev[0]["payload"]["vigentes_antes"], ev[0]["payload"]["vigentes_depois"]) == (0, 20)


def _inserir_aprovacao(banco, carga_id: int, decisao: str = "aprovada") -> None:
    """INSERT direto como painel_app, sem passar por `cargas.decidir` (defesa em profundidade, 0011)."""
    with psycopg.connect(banco.url_app) as con:
        con.execute(
            "INSERT INTO referencia.carga_aprovacao (carga_id, decisao, autor, justificativa) "
            "VALUES (%s, %s, 'teste', 'insert direto')",
            (carga_id, decisao),
        )


def test_banco_recusa_aprovar_carga_rejeitada(ctx, banco):
    rejeitada = subir(ctx, "clientes_publicos.cabecalho_errado.csv")
    with pytest.raises(psycopg.errors.RaiseException, match="rejeitada na validação"):
        _inserir_aprovacao(banco, rejeitada)
    assert consulta(banco, "SELECT * FROM referencia.carga_aprovacao") == []
    _inserir_aprovacao(banco, rejeitada, "recusada")  # recusar continua permitido


def test_banco_recusa_aprovar_carga_mais_antiga_que_a_aprovada(ctx, banco):
    velha = subir(ctx, "clientes_publicos.pendencias.csv")
    nova = subir(ctx, "clientes_publicos.validos.csv")
    _inserir_aprovacao(banco, nova)
    with pytest.raises(psycopg.errors.RaiseException, match="mais recente de clientes_publicos aprovada"):
        _inserir_aprovacao(banco, velha)
    _inserir_aprovacao(banco, velha, "recusada")
    forn = subir(ctx, "fornecedores.csv", "fornecedores")  # outra tabela não é afetada
    _inserir_aprovacao(banco, forn)
    assert {r["carga_id"]: r["decisao"] for r in consulta(banco, "SELECT * FROM referencia.carga_aprovacao")} == {
        nova: "aprovada", velha: "recusada", forn: "aprovada",
    }  # fmt: skip


def test_exige_chamada_fora_de_transacao(ctx):
    con, _ = ctx
    con.execute("SELECT 1")
    with pytest.raises(RuntimeError, match="fora de transação"):
        subir(ctx, "clientes_publicos.validos.csv")
    con.rollback()


def test_carga_inexistente(ctx):
    with pytest.raises(cargas.CargaInexistente):
        decidir(ctx, 999)


def test_ator_fora_da_lista_e_recusado(ctx, banco):
    with pytest.raises(AcessoNegado):
        subir(ctx, "clientes_publicos.validos.csv", ator="visitante")
    assert consulta(banco, "SELECT * FROM referencia.carga") == []
    carga_id = subir(ctx, "clientes_publicos.validos.csv")
    with pytest.raises(AcessoNegado):
        decidir(ctx, carga_id, ator="visitante")
    assert consulta(banco, "SELECT * FROM referencia.carga_aprovacao") == []
    aud = consulta(banco, "SELECT ator, operacao FROM nucleo.auditoria WHERE operacao = 'acesso_negado' ORDER BY id")
    assert aud == [{"ator": "visitante", "operacao": "acesso_negado"}] * 2


def test_tabelas_independentes(ctx, banco):
    decidir(ctx, subir(ctx, "clientes_publicos.validos.csv"))
    forn = subir(ctx, "fornecedores.csv", "fornecedores")
    assert carga(banco, forn)["numero"] == 1 and carga(banco, forn)["pendencias"] == 3
    decidir(ctx, forn)
    assert len(vigentes(banco, "fornecedor_vigente")) == 12 and len(vigentes(banco)) == 20


def test_soma_de_percentual_acima_de_100_vira_aviso_na_proposta(ctx, banco):
    c1, c2 = gerar_cnpj.gerar(2, semente=77)
    conteudo = f'cnpj,razao_social,regime,percentual_compras\n{c1},F1 Fictício,SIMPLES,"70,5"\n{c2},F2,REGULAR,40\n'
    carga_id = subir(ctx, "f.csv", "fornecedores", conteudo=conteudo.encode())
    c = carga(banco, carga_id)
    assert c["resultado"] == "aguardando_aprovacao" and c["avisos"] == [
        "a soma de percentual_compras das linhas aceitas é 110,50%, acima de 100%"
    ]


def test_arquivo_vazio_e_rejeitado(ctx, banco):
    carga_id = subir(ctx, "vazio.csv", conteudo=b"")
    c = carga(banco, carga_id)
    assert (c["resultado"], c["motivo_rejeicao"]) == ("rejeitada", "arquivo vazio")


def _sensiveis() -> list[str]:
    """Todo CNPJ (cru, normalizado, com máscara), razão social e município das fixtures."""
    saida: set[str] = set()
    for arquivo in FIXTURES.glob("*.csv"):
        conteudo = arquivo.read_bytes()
        try:
            texto = conteudo.decode("utf-8")
        except UnicodeDecodeError:
            texto = conteudo.decode("cp1252")
        for linha in texto.splitlines()[1:]:
            celulas = [c.strip('"') for c in linha.replace(";", ",").split(",")]
            bruto = celulas[0]
            norm = cnpj.normalizar(bruto)
            saida |= {bruto, norm}
            if len(norm) == 14:
                saida.add(cnpj.formatar(norm))
            saida.add(celulas[1])
            if arquivo.name.startswith("clientes"):
                saida.add(celulas[-1])
    return sorted(s for s in saida if len(s) >= 6)


def test_logs_auditoria_eventos_e_relatorio_sem_dado_das_fixturas(ctx, banco, caplog):
    caplog.set_level(logging.DEBUG)
    decidir(ctx, subir(ctx, "clientes_publicos.validos.csv"))
    decidir(ctx, subir(ctx, "clientes_publicos.pendencias.csv"))
    decidir(ctx, subir(ctx, "fornecedores.csv", "fornecedores"))
    subir(ctx, "clientes_publicos.dv_errado.csv")
    subir(ctx, "clientes_publicos.cabecalho_errado.csv")
    subir(ctx, "fornecedores.lucro_presumido.csv", "fornecedores")
    real = subir(ctx, "clientes_publicos.cp1252_ponto_virgula.csv")
    decidir(ctx, real, remover_ausentes=True, confirmar_queda=True)
    with pytest.raises(AcessoNegado):
        subir(ctx, "clientes_publicos.validos.csv", ator="visitante")

    formatador = logs.FormatadorJson()
    linhas_log = [formatador.format(r) for r in caplog.records]
    assert any("carga de referência" in x for x in linhas_log)
    banco_json = [
        json.dumps(r, default=str, ensure_ascii=False)
        for sql in (
            "SELECT * FROM nucleo.auditoria",
            "SELECT * FROM nucleo.evento",
            "SELECT mensagem FROM referencia.carga_erro",
            "SELECT motivo_rejeicao, avisos, comparacao FROM referencia.carga",
        )
        for r in consulta(banco, sql)
    ]
    sensiveis = _sensiveis()
    assert len(sensiveis) > 100
    for alvo in ("\n".join(linhas_log), "\n".join(banco_json)):
        vazados = [s for s in sensiveis if s in alvo]
        assert vazados == []
