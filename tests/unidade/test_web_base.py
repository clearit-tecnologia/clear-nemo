"""Base web da spec 010 (fase A), sem banco: configuração, senha, provedor de teste, perfis, navegação, CSRF,
limite de tentativas, filtros e CLI."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from painel.acesso import csrf, senha
from painel.acesso import limite as limite_mod
from painel.acesso.contexto import ContextoAcesso
from painel.acesso.limite import LimiteRecusasCsrf, LimiteTentativas
from painel.acesso.perfis import MATRIZ, Perfil, Permissao, pode
from painel.acesso.provedores import LoginRecusado, criar_provedor
from painel.acesso.provedores.teste import ProvedorTeste
from painel.nucleo.config import ConfiguracaoInvalida
from painel.nucleo.tempo import RelogioFalso
from painel.web import navegacao, presumidos, render
from painel.web.config import ConfigWeb
from painel.web.rotas.acesso import destino_seguro

HASH = senha.gerar("uma-senha-de-teste")


def _cfg(**kw) -> ConfigWeb:
    valores = {
        "ambiente": "demo",
        "banco_url": "postgresql://ficticio",
        "auth_provedor": "teste",
        "login_teste_contas": f"ana:administradora:{HASH}",
        "web_url_publica": "http://127.0.0.1:8000",
    }
    valores.update(kw)
    return ConfigWeb(**valores)


def _ctx(perfil: Perfil) -> ContextoAcesso:
    return ContextoAcesso("ana", "teste:ana", "Ana", perfil, uuid.uuid4(), None, "t")


# ---- configuração (trava de ambiente) -------------------------------------------------------------------
@pytest.mark.parametrize("ambiente", ["homologacao", "producao"])
def test_provedor_de_teste_so_em_dev_e_demo(ambiente):
    with pytest.raises(ConfiguracaoInvalida, match="PAINEL_AUTH_PROVEDOR=teste"):
        _cfg(ambiente=ambiente, web_url_publica="https://painel.exemplo.invalid")
    for ok in ("dev", "demo"):
        assert _cfg(ambiente=ok).auth_provedor == "teste"


def test_contas_de_teste_proibidas_em_producao():
    with pytest.raises(ConfiguracaoInvalida, match="PAINEL_LOGIN_TESTE_CONTAS"):
        _cfg(ambiente="producao", auth_provedor="oidc", web_url_publica="https://painel.exemplo.invalid")


def test_https_obrigatorio_fora_de_dev_e_demo():
    with pytest.raises(ConfiguracaoInvalida, match="https://"):
        _cfg(ambiente="homologacao", auth_provedor="oidc", login_teste_contas=None)
    with pytest.raises(ConfiguracaoInvalida, match="https://"):
        _cfg(
            ambiente="homologacao",
            auth_provedor="oidc",
            login_teste_contas=None,
            web_url_publica="https://painel.exemplo.invalid",
            web_origens="http://10.0.0.5",
        )
    cfg = _cfg(
        ambiente="homologacao",
        auth_provedor="oidc",
        login_teste_contas=None,
        web_url_publica="https://Painel.Exemplo.invalid/",
    )
    assert cfg.https and cfg.web_url_publica == "https://painel.exemplo.invalid"


def test_origens_extras_por_virgula_e_url_sem_caminho(monkeypatch):
    monkeypatch.setenv("PAINEL_WEB_ORIGENS", "http://localhost:8000, http://10.0.0.5:8000")
    cfg = _cfg()
    assert cfg.origens_permitidas == {"http://127.0.0.1:8000", "http://localhost:8000", "http://10.0.0.5:8000"}
    with pytest.raises(ValueError, match="sem caminho"):
        _cfg(web_url_publica="http://127.0.0.1:8000/painel")


def test_carregar_sem_variaveis_nao_sobe(monkeypatch):
    from painel.web import config

    for nome in ("PAINEL_AMBIENTE", "PAINEL_BANCO_URL", "PAINEL_AUTH_PROVEDOR", "PAINEL_WEB_URL_PUBLICA"):
        monkeypatch.delenv(nome, raising=False)
    with pytest.raises(ConfiguracaoInvalida, match="PAINEL_AUTH_PROVEDOR"):
        config.carregar()


def test_criar_provedor():
    assert criar_provedor(_cfg()).nome == "teste"
    with pytest.raises(ConfiguracaoInvalida, match="exige PAINEL_LOGIN_TESTE_CONTAS"):
        criar_provedor(_cfg(login_teste_contas=None))
    with pytest.raises(ConfiguracaoInvalida, match="fase B"):
        criar_provedor(_cfg(auth_provedor="oidc", login_teste_contas=None))


# ---- senha e provedor de teste -----------------------------------------------------------------------------
def test_hash_de_senha_formato_e_conferencia():
    partes = HASH.split("$")
    assert partes[:4] == ["scrypt", "16384", "8", "1"] and len(partes) == 6
    assert senha.conferir("uma-senha-de-teste", HASH)
    assert not senha.conferir("outra", HASH)
    assert not senha.conferir("uma-senha-de-teste", None)  # conta inexistente: roda o scrypt e recusa
    assert senha.gerar("x") != senha.gerar("x")  # salt aleatório


@pytest.mark.parametrize("ruim", ["", "scrypt$1$8$1$AA==$AA==", "bcrypt$16384$8$1$a$b", HASH.replace("16384", "2")])
def test_hash_fora_do_formato_e_recusado(ruim):
    with pytest.raises(senha.HashInvalido):
        senha.validar_formato(ruim)


def test_provedor_de_teste_le_contas_e_autentica():
    p = ProvedorTeste.de_texto(f"ana:administradora:{HASH}, leo:leitura:{HASH}")
    ident = p.autenticar(" Ana ", "uma-senha-de-teste")
    assert (ident.ator, ident.ator_id, ident.perfil) == ("ana", "teste:ana", Perfil.ADMINISTRADORA)
    assert p.conhece("LEO") and not p.conhece("zeca")
    with pytest.raises(LoginRecusado) as e:
        p.autenticar("ana", "errada")
    assert e.value.motivo == "senha_incorreta"
    with pytest.raises(LoginRecusado) as e:
        p.autenticar("zeca", "uma-senha-de-teste")
    assert e.value.motivo == "conta_inexistente"


@pytest.mark.parametrize(
    "texto",
    [
        "ana:administradora",
        "ana:root:" + HASH,
        "Ana Maria:leitura:" + HASH,
        "ana:leitura:xyz",
        f"ana:leitura:{HASH},ana:administradora:{HASH}",
        " , ",
    ],
)
def test_provedor_de_teste_recusa_contas_invalidas_sem_mostrar_o_hash(texto):
    with pytest.raises(ConfiguracaoInvalida) as e:
        ProvedorTeste.de_texto(texto)
    assert HASH.split("$")[-1] not in str(e.value)


# ---- perfis e navegação -----------------------------------------------------------------------------------
def test_matriz_do_plano_010():
    adm, leit = MATRIZ[Perfil.ADMINISTRADORA], MATRIZ[Perfil.LEITURA]
    assert adm == frozenset(Permissao)
    assert leit == {Permissao.VER, Permissao.EXPORTAR, Permissao.USAR_CHATBOT}
    assert not pode(None, Permissao.VER) and not pode("root", Permissao.VER) and pode("leitura", Permissao.VER)


def test_navegacao_filtrada_pelo_perfil():
    assert navegacao.itens_para(None) == []
    adm = [i.href for i in navegacao.itens_para(_ctx(Perfil.ADMINISTRADORA))]
    leit = [i.href for i in navegacao.itens_para(_ctx(Perfil.LEITURA))]
    assert adm == [
        "/",
        "/feed",
        "/relevancia/descartados",
        "/revisao",
        "/acoes",
        "/alertas",
        "/chat",
        "/perfil",
        "/mapa",
        "/referencias",
        "/auditoria",
    ]
    assert leit == adm[:-1]


@pytest.mark.parametrize(
    ("caminho", "area"),
    [
        ("/", "dashboard"),
        ("/mapa", "mapa"),
        ("/mapa/x", "mapa"),
        ("/mapas", None),
        ("/relevancia/descartados/1", "descartados"),
        ("/entrar", None),
    ],
)
def test_area_ativa_pelo_caminho(caminho, area):
    assert navegacao.area_do_caminho(caminho) == area


def test_registro_de_presumidos():
    p = presumidos.registrar("teste-unidade-x", "Valor de exemplo")
    assert presumidos.PRESUMIDOS["teste-unidade-x"] == p
    assert presumidos.registrar("teste-unidade-x", "Valor de exemplo") == p
    with pytest.raises(ValueError, match="outra descrição"):
        presumidos.registrar("teste-unidade-x", "Outro")
    with pytest.raises(ValueError, match="fora do padrão"):
        presumidos.registrar("Com Espaço", "x")
    del presumidos.PRESUMIDOS["teste-unidade-x"]


# ---- CSRF, redirecionamento e limite --------------------------------------------------------------------
def test_conferencia_de_origem():
    ok = {"http://127.0.0.1:8000"}
    assert csrf.conferir_origem("http://127.0.0.1:8000", None, ok)
    assert not csrf.conferir_origem("http://127.0.0.1:8001", "http://127.0.0.1:8000/x", ok)  # Origin decide
    assert csrf.conferir_origem(None, "http://127.0.0.1:8000/mapa?a=1", ok)
    assert not csrf.conferir_origem("null", None, ok)
    assert not csrf.conferir_origem(None, None, ok)
    assert csrf.conferir_token("a", "a") and not csrf.conferir_token("", "") and not csrf.conferir_token("a", "b")
    assert csrf.token_de_sessao("t") != csrf.token_de_pre_sessao("t")


@pytest.mark.parametrize(
    ("destino", "esperado"),
    [
        ("/mapa?x=1", "/mapa?x=1"),
        ("//evil.example", "/"),
        ("/\\evil.example", "/"),
        ("https://e.x/", "/"),
        ("mapa", "/"),
        ("/entrar", "/"),
        ("/a\r\nSet-Cookie:x", "/"),
        (None, "/"),
        ("/" + "a" * 600, "/"),
    ],
)
def test_destino_seguro(destino, esperado):
    assert destino_seguro(destino) == esperado


def test_limite_de_tentativas():
    relogio = RelogioFalso(datetime(2026, 12, 1, tzinfo=UTC))
    limite = LimiteTentativas(relogio)
    assert [limite.registrar_falha("ana", "1.1.1.1") for _ in range(5)] == [False] * 4 + [True]
    assert limite.bloqueado("ANA", "1.1.1.1") and not limite.bloqueado("ana", "2.2.2.2")
    relogio.avancar(timedelta(minutes=5))
    assert not limite.bloqueado("ana", "1.1.1.1")
    assert limite.registrar_falha("ana", "1.1.1.1") is False  # recomeça do zero
    for _ in range(3):
        limite.registrar_falha("leo", None)
    relogio.avancar(timedelta(minutes=16))  # falhas fora da janela não contam
    assert [limite.registrar_falha("leo", None) for _ in range(4)] == [False] * 4
    limite.limpar("leo", None)
    assert not limite.bloqueado("leo", None)


def test_limite_por_ip_com_muitos_usuarios():
    relogio = RelogioFalso(datetime(2026, 12, 1, tzinfo=UTC))
    limite = LimiteTentativas(relogio)
    ip = "1.1.1.1"
    # cada usuário fica abaixo do limite do par, mas o IP soma as falhas de todos
    disparos = [limite.registrar_falha(f"conta{i}", ip) for i in range(limite_mod.MAX_FALHAS_IP)]
    assert disparos == [False] * (limite_mod.MAX_FALHAS_IP - 1) + [True]
    assert limite.bloqueado("outra-conta", ip)  # qualquer usuário, deste IP
    assert not limite.bloqueado("outra-conta", "2.2.2.2") and not limite.bloqueado("conta0", "2.2.2.2")
    relogio.avancar(limite_mod.BLOQUEIO)
    assert not limite.bloqueado("outra-conta", ip)


def test_limite_por_usuario_de_muitos_ips():
    relogio = RelogioFalso(datetime(2026, 12, 1, tzinfo=UTC))
    limite = LimiteTentativas(relogio)
    n = limite_mod.MAX_FALHAS_USUARIO
    assert n > limite_mod.MAX_FALHAS and limite_mod.MAX_FALHAS_IP > limite_mod.MAX_FALHAS
    disparos = [limite.registrar_falha("Ana", f"10.0.0.{i}") for i in range(n)]
    assert disparos == [False] * (n - 1) + [True]
    assert limite.bloqueado("ana", "10.9.9.9")  # de qualquer IP
    assert not limite.bloqueado("leo", "10.0.0.1")  # os IPs não ficaram bloqueados para outras contas
    limite.limpar("ana", "10.9.9.9")  # sucesso num par não zera o limite por usuário
    assert limite.bloqueado("ana", "10.9.9.9")


def test_limite_evicao_preserva_bloqueio():
    relogio = RelogioFalso(datetime(2026, 12, 1, tzinfo=UTC))
    limite = LimiteTentativas(relogio, max_chaves=60)
    for i in range(10):  # vencem antes da enxurrada
        limite.registrar_falha(f"velha{i}", f"8.8.8.{i}")
    relogio.avancar(limite_mod.JANELA + timedelta(seconds=1))
    for _ in range(limite_mod.MAX_FALHAS):
        limite.registrar_falha("alvo", "7.7.7.7")  # bloqueado e, daqui em diante, a entrada mais antiga
    assert limite.bloqueado("alvo", "7.7.7.7")
    for i in range(200):  # muitas chaves novas, uma por segundo
        relogio.avancar(timedelta(seconds=1))
        limite.registrar_falha(f"u{i}", f"5.5.{i // 250}.{i % 250}")
        assert len(limite._estados) <= 60
    assert limite.bloqueado("alvo", "7.7.7.7")  # bloqueio ativo nunca é descartado
    assert ("par", "alvo", "7.7.7.7") in limite._estados
    assert ("usuario", "alvo") not in limite._estados  # a mais antiga não bloqueada saiu
    assert not any(c[1].startswith("velha") for c in limite._estados if c[0] != "ip")


def test_limite_evicao_descarta_vencidas_antes_das_ativas():
    relogio = RelogioFalso(datetime(2026, 12, 1, tzinfo=UTC))
    limite = LimiteTentativas(relogio, max_chaves=30)
    for i in range(5):
        limite.registrar_falha(f"velha{i}", None)  # 2 chaves cada (sem IP não há limite por IP)
    relogio.avancar(limite_mod.JANELA + timedelta(seconds=1))
    for i in range(10):
        limite.registrar_falha(f"nova{i}", f"3.3.3.{i}")  # 3 chaves cada
    nomes = {c[1] for c in limite._estados if c[0] == "usuario"}
    assert not any(n.startswith("velha") for n in nomes)
    assert {f"nova{i}" for i in range(10)} <= nomes  # só as vencidas saíram


def test_recusas_csrf_por_ip_na_janela():
    relogio = RelogioFalso(datetime(2026, 12, 1, tzinfo=UTC))
    recusas = LimiteRecusasCsrf(relogio)
    assert [recusas.registrar("1.1.1.1") for _ in range(3)] == [1, 2, 3]
    assert recusas.registrar("2.2.2.2") == 1
    relogio.avancar(limite_mod.JANELA_CSRF + timedelta(seconds=1))
    assert recusas.registrar("1.1.1.1") == 1  # janela nova


# ---- filtros Jinja ------------------------------------------------------------------------------------------
def test_filtros():
    assert render._data_hora(datetime(2026, 12, 1, 18, 5, tzinfo=UTC)) == "01/12/2026 15:05"
    assert render._data_hora(None) == "—"
    assert render._data(date(2026, 12, 1)) == "01/12/2026"
    assert render._data(datetime(2026, 12, 2, 1, 0, tzinfo=UTC)) == "01/12/2026"  # ainda dia 1 em São Paulo
    assert render._numero_br(1234567) == "1.234.567"
    assert render._numero_br(Decimal("1234.5")) == "1.234,5"
    assert render._numero_br(0.1, 2) == "0,10"
    assert render._numero_br(None) == "—"
    assert render._cnpj("12345678000195") == "12.345.678/0001-95"
    assert render._cnpj("12.ABC.345/01DE-35") == "12.ABC.345/01DE-35"
    assert render._cnpj("123") == "123" and render._cnpj(None) == "—"


def test_autoescape_e_globais(tmp_path):
    (tmp_path / "_teste_minimo.html").write_text(
        "{{ texto }}|{{ pode(Permissao.VER_AUDITORIA) }}|{{ url_estatico('css/painel.css') }}", encoding="utf-8"
    )
    templates = render.criar_templates(tmp_path)
    t = templates.env.get_template("_teste_minimo.html")
    assert t.render(texto="<b>", ctx=_ctx(Perfil.LEITURA)) == "&lt;b&gt;|False|/estatico/css/painel.css"
    assert t.render(texto="", ctx=_ctx(Perfil.ADMINISTRADORA)).split("|")[1] == "True"
    assert t.render(texto="", ctx=None).split("|")[1] == "False"


# ---- CLI ------------------------------------------------------------------------------------------------------
def test_cli_web_senha_gera_hash_sem_mostrar_a_senha(monkeypatch, capsys):
    from painel import cli

    respostas = iter(["senha-bem-comprida", "senha-bem-comprida"])
    monkeypatch.setattr("getpass.getpass", lambda _prompt="": next(respostas))
    assert cli.main(["web", "senha"]) == 0
    saida = capsys.readouterr().out.strip()
    assert senha.conferir("senha-bem-comprida", saida) and "senha-bem-comprida" not in saida


@pytest.mark.parametrize(
    ("primeira", "segunda", "erro"),
    [("curta", "curta", "12 caracteres"), ("senha-bem-comprida", "outra-coisa-xyz", "não conferem")],
)
def test_cli_web_senha_recusa(monkeypatch, capsys, primeira, segunda, erro):
    from painel import cli

    respostas = iter([primeira, segunda])
    monkeypatch.setattr("getpass.getpass", lambda _prompt="": next(respostas))
    assert cli.main(["web", "senha"]) == 2
    assert erro in capsys.readouterr().err


def test_cli_web_executar_nao_sobe_com_provedor_de_teste_em_producao(monkeypatch, capsys):
    from painel import cli

    monkeypatch.setenv("PAINEL_AMBIENTE", "producao")
    monkeypatch.setenv("PAINEL_BANCO_URL", "postgresql://ficticio")
    monkeypatch.setenv("PAINEL_AUTH_PROVEDOR", "teste")
    monkeypatch.setenv("PAINEL_WEB_URL_PUBLICA", "https://painel.exemplo.invalid")
    monkeypatch.setattr("uvicorn.run", lambda *a, **k: pytest.fail("não deveria subir"))
    assert cli.main(["web", "executar"]) == 2
    assert "PAINEL_AUTH_PROVEDOR=teste" in capsys.readouterr().err
