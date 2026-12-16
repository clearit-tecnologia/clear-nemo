"""Acessibilidade e celular do Painel em React (spec 008 CA008-09, CA008-10, CA008-13, ADR-98; T09).

Roda num navegador de verdade (Playwright, Chromium) contra o servidor vivo (uvicorn) sobre a semente 003 → 008, com
o build versionado da SPA (`src/painel/web/estatico/app`; rode `npm run build` em `web/` antes). O axe-core vem do
`web/node_modules` (o mesmo do vitest), injetado com `bypass_csp` só no contexto de verificação.

Sem o Playwright instalado (ele chega com a T12 da 010), o módulo é pulado. Para rodar:
    uv add --group dev playwright && uv run playwright install chromium
    uv run pytest -m e2e
"""

from __future__ import annotations

import socket
import threading
import time
import uuid
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest

pw = pytest.importorskip("playwright.sync_api", reason="Playwright ainda não instalado (chega com a 010-T12)")

import uvicorn  # noqa: E402

from painel import demo  # noqa: E402
from painel.acesso import csrf  # noqa: E402
from painel.acesso.autorizacao import nome_cookie_pre_sessao  # noqa: E402
from painel.coleta import catalogo  # noqa: E402
from painel.demo import etapa_008  # noqa: E402
from painel.nucleo import banco as nbanco  # noqa: E402
from painel.nucleo import tempo  # noqa: E402
from painel.nucleo.arquivos import Armazenamento  # noqa: E402
from painel.nucleo.tempo import RelogioFalso  # noqa: E402
from painel.web.app import DIR_APP_REACT, criar_app  # noqa: E402
from tests import conftest  # noqa: E402
from tests.apoio.web import INICIO, SENHA, config  # noqa: E402
from tests.integracao.perfil_aux import RAIZ  # noqa: E402

pytestmark = [pytest.mark.integracao, pytest.mark.e2e]

HOJE = tempo.hoje_local(RelogioFalso(INICIO))
AXE = RAIZ / "web" / "node_modules" / "axe-core" / "axe.min.js"
TAGS_WCAG = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]
LARGURAS_CELULAR = (360, 375)
BLOCOS = (
    "bloco-prioridades",
    "bloco-zona-franca",
    "bloco-vigencias",
    "bloco-plano",
    "bloco-descartados",
    "bloco-saude",
)


def _paginas() -> list[str]:
    alta = etapa_008.item_id(etapa_008.ID_ALTA)
    return ["/app/painel", "/app/prioridades", "/app/vigencias", "/app/zona-franca", f"/app/itens/{alta}"]


def _porta_livre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _build_em_dia() -> None:
    """O e2e testa o build versionado: se o código do React for mais novo que ele, o teste mentiria."""
    indice = DIR_APP_REACT / "index.html"
    if not indice.is_file():
        pytest.fail("Sem o build da SPA: rode `npm run build` em web/.")
    fontes = [p for p in (RAIZ / "web" / "src").rglob("*") if p.is_file() and "testes" not in p.parts]
    if max(p.stat().st_mtime for p in fontes) > indice.stat().st_mtime:
        pytest.fail("Build da SPA desatualizado em relação a web/src: rode `npm run build` em web/.")


@pytest.fixture(scope="module")
def servidor_vivo(banco_template, tmp_path_factory) -> Iterator[str]:
    """Banco descartável (do template da sessão) semeado com 003 → 006 e 008, e o app num uvicorn em thread."""
    _build_em_dia()
    if not AXE.is_file():
        pytest.fail("axe-core ausente: rode `npm ci` em web/.")
    nome = f"painel_e2e_{uuid.uuid4().hex[:12]}"
    with conftest._admin() as con:
        con.execute(f'CREATE DATABASE "{nome}" TEMPLATE "{banco_template}"')
    url_app = conftest.url_para(nome, "painel_app")
    arquivos = tmp_path_factory.mktemp("arquivos")
    with nbanco.conectar(url_app, autocommit=True) as con:
        with con.transaction():
            catalogo.sincronizar(con, RAIZ / "config" / "fontes.yaml", ator="teste", justificativa="carga de teste")
        demo.semear(con, ["006", "008"], HOJE, armazenamento=Armazenamento(arquivos))
    porta = _porta_livre()
    url = f"http://127.0.0.1:{porta}"
    app = criar_app(config(url_app, web_url_publica=url), RelogioFalso(INICIO))
    servidor = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=porta, log_level="warning"))
    thread = threading.Thread(target=servidor.run, daemon=True)
    thread.start()
    try:
        for _ in range(100):
            if servidor.started:
                break
            time.sleep(0.05)
        else:
            pytest.fail("uvicorn não subiu em 5 s")
        yield url
    finally:
        servidor.should_exit = True
        thread.join(timeout=5)
        with conftest._admin() as con:
            con.execute(f'DROP DATABASE IF EXISTS "{nome}" WITH (FORCE)')


