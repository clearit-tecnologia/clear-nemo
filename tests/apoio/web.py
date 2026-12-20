"""Apoio aos testes da web: configuração, app e um cliente que entra no painel e envia o CSRF.

Contas fictícias: `ana` (administradora) e `leo` (leitura), com a mesma senha de teste.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from fastapi import FastAPI
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from painel.acesso import csrf, senha
from painel.acesso.autorizacao import nome_cookie_pre_sessao, nome_cookie_sessao
from painel.nucleo.tempo import RelogioFalso
from painel.web.app import criar_app
from painel.web.config import ConfigWeb

URL_BASE = "http://testserver"
IP_CLIENTE = "192.0.2.10"
SENHA = "senha-de-teste-ficticia"
HASH = senha.gerar(SENHA)
CONTAS = f"ana:administradora:{HASH},leo:leitura:{HASH}"
INICIO = datetime(2026, 12, 1, 13, 0, tzinfo=UTC)
# Por padrão os testes sobem sem o build da SPA (sem depender do build versionado; `/app/...` responde 503); os
# testes da SPA apontam `dir_app_react` para um build falso.
SEM_BUILD = Path(__file__).resolve().parent / "sem_build_spa"


def config(banco_url: str, **extra) -> ConfigWeb:
    valores = {
        "ambiente": "demo",
        "banco_url": banco_url,
        "auth_provedor": "teste",
        "login_teste_contas": CONTAS,
        "web_url_publica": URL_BASE,
    }
    valores.update(extra)
    return ConfigWeb(**valores)


def app_de_teste(
    banco_url: str, relogio: RelogioFalso | None = None, *, dir_app_react: Path = SEM_BUILD, **extra
) -> FastAPI:
    return criar_app(config(banco_url, **extra), relogio or RelogioFalso(INICIO), dir_app_react=dir_app_react)


class ClienteWeb(TestClient):
    """`TestClient` sem seguir redirecionamentos, que sabe entrar e manda `Origin` + CSRF nos POST."""

    def __init__(self, app: FastAPI, **kwargs) -> None:
        kwargs.setdefault("base_url", URL_BASE)
        kwargs.setdefault("follow_redirects", False)
        kwargs.setdefault("client", (IP_CLIENTE, 50000))
        super().__init__(app, **kwargs)

    @property
    def https(self) -> bool:
        return self.app.state.cfg.https

    @property
    def token_sessao(self) -> str | None:
        return self.cookies.get(nome_cookie_sessao(self.https))

    @property
    def csrf_token(self) -> str:
        token = self.token_sessao
        assert token, "cliente sem sessão"
        return csrf.token_de_sessao(token)

    def entrar(self, usuario: str = "ana", senha_: str = SENHA, *, destino: str = "/app"):
        """Como a tela de entrada da SPA (a única desde 20/12/2026): pré-sessão pela API e `POST /api/sessao` com o
        CSRF no cabeçalho. 200 = sessão aberta; 401/403/429 nas recusas."""
        self.get("/api/sessao/entrada")
        pre = self.cookies.get(nome_cookie_pre_sessao(self.https))
        assert pre, "GET /api/sessao/entrada não definiu o cookie de pré-sessão"
        return self.post(
            "/api/sessao",
            json={"usuario": usuario, "senha": senha_, "destino": destino},
            headers={"Origin": str(self.base_url).rstrip("/"), csrf.CABECALHO: csrf.token_de_pre_sessao(pre)},
        )

    def enviar(self, url: str, data: dict | None = None, *, com_csrf: bool = True, origem: str | None = URL_BASE):
        """POST como o navegador faria a partir de uma página do painel."""
        dados = dict(data or {})
        if com_csrf:
            dados["csrf_token"] = self.csrf_token
        cabecalhos = {"Origin": origem} if origem else {}
        return self.post(url, data=dados, headers=cabecalhos)


def cliente(banco_url: str, relogio: RelogioFalso | None = None, *, usuario: str | None = "ana", **kw) -> ClienteWeb:
    c = ClienteWeb(app_de_teste(banco_url, relogio), **kw)
    if usuario:
        resposta = c.entrar(usuario)
        assert resposta.status_code == 200, resposta.text
    return c


def rotas_planas(rotas) -> list:
    """Rotas do app, abrindo os roteadores incluídos (no FastAPI 0.165 o `include_router` guarda o roteador)."""
    saida = []
    for rota in rotas:
        original = getattr(rota, "original_router", None)
        if original is not None:
            saida.extend(rotas_planas(original.routes))
        else:
            saida.append(rota)
    return saida


def rotas_com_caminho(rotas, prefixo: str = "") -> list[tuple[str, object]]:
    """Como `rotas_planas`, mas com o caminho completo de cada rota. No FastAPI 0.165 a rota folha já traz o prefixo
    do próprio roteador, e o contexto de cada inclusão traz o prefixo do roteador pai (como o `/api`)."""
    saida = []
    for rota in rotas:
        original = getattr(rota, "original_router", None)
        if original is not None:
            contexto = getattr(rota, "include_context", None)
            saida.extend(rotas_com_caminho(original.routes, prefixo + (getattr(contexto, "prefix", "") or "")))
        else:
            saida.append((prefixo + getattr(rota, "path", ""), rota))
    return saida


def permissoes_da_rota(rota: APIRoute) -> list:
    """Permissões declaradas com `exige(...)` em qualquer nível da árvore de dependências da rota."""
    achadas = []
    pendentes = [rota.dependant]
    while pendentes:
        dep = pendentes.pop()
        permissao = getattr(dep.call, "permissao", None)
        if permissao is not None:
            achadas.append(permissao)
        pendentes.extend(dep.dependencies)
    return achadas
