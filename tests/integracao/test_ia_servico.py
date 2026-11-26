import hashlib
import json
import shutil
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import BaseModel, ConfigDict, Field

from painel.nucleo import banco as nbanco
from painel.nucleo.arquivos import Armazenamento
from painel.nucleo.fila import FalhaTemporaria
from painel.nucleo.ia.adaptador import chave_entrada, json_canonico
from painel.nucleo.ia.adaptadores.espiao import AdaptadorEspiao
from painel.nucleo.ia.adaptadores.fixo import AdaptadorFixo, RespostaNaoGravada
from painel.nucleo.ia.adaptadores.local import AdaptadorLocal
from painel.nucleo.ia.artefatos import ArtefatoDivergente
from painel.nucleo.ia.configuracao import carregar_tarefas
from painel.nucleo.ia.privacidade import GuardaPrivacidade
from painel.nucleo.ia.servico import ServicoIA
from painel.nucleo.ia.tipos import IAIndisponivel, IATimeout, PrivacidadeViolada
from painel.nucleo.tempo import RelogioFalso
from tests.llm_falso import LlmFalso, RespostaLLM

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "ia"
RECURSOS = FIXTURES / "recursos"
T0 = datetime(2026, 11, 26, 12, tzinfo=UTC)
CNPJ = "11.222.333/0001-81"
TAREFAS = {
    "tarefas": {
        "teste": {
            "prompt": {"nome": "teste", "versao": 1},
            "schema": {"nome": "teste", "versao": 1},
            "max_tokens_saida": 200,
            "timeout_s": 30,
        }
    }
}
TEXTO = {"titulo": "Ato Conjunto RFB/CGIBS nº 1", "texto": "Dispõe sobre o split payment da CBS e do IBS."}
CONTEXTO = {"temas": "split_payment, credito_presumido"}
VALIDA = '{"temas": ["split_payment"], "resumo": "Regras do split payment."}'