def _cookies_de_sessao(url: str, usuario: str = "leo") -> list[dict]:
    """Entra pelo mesmo fluxo do formulário (pré-sessão + CSRF) e devolve os cookies para o navegador."""
    with httpx.Client(base_url=url, follow_redirects=False) as c:
        c.get("/api/sessao/entrada")
        pre = c.cookies.get(nome_cookie_pre_sessao(False))
        assert pre, "sem cookie de pré-sessão"
        r = c.post(
            "/entrar",
            data={
                "usuario": usuario,
                "senha": SENHA,
                "destino": "/app/painel",
                "csrf_token": csrf.token_de_pre_sessao(pre),
            },
            headers={"Origin": url},
        )
        assert r.status_code == 303, r.text
        return [{"name": k.name, "value": k.value, "url": url} for k in c.cookies.jar]


@pytest.fixture(scope="module")
def navegador():
    with pw.sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


def _contexto(navegador, url: str, **opcoes):
    ctx = navegador.new_context(base_url=url, **opcoes)
    ctx.add_cookies(_cookies_de_sessao(url))
    return ctx


def _abrir(page, caminho: str) -> None:
    page.goto(caminho)
    page.wait_for_selector("main h1")
    page.wait_for_load_state("networkidle")


def _axe(page) -> list[str]:
    page.add_script_tag(path=str(AXE))
    r = page.evaluate("(tags) => axe.run(document, {runOnly: {type: 'tag', values: tags}})", TAGS_WCAG)
    return [f"{v['id']}: {v['help']} → {[n['target'] for n in v['nodes']]}" for v in r["violations"]]


# ---- CA008-09: celular ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("largura", LARGURAS_CELULAR)
def test_ca008_09_sem_rolagem_horizontal(servidor_vivo, navegador, largura):
    ctx = _contexto(navegador, servidor_vivo, viewport={"width": largura, "height": 800})
    page = ctx.new_page()
    for caminho in _paginas():
        _abrir(page, caminho)
        page.evaluate("document.querySelectorAll('details').forEach((d) => (d.open = true))")
        largo = page.evaluate("document.scrollingElement.scrollWidth")
        visivel = page.evaluate("window.innerWidth")
        assert largo <= visivel, f"{caminho} a {largura}px: scrollWidth {largo} > {visivel}"
    ctx.close()


def test_ca008_09_blocos_legiveis_no_celular(servidor_vivo, navegador):
    ctx = _contexto(navegador, servidor_vivo, viewport={"width": 375, "height": 800})
    page = ctx.new_page()
    _abrir(page, "/app/painel")
    for bloco in BLOCOS:
        caixa = page.locator(f"#{bloco}").bounding_box()
        assert caixa and caixa["x"] >= 0 and caixa["x"] + caixa["width"] <= 375, bloco
        tamanho = page.locator(f"#{bloco} h2").evaluate("(h) => parseFloat(getComputedStyle(h).fontSize)")
        assert tamanho >= 16, f"{bloco}: título com {tamanho}px"
    ctx.close()


# ---- CA008-10: tema escuro -------------------------------------------------------------------------------------


def _fundo_escuro(page) -> bool:
    return page.evaluate(
        """() => {
          const [r, g, b] = getComputedStyle(document.body).backgroundColor.match(/\\d+/g).map(Number);
          return (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255 < 0.35;
        }"""
    )


def test_ca008_10_segue_o_sistema_e_a_escolha_persiste(servidor_vivo, navegador):
    ctx = _contexto(navegador, servidor_vivo, color_scheme="dark")
    page = ctx.new_page()
    _abrir(page, "/app/painel")
    assert _fundo_escuro(page)
    botao = page.get_by_role("button", name="Tema escuro")
    assert botao.get_attribute("aria-pressed") == "true"
    botao.click()
    assert not _fundo_escuro(page) and botao.get_attribute("aria-pressed") == "false"
    page.reload()
    page.wait_for_selector("main h1")
    assert not _fundo_escuro(page), "a escolha manual tem de valer depois de recarregar"
    ctx.close()


# ---- CA008-13: axe nos dois temas e teclado --------------------------------------------------------------------


