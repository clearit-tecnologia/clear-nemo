import pytest

from painel.nucleo.ia.adaptador import chave_entrada
from painel.nucleo.ia.adaptadores.espiao import AdaptadorEspiao
from painel.nucleo.ia.adaptadores.fixo import AdaptadorFixo, RespostaNaoGravada
from painel.nucleo.ia.servico import montar_mensagens
from painel.nucleo.ia.tipos import IATimeout, Mensagem, PedidoEstruturado, PedidoTexto, RespostaBruta

MSGS = [Mensagem("user", "classifique")]
SCHEMA = {"type": "object"}


def _pedido(tarefa="teste"):
    return PedidoEstruturado(tarefa, MSGS, SCHEMA, max_tokens=10, timeout_s=1)


def test_fixo_por_sequencia_e_esgotada_e_erro():
    bruta = RespostaBruta('{"b": 2}', "outro", None, 1, 2, 5)
    fixo = AdaptadorFixo(ambiente="dev", respostas=['{"a": 1}', bruta, IATimeout("lento")])
    assert fixo.gerar_estruturado(_pedido()).texto == '{"a": 1}'
    assert fixo.gerar_estruturado(_pedido()) is bruta
    with pytest.raises(IATimeout):
        fixo.gerar_estruturado(_pedido())
    with pytest.raises(RespostaNaoGravada, match="esgotada"):
        fixo.gerar_estruturado(_pedido())


def test_fixo_por_arquivo_com_hash_da_entrada(tmp_path):
    chave = chave_entrada(MSGS, SCHEMA)
    (tmp_path / "teste").mkdir()
    (tmp_path / "teste" / f"{chave}.json").write_text('{"ok": true}', encoding="utf-8")
    fixo = AdaptadorFixo(ambiente="homologacao", diretorio=tmp_path)
    r = fixo.gerar_estruturado(_pedido())
    assert (r.texto, r.modelo) == ('{"ok": true}', "fixo")
    outro = PedidoEstruturado("teste", MSGS, {"type": "object", "x": 1}, max_tokens=10, timeout_s=1)
    with pytest.raises(RespostaNaoGravada, match="sem resposta gravada"):
        fixo.gerar_estruturado(outro)
    with pytest.raises(ValueError):
        fixo.gerar_estruturado(_pedido("../fora"))


def test_espiao_registra_pedidos_e_leva_o_nome_do_interno():
    espiao = AdaptadorEspiao(AdaptadorFixo(ambiente="dev", respostas=["{}", "olá mundo"]))
    assert espiao.nome == "fixo" and espiao.modelo == "fixo"
    espiao.gerar_estruturado(_pedido())
    texto = "".join(espiao.gerar_texto_stream(PedidoTexto("chat", MSGS, max_tokens=5, timeout_s=1)))
    assert texto == "olá mundo"
    assert espiao.chamadas == 2 and espiao.pedidos[0].json_schema == SCHEMA
    assert espiao.saude().ok


def test_prompt_com_secoes_vira_mensagens():
    assert montar_mensagens("só usuário\n") == [Mensagem("user", "só usuário")]
    assert montar_mensagens("### SISTEMA\nregras\n### USUÁRIO\ntexto $x\n") == [
        Mensagem("system", "regras"),
        Mensagem("user", "texto $x"),
    ]
