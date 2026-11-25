"""RF03 / D001-04: detector de nova versão da Calculadora pelas releases do GitHub."""

from painel.coleta import executor
from tests.integracao.coleta_aux import ambiente, consulta, fixture, fonte

CAMINHO = "/ReceitaFederal/calculadora-rtc-regime-regular/releases.atom"


def _montar(servidor, *versoes):
    s = servidor()
    s.definir("/robots.txt", "")
    s.definir(CAMINHO, *[fixture(f"github/{v}") for v in versoes])
    return s


def test_nova_tag_vira_item_e_servidor_so_recebe_a_url_do_feed(banco, servidor, tmp_path):
    s = _montar(servidor, "releases_v1.atom", "releases_v1.atom", "releases_v2.atom")
    fonte(banco, "calculadora-rtc", "calculadora_versao", s.url(CAMINHO), diaria_apos="08:00", intervalo=None)
    amb = ambiente(banco, tmp_path)
    r1 = executor.executar(amb, "calculadora-rtc")
    assert (r1.resultado, r1.itens_novos) == ("sucesso", 2)  # linha de base: tags já existentes
    r2 = executor.executar(amb, "calculadora-rtc")
    assert (r2.resultado, r2.itens_novos) == ("sem_mudanca", 0)  # CA001-17: X → X
    r3 = executor.executar(amb, "calculadora-rtc")
    assert r3.itens_novos == 1  # CA001-16: X → Y
    novo = consulta(banco, "SELECT * FROM coleta.item WHERE chave_canonica = 'calculadora-rtc:1.7.2'")[0]
    assert novo["titulo"] == "Nova versão da base da Calculadora: 1.6.1 → 1.7.2"
    assert (novo["natureza"], novo["papel"], novo["linha_de_base"]) == ("versao_calculadora", "oficial", False)
    assert set(s.caminhos()) == {"/robots.txt", CAMINHO}  # nenhum endpoint de cálculo


def test_feed_sem_versoes_e_falha(banco, servidor, tmp_path):
    s = servidor()
    s.definir("/robots.txt", "")
    s.definir(CAMINHO, '<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"><title>x</title></feed>')
    fonte(banco, "calculadora-rtc", "calculadora_versao", s.url(CAMINHO), diaria_apos="08:00", intervalo=None)
    r = executor.executar(ambiente(banco, tmp_path), "calculadora-rtc")
    assert (r.resultado, r.tipo_falha) == ("falha", "formato_invalido")