@pytest.mark.parametrize("tema", ["light", "dark"])
def test_ca008_13_axe_sem_violacoes(servidor_vivo, navegador, tema):
    ctx = _contexto(navegador, servidor_vivo, color_scheme=tema, bypass_csp=True)
    page = ctx.new_page()
    for caminho in _paginas():
        _abrir(page, caminho)
        assert _axe(page) == [], f"{caminho} ({tema})"
        page.evaluate("document.querySelectorAll('details').forEach((d) => (d.open = true))")
        assert _axe(page) == [], f"{caminho} ({tema}, recolhidos abertos)"
    ctx.close()


def _razao(c1: str, c2: str, page) -> float:
    return page.evaluate(
        """([a, b]) => {
          const lum = (c) => {
            const [r, g, bl] = c.match(/[\\d.]+/g).slice(0, 3).map((x) => {
              const v = Number(x) / 255;
              return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
            });
            return 0.2126 * r + 0.7152 * g + 0.0722 * bl;
          };
          const [l1, l2] = [lum(a), lum(b)].sort((x, y) => y - x);
          return (l1 + 0.05) / (l2 + 0.05);
        }""",
        [c1, c2],
    )


_FOCO = """() => {
  const el = document.activeElement;
  const s = getComputedStyle(el);
  let fundo = null, n = el;
  while (n && !fundo) {
    const c = getComputedStyle(n).backgroundColor;
    if (c && !c.endsWith(', 0)') && c !== 'transparent') fundo = c;
    n = n.parentElement;
  }
  return {bloco: el.closest('section[id^="bloco-"]')?.id ?? null, estilo: s.outlineStyle,
          largura: parseFloat(s.outlineWidth), cor: s.outlineColor, fundo: fundo ?? 'rgb(255, 255, 255)',
          tag: el.tagName};
}"""


@pytest.mark.parametrize("tema", ["light", "dark"])
def test_ca008_13_teclado_percorre_os_blocos_com_foco_visivel(servidor_vivo, navegador, tema):
    ctx = _contexto(navegador, servidor_vivo, color_scheme=tema, viewport={"width": 1280, "height": 900})
    page = ctx.new_page()
    _abrir(page, "/app/painel")
    vistos: set[str] = set()
    for _ in range(400):
        page.keyboard.press("Tab")
        f = page.evaluate(_FOCO)
        if f["tag"] == "BODY":
            break
        assert f["estilo"] != "none" and f["largura"] >= 2, f"foco invisível em {f}"
        assert _razao(f["cor"], f["fundo"], page) >= 3, f"contraste do foco < 3:1 em {f}"
        if f["bloco"]:
            vistos.add(f["bloco"])
        if vistos >= set(BLOCOS):
            break
    assert set(BLOCOS) <= vistos, f"blocos fora do Tab: {set(BLOCOS) - vistos}"
    ctx.close()


def test_ca008_13_recolhidos_abrem_com_enter_e_espaco(servidor_vivo, navegador):
    ctx = _contexto(navegador, servidor_vivo)
    page = ctx.new_page()
    _abrir(page, "/app/painel")
    resumo = page.locator("#bloco-descartados summary")
    resumo.focus()
    aberto = "(s) => s.parentElement.open"
    page.keyboard.press("Enter")
    assert resumo.evaluate(aberto) is True
    page.keyboard.press(" ")
    assert resumo.evaluate(aberto) is False
    ctx.close()


def test_ca008_13_filtro_minhas_acoes_e_navegacao_no_celular_por_teclado(servidor_vivo, navegador):
    ctx = _contexto(navegador, servidor_vivo, viewport={"width": 375, "height": 800})
    page = ctx.new_page()
    _abrir(page, "/app/painel")
    minhas = page.locator("#bloco-plano").get_by_role("button", name="Minhas ações")
    minhas.focus()
    page.keyboard.press("Enter")
    assert minhas.get_attribute("aria-pressed") == "true"
    feed = page.get_by_role("navigation", name="Principal").get_by_role("link", name="Feed")
    feed.focus()
    page.keyboard.press("Enter")
    page.wait_for_url("**/app/feed")
    ctx.close()


def test_ca008_12_leitura_sem_botoes_de_decisao(servidor_vivo, navegador):
    ctx = _contexto(navegador, servidor_vivo)
    page = ctx.new_page()
    _abrir(page, "/app/painel")
    assert page.locator("#bloco-pendencias").count() == 0
    assert page.locator("#bloco-descartados form, #bloco-descartados button").count() == 0
    ctx.close()


def test_arquivos_de_apoio_existem():
    """Guarda: o caminho do axe-core e do build não mudaram de lugar sem o e2e saber."""
    assert Path(AXE).name == "axe.min.js" and DIR_APP_REACT.name == "app"