class SaidaTeste(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    temas: list[str]
    resumo: str = Field(max_length=200)


def _enum_temas(schema: dict) -> dict:
    schema["properties"]["temas"]["items"]["enum"] = ["split_payment", "credito_presumido"]
    return schema


@pytest.fixture
def montar(banco, tmp_path):
    def fabricar(adaptador, raiz: Path = RECURSOS) -> ServicoIA:
        return ServicoIA(
            adaptador,
            lambda: nbanco.conectar(banco.url_app),
            Armazenamento(tmp_path / "arquivos"),
            RelogioFalso(T0),
            carregar_tarefas(None, TAREFAS),
            GuardaPrivacidade(),
            raiz_recursos=raiz,
        )

    return fabricar


def _chamadas(banco) -> list[dict]:
    with nbanco.conectar(banco.url_app) as con:
        return con.execute(
            """SELECT c.*, p.nome AS prompt_nome, p.versao AS prompt_versao, s.versao AS schema_versao
                 FROM nucleo.ia_chamada c
                 LEFT JOIN nucleo.ia_artefato p ON p.id = c.prompt_id
                 LEFT JOIN nucleo.ia_artefato s ON s.id = c.schema_id ORDER BY c.id"""
        ).fetchall()


def test_saida_valida_registra_versoes_modelo_e_entrada(montar, banco, tmp_path):
    espiao = AdaptadorEspiao(AdaptadorFixo(ambiente="dev", respostas=[VALIDA]))
    servico = montar(espiao)
    saida = servico.executar("teste", texto_norma=TEXTO, contexto=CONTEXTO, Modelo=SaidaTeste)
    assert saida.dados == SaidaTeste(temas=["split_payment"], resumo="Regras do split payment.")
    assert (saida.adaptador, saida.modelo, saida.prompt_versao, saida.schema_versao) == ("fixo", "fixo", 1, 1)
    [c] = _chamadas(banco)
    assert c["id"] == saida.ia_chamada_id
    assert (c["tarefa"], c["adaptador"], c["modelo"], c["resultado"]) == ("teste", "fixo", "fixo", "valida")
    assert (c["prompt_nome"], c["prompt_versao"], c["schema_versao"]) == ("teste", 1, 1)
    assert c["parametros"] == {
        "temperatura": 0.0,
        "seed": 42,
        "max_tokens": 200,
        "timeout_s": 30.0,
        "tentativa": 1,
        "mascaras": {"cnpj": 0, "cpf": 0},
        "espiao": True,
    }
    assert c["criado_em"] == T0
    arm = Armazenamento(tmp_path / "arquivos")
    assert arm.abrir(c["saida_sha256"]).decode() == VALIDA
    entrada = json.loads(arm.abrir(c["entrada_sha256"]))
    assert entrada["mensagens"][0]["papel"] == "system" and "em R$." in entrada["mensagens"][0]["conteudo"]
    assert "Título: Ato Conjunto RFB/CGIBS nº 1" in entrada["mensagens"][1]["conteudo"]
    pedido = espiao.pedidos[0]
    assert c["entrada_sha256"] == chave_entrada(pedido.mensagens, pedido.json_schema)
    with nbanco.conectar(banco.url_app) as con:
        artefatos = con.execute("SELECT tipo, nome, versao FROM nucleo.ia_artefato ORDER BY tipo").fetchall()
    assert artefatos == [
        {"tipo": "prompt", "nome": "teste", "versao": 1},
        {"tipo": "schema", "nome": "teste", "versao": 1},
    ]


@pytest.mark.parametrize(
    "bruta",
    [
        '{"temas": ["split_payment"], "resumo": "ok", "extra": 1}',  # campo fora do schema
        '```json\n{"temas": ["split_payment"], "resumo": "ok"}\n```',  # nunca "consertada"
        '{"temas": "split_payment", "resumo": "ok"}',
        '{"temas": ["split_payment"]',
    ],
)
def test_saida_fora_do_schema_rejeitada_e_registrada_mesmo_com_rollback(montar, banco, bruta):
    servico = montar(AdaptadorFixo(ambiente="dev", respostas=[bruta]))
    with pytest.raises(FalhaTemporaria) as erro, nbanco.conectar(banco.url_app) as con, con.transaction():
        con.execute("INSERT INTO nucleo.arquivo (sha256, tamanho) VALUES (%s, 1)", ("f" * 64,))
        servico.executar("teste", texto_norma=TEXTO, contexto=CONTEXTO, Modelo=SaidaTeste)
    assert erro.value.causa == "saida_invalida" and "split payment" not in erro.value.detalhe
    [c] = _chamadas(banco)
    assert c["resultado"] == "invalida" and erro.value.ia_chamada_id == c["id"]
    assert c["saida_sha256"] is not None and "validacao" in c["parametros"]
    with nbanco.conectar(banco.url_app) as con:  # o trabalho externo foi desfeito; o registro ficou
        n = con.execute("SELECT count(*) AS n FROM nucleo.arquivo WHERE sha256 = %s", ("f" * 64,)).fetchone()["n"]
    assert n == 0


def test_nova_tentativa_varia_temperatura_e_seed(montar, banco):
    servico = montar(AdaptadorEspiao(AdaptadorFixo(ambiente="dev", respostas=[VALIDA])))
    servico.executar("teste", texto_norma=TEXTO, contexto=CONTEXTO, Modelo=SaidaTeste, tentativa=2)
    assert (servico.adaptador.pedidos[0].temperatura, servico.adaptador.pedidos[0].seed) == (0.3, 44)
    [c] = _chamadas(banco)
    assert (c["parametros"]["temperatura"], c["parametros"]["seed"], c["parametros"]["tentativa"]) == (0.3, 44, 2)


def test_cnpj_no_contexto_barra_o_prompt(montar, banco):
    espiao = AdaptadorEspiao(AdaptadorFixo(ambiente="dev", respostas=[VALIDA]))
    servico = montar(espiao)
    with pytest.raises(PrivacidadeViolada) as erro:
        servico.executar("teste", texto_norma=TEXTO, contexto={"temas": f"cliente {CNPJ}"}, Modelo=SaidaTeste)
    assert CNPJ not in str(erro.value)
    with pytest.raises(PrivacidadeViolada, match="schema especializado"):
        servico.executar(
            "teste",
            texto_norma=TEXTO,
            contexto=CONTEXTO,
            Modelo=SaidaTeste,
            especializar=lambda s: s | {"description": "fornecedor 52998224725"},
        )
    assert espiao.chamadas == 0 and _chamadas(banco) == []


def test_cnpj_no_texto_de_norma_e_mascarado(montar, banco, tmp_path):
    espiao = AdaptadorEspiao(AdaptadorFixo(ambiente="dev", respostas=[VALIDA]))
    servico = montar(espiao)
    texto = {"titulo": "ADE nº 5", "texto": f"Habilita a empresa CNPJ {CNPJ} (responsável CPF 529.982.247-25)."}
    saida = servico.executar("teste", texto_norma=texto, contexto=CONTEXTO, Modelo=SaidaTeste)
    assert saida.texto_enviado["texto"] == "Habilita a empresa CNPJ [CNPJ] (responsável CPF [CPF])."
    enviado = json.dumps([m.conteudo for m in espiao.pedidos[0].mensagens], ensure_ascii=False)
    assert CNPJ not in enviado and "529.982.247-25" not in enviado and "[CNPJ]" in enviado
    [c] = _chamadas(banco)
    assert c["parametros"]["mascaras"] == {"cnpj": 1, "cpf": 1}
    assert CNPJ.encode() not in Armazenamento(tmp_path / "arquivos").abrir(c["entrada_sha256"])


def test_schema_especializado_chega_ao_adaptador(montar, banco):
    espiao = AdaptadorEspiao(AdaptadorFixo(ambiente="dev", respostas=[VALIDA]))
    servico = montar(espiao)
    servico.executar("teste", texto_norma=TEXTO, contexto=CONTEXTO, Modelo=SaidaTeste, especializar=_enum_temas)
    enviado = espiao.pedidos[0].json_schema
    assert enviado["properties"]["temas"]["items"]["enum"] == ["split_payment", "credito_presumido"]
    base = json.loads((RECURSOS / "schemas" / "teste" / "v1.json").read_text(encoding="utf-8"))
    assert "enum" not in base["properties"]["temas"]["items"]
    [c] = _chamadas(banco)
    assert c["schema_especializado_sha256"] == hashlib.sha256(json_canonico(enviado)).hexdigest()


def test_artefato_com_hash_diferente_recusado(montar, banco, tmp_path):
    raiz = tmp_path / "recursos"
    shutil.copytree(RECURSOS, raiz)
    montar(AdaptadorFixo(ambiente="dev", respostas=[])).registrar_artefatos()
    montar(AdaptadorFixo(ambiente="dev", respostas=[])).registrar_artefatos()  # idempotente
    prompt = raiz / "prompts" / "teste" / "v1.txt"
    prompt.write_text(prompt.read_text(encoding="utf-8") + "Linha nova.\n", encoding="utf-8")
    with pytest.raises(ArtefatoDivergente, match="v2"):
        montar(AdaptadorFixo(ambiente="dev", respostas=[]), raiz).registrar_artefatos()
    (raiz / "prompts" / "teste" / "v1.txt").rename(raiz / "prompts" / "teste" / "v2.txt")
    shutil.copy(RECURSOS / "prompts" / "teste" / "v1.txt", raiz / "prompts" / "teste" / "v1.txt")
    montar(AdaptadorFixo(ambiente="dev", respostas=[]), raiz).registrar_artefatos()
    with nbanco.conectar(banco.url_app) as con:
        n = con.execute("SELECT count(*) AS n FROM nucleo.ia_artefato WHERE tipo = 'prompt'").fetchone()["n"]
    assert n == 2


@pytest.mark.parametrize(
    ("excecao", "causa", "resultado"),
    [(IATimeout("lento"), "timeout", "timeout"), (IAIndisponivel("recusada"), "indisponivel", "indisponivel")],
)
def test_timeout_e_indisponivel_viram_falha_temporaria(montar, banco, excecao, causa, resultado):
    servico = montar(AdaptadorFixo(ambiente="dev", respostas=[excecao]))
    with pytest.raises(FalhaTemporaria) as erro:
        servico.executar("teste", texto_norma=TEXTO, contexto=CONTEXTO, Modelo=SaidaTeste)
    assert erro.value.causa == causa
    [c] = _chamadas(banco)
    assert (c["resultado"], c["saida_sha256"], c["modelo"]) == (resultado, None, "fixo")


def test_erro_inesperado_e_registrado_e_propagado(montar, banco):
    servico = montar(AdaptadorFixo(ambiente="dev", respostas=[]))
    with pytest.raises(RespostaNaoGravada):
        servico.executar("teste", texto_norma=TEXTO, contexto=CONTEXTO, Modelo=SaidaTeste)
    [c] = _chamadas(banco)
    assert c["resultado"] == "erro" and c["parametros"]["erro"] == "RespostaNaoGravada"


def test_modelo_sem_extra_forbid_e_variavel_ausente_sao_recusados(montar):
    class Frouxo(BaseModel):
        temas: list[str]

    servico = montar(AdaptadorFixo(ambiente="dev", respostas=[VALIDA]))
    with pytest.raises(TypeError, match="forbid"):
        servico.executar("teste", texto_norma=TEXTO, contexto=CONTEXTO, Modelo=Frouxo)
    with pytest.raises(ValueError, match="'temas'"):
        servico.executar("teste", texto_norma=TEXTO, contexto={}, Modelo=SaidaTeste)


def test_fixo_reproduz_pela_entrada_gravada(montar, banco):
    # tests/fixtures/ia/teste/<sha256 da entrada>.json: a resposta gravada desta entrada exata
    servico = montar(AdaptadorFixo(ambiente="dev", diretorio=FIXTURES))
    saida = servico.executar("teste", texto_norma=TEXTO, contexto=CONTEXTO, Modelo=SaidaTeste, especializar=_enum_temas)
    assert saida.dados.temas == ["split_payment"]
    [c] = _chamadas(banco)
    assert (FIXTURES / "teste" / f"{c['entrada_sha256']}.json").is_file()


def test_ponta_a_ponta_com_o_adaptador_local(montar, banco):
    llm = LlmFalso()
    try:
        llm.responder(RespostaLLM(texto=VALIDA, pedacos=6))
        servico = montar(AdaptadorLocal(llm.url, modelo="modelo-teste.gguf", modelo_sha256="c" * 64))
        saida = servico.executar(
            "teste", texto_norma=TEXTO, contexto=CONTEXTO, Modelo=SaidaTeste, especializar=_enum_temas
        )
    finally:
        llm.parar()
    assert saida.adaptador == "local" and saida.modelo == "modelo-teste.gguf"
    corpo = llm.reg.corpos[0]
    assert corpo["response_format"]["json_schema"]["schema"]["properties"]["temas"]["items"]["enum"]
    [c] = _chamadas(banco)
    assert (c["adaptador"], c["modelo_sha256"], c["tokens_entrada"], c["tokens_saida"]) == ("local", "c" * 64, 120, 30)
