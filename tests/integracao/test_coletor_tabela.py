from painel.coleta import executor
from tests.integracao.coleta_aux import ambiente, consulta, fonte
from tests.servidor_falso import RespostaFalsa

H1 = "CST;cClassTrib;Descrição\n000;000001;Tributação integral\n200;200001;Redução de 60%\n"
H2 = H1 + "410;410001;Imunidade\n"
PARAMS = {"formato": "csv", "colunas_obrigatorias": ["CST", "cClassTrib"], "minimo_linhas": 2}


def _servidor(servidor, *respostas):
    s = servidor()
    s.definir("/robots.txt", "")
    s.definir("/pagina", '<html><body><a class="arq" href="/arquivos/cclasstrib.csv">Baixar</a></body></html>')
    s.definir(
        "/arquivos/cclasstrib.csv",
        *[RespostaFalsa(200, r.encode("utf-8"), {"Content-Type": "text/csv"}) for r in respostas],
    )
    return s


def test_nova_versao_da_tabela(banco, servidor, tmp_path):
    s = _servidor(servidor, H1, H1, H2)
    fonte(
        banco,
        "svrs-cclasstrib",
        "tabela",
        s.url("/pagina"),
        diaria_apos="07:00",
        intervalo=None,
        parametros=PARAMS | {"seletor_link_arquivo": "a.arq"},
    )
    amb = ambiente(banco, tmp_path)
    assert executor.executar(amb, "svrs-cclasstrib").resultado == "sucesso"
    assert executor.executar(amb, "svrs-cclasstrib").resultado == "sem_mudanca"
    r = executor.executar(amb, "svrs-cclasstrib")
    assert (r.resultado, r.itens_novos) == ("sucesso", 0)
    versoes = consulta(banco, "SELECT numero, sha256 FROM coleta.documento_versao ORDER BY numero")
    assert [v["numero"] for v in versoes] == [1, 2]
    assert amb.armazenamento.abrir(versoes[0]["sha256"]).decode() == H1  # versão 1 preservada
    ev = consulta(banco, "SELECT payload FROM nucleo.evento WHERE tipo = 'coleta.tabela_nova_versao' ORDER BY id")
    assert [e["payload"]["sha256_anterior"] for e in ev] == [None, versoes[0]["sha256"]]
    assert ev[1]["payload"]["fonte_codigo"] == "svrs-cclasstrib"


def test_arquivo_sem_colunas_e_falha(banco, servidor, tmp_path):
    s = _servidor(servidor, "Codigo;Descricao\n1;x\n2;y\n")
    fonte(
        banco,
        "svrs-cclasstrib",
        "tabela",
        s.url("/arquivos/cclasstrib.csv"),
        diaria_apos="07:00",
        intervalo=None,
        parametros=PARAMS,
    )
    r = executor.executar(ambiente(banco, tmp_path), "svrs-cclasstrib")
    assert (r.resultado, r.tipo_falha) == ("falha", "formato_invalido")
    assert consulta(banco, "SELECT estado FROM coleta.fonte_saude")[0]["estado"] == "com_falha"


def test_poucas_linhas_e_falha(banco, servidor, tmp_path):
    s = _servidor(servidor, "CST;cClassTrib\n000;000001\n")
    fonte(
        banco,
        "svrs-cclasstrib",
        "tabela",
        s.url("/arquivos/cclasstrib.csv"),
        diaria_apos="07:00",
        intervalo=None,
        parametros=PARAMS,
    )
    assert executor.executar(ambiente(banco, tmp_path), "svrs-cclasstrib").tipo_falha == "formato_invalido"
