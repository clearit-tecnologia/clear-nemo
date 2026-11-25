import itertools
import threading

import pytest

from painel.coleta.contrato import FalhaColeta
from painel.coleta.http import TOKEN_UA, ClienteEducado
from tests.servidor_falso import RespostaFalsa

CONTATO = "contato@exemplo.com.br"


def _cliente(banco, **kw):
    padrao = {
        "url_banco": banco.url_app,
        "contato": CONTATO,
        "intervalo_dominio_s": 0,
        "dormir": lambda s: None,
        "permitir_rede_local": True,
    }
    return ClienteEducado(**(padrao | kw))


def test_robots_proibe_caminho_com_curinga(banco, servidor):
    s = servidor()
    s.definir("/robots.txt", "User-agent: *\nDisallow: /privado/*.pdf$\n")
    s.definir("/privado/a.pdf", "x")
    s.definir("/publico", "ok")
    with _cliente(banco) as c:
        with pytest.raises(FalhaColeta) as erro:
            c.get(s.url("/privado/a.pdf"))
        assert erro.value.tipo == "robots"
        assert c.get(s.url("/publico")).conteudo == b"ok"
    assert "/privado/a.pdf" not in s.caminhos()
    assert s.caminhos().count("/robots.txt") == 1  # cache por host


def test_robots_especifico_do_nosso_agente(banco, servidor):
    s = servidor()
    s.definir("/robots.txt", f"User-agent: {TOKEN_UA}\nDisallow: /\n\nUser-agent: *\nAllow: /\n")
    with _cliente(banco) as c, pytest.raises(FalhaColeta, match="robots"):
        c.get(s.url("/qualquer"))


def test_robots_ausente_libera_e_5xx_falha(banco, servidor):
    s = servidor()
    s.definir("/pagina", "ok")  # /robots.txt → 404
    with _cliente(banco) as c:
        assert c.get(s.url("/pagina")).status == 200
    s2 = servidor("127.0.0.2")
    s2.definir("/robots.txt", RespostaFalsa(503, "fora"))
    s2.definir("/pagina", "ok")
    with _cliente(banco) as c, pytest.raises(FalhaColeta) as erro:
        c.get(s2.url("/pagina"))
    assert erro.value.tipo == "robots_indisponivel"
    assert "/pagina" not in s2.caminhos()


def test_user_agent_em_todas_as_requisicoes(banco, servidor):
    s = servidor()
    s.definir("/robots.txt", "User-agent: *\nAllow: /\n")
    s.definir("/a", RespostaFalsa(302, "", {"Location": "/b"}))
    s.definir("/b", "ok")
    s.definir("/login", "ok")
    with _cliente(banco) as c:
        c.get(s.url("/a"))
        c.post(s.url("/login"), dados={"email": "x"})
    assert len(s.requisicoes) == 4
    for r in s.requisicoes:
        assert r.cabecalhos["User-Agent"] == f"{TOKEN_UA}/0.1.0 (+{CONTATO})"


def test_novas_tentativas_so_em_5xx_e_429(banco, servidor):
    s = servidor()
    s.definir("/robots.txt", "")
    s.definir("/instavel", RespostaFalsa(503), RespostaFalsa(429), RespostaFalsa(500), "ok")
    s.definir("/nao-existe", RespostaFalsa(404))
    esperas = []
    with _cliente(banco, dormir=esperas.append) as c:
        r = c.get(s.url("/instavel"))
        assert (r.status, r.tentativas) == (200, 4)
        assert esperas == [2.0, 4.0, 8.0]
        with pytest.raises(FalhaColeta) as erro:
            c.get(s.url("/nao-existe"))
    assert erro.value.tipo == "http"
    assert s.caminhos().count("/nao-existe") == 1  # 4xx não é repetido


def test_esgota_tentativas_e_falha(banco, servidor):
    s = servidor()
    s.definir("/robots.txt", "")
    s.definir("/fora", RespostaFalsa(502))
    s.definir("/negado", RespostaFalsa(403))
    with _cliente(banco) as c:
        with pytest.raises(FalhaColeta) as erro:
            c.get(s.url("/fora"))
        assert (erro.value.tipo, erro.value.tentativas) == ("http", 4)
        with pytest.raises(FalhaColeta) as erro:
            c.get(s.url("/negado"))
        assert erro.value.tipo == "acesso_negado"


def test_rede_indisponivel(banco):
    with _cliente(banco) as c, pytest.raises(FalhaColeta) as erro:
        c.get("http://127.0.0.1:9/x")
    assert erro.value.tipo == "robots_indisponivel"


def test_limite_de_tamanho(banco, servidor):
    s = servidor()
    s.definir("/robots.txt", "")
    s.definir("/grande", b"x" * 3000)
    with _cliente(banco, tamanho_max_mb=0.001) as c, pytest.raises(FalhaColeta) as erro:
        c.get(s.url("/grande"))
    assert erro.value.tipo == "tamanho_excedido"


@pytest.mark.lento
def test_ritmo_de_2s_por_dominio_entre_clientes_e_threads(banco, servidor):
    s = servidor()
    s.definir("/robots.txt", "")
    for i in range(5):
        s.definir(f"/fonte{i}", "ok")
        s.definir(f"/fonte{i}/anexo.pdf", "pdf")
    outro = servidor("127.0.0.2")
    outro.definir("/robots.txt", "")
    outro.definir("/x", "ok")

    def agendado():
        with ClienteEducado(url_banco=banco.url_app, contato=CONTATO, permitir_rede_local=True) as c:
            for i in range(3):
                c.get(s.url(f"/fonte{i}"))
                c.get(s.url(f"/fonte{i}/anexo.pdf"))

    def manual():
        with ClienteEducado(url_banco=banco.url_app, contato=CONTATO, permitir_rede_local=True) as c:
            c.get(s.url("/fonte4"))
            c.get(outro.url("/x"))

    threads = [threading.Thread(target=agendado), threading.Thread(target=manual)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    momentos = sorted(r.momento for r in s.requisicoes)
    assert len(momentos) - s.caminhos().count("/robots.txt") == 7  # 6 do agendado + 1 manual
    intervalos = [b - a for a, b in itertools.pairwise(momentos)]
    assert min(intervalos) >= 2.0 - 0.01
    assert len(outro.requisicoes) == 2
