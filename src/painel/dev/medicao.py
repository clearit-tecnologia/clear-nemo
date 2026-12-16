"""Medição do dashboard (spec 008, T10; CA008-16): `painel dev medir`.

Mede, contra um servidor no ar (em geral com o volume de `painel dev semear --meses 12`):

- **servidor:** tempo de resposta de `GET /api/dashboard` (os dados da página inicial) e de `GET /app/painel` (o
  HTML da SPA), N vezes cada, com sessão de verdade; registra p50, p95 e máximo. Meta do plano: p95 ≤ 1 s.
- **carregamento inicial (navegador):** só com o Playwright instalado (chega com a 010-T12). Abre `/app/painel` N
  vezes, cada uma numa aba nova com cache vazio, e conta do início da navegação até o bloco "Prioridades da semana"
  aparecer. Meta do CA008-16: até 3 s em pelo menos 95% das medições.

Sem o Playwright, o resultado traz `navegador: null` e o motivo; o CA fica "não medido", nunca "atende".
O resultado vai para a saída padrão e, com `--saida`, para um JSON (para comparar antes e depois na T11).
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any

import httpx

from painel.acesso import csrf
from painel.acesso.autorizacao import nome_cookie_pre_sessao

META_CARREGAMENTO_S = 3.0  # CA008-16
META_FRACAO = 0.95  # CA008-16: "em pelo menos 95% das medições"
META_SERVIDOR_P95_S = 1.0  # plano 008 §10, CA 16
ROTAS_SERVIDOR = ("/api/dashboard", "/app/painel")
SELETOR_PRONTO = "#prioridades-titulo"  # o bloco principal da página inicial (Painel.tsx)
ESPERA_MAXIMA_MS = 30_000


class MedicaoRecusada(RuntimeError):
    """Login recusado, rota com erro ou parâmetro inválido: a medição não vale."""


@dataclass(frozen=True)
class Serie:
    rota: str
    amostras_s: list[float]

    @property
    def p50(self) -> float:
        return percentil(self.amostras_s, 0.50)

    @property
    def p95(self) -> float:
        return percentil(self.amostras_s, 0.95)

    @property
    def maximo(self) -> float:
        return max(self.amostras_s)

    def resumo(self) -> dict[str, Any]:
        return {
            "rota": self.rota,
            "n": len(self.amostras_s),
            "p50_s": arred(self.p50),
            "p95_s": arred(self.p95),
            "max_s": arred(self.maximo),
            "amostras_s": [arred(x) for x in self.amostras_s],
        }


@dataclass
class Resultado:
    url: str
    vezes: int
    medido_em: str
    servidor: list[dict[str, Any]] = field(default_factory=list)
    navegador: dict[str, Any] | None = None
    navegador_motivo: str | None = None
    servidor_atende: bool = False
    carregamento_atende: bool | None = None  # None = não medido (sem Playwright)

    @property
    def ca008_16(self) -> str:
        if self.carregamento_atende is None:
            return "não medido (sem navegador)"
        return "atende" if self.carregamento_atende and self.servidor_atende else "não atende"

    def como_dict(self) -> dict[str, Any]:
        return asdict(self) | {"ca008_16": self.ca008_16}


def percentil(amostras: Sequence[float], p: float) -> float:
    """Percentil pelo método do posto mais próximo (sem interpolação): o p95 é uma medição real."""
    if not amostras:
        raise ValueError("sem amostras")
    ordenadas = sorted(amostras)
    return ordenadas[max(0, math.ceil(p * len(ordenadas)) - 1)]


def fracao_ate(amostras: Sequence[float], limite: float) -> float:
    return sum(1 for x in amostras if x <= limite) / len(amostras)


def arred(x: float) -> float:
    return round(x, 4)


def entrar(cliente: httpx.Client, usuario: str, senha: str) -> None:
    """Mesmo fluxo do formulário: pré-sessão, token CSRF derivado dela e POST em `/entrar` (303 = sessão aberta)."""
    https = str(cliente.base_url).startswith("https://")
    cliente.get("/api/sessao/entrada")
    pre = cliente.cookies.get(nome_cookie_pre_sessao(https))
    if not pre:
        raise MedicaoRecusada("o servidor não devolveu o cookie de pré-sessão")
    r = cliente.post(
        "/entrar",
        data={
            "usuario": usuario,
            "senha": senha,
            "destino": "/app/painel",
            "csrf_token": csrf.token_de_pre_sessao(pre),
        },
        headers={"Origin": str(cliente.base_url).rstrip("/")},
    )
    if r.status_code != 303:
        raise MedicaoRecusada(f"login recusado (HTTP {r.status_code}); confira usuário e senha")


def medir_servidor(
    cliente: httpx.Client,
    vezes: int,
    *,
    rotas: Sequence[str] = ROTAS_SERVIDOR,
    relogio: Callable[[], float] = time.perf_counter,
) -> list[Serie]:
    """Uma requisição de aquecimento por rota (fora da conta) e depois `vezes` medições, alternando as rotas."""
    amostras: dict[str, list[float]] = {r: [] for r in rotas}
    for rota in rotas:
        _pedir(cliente, rota)
    for _ in range(vezes):
        for rota in rotas:
            inicio = relogio()
            _pedir(cliente, rota)
            amostras[rota].append(relogio() - inicio)
    return [Serie(r, a) for r, a in amostras.items()]


def _pedir(cliente: httpx.Client, rota: str) -> None:
    r = cliente.get(rota)
    if r.status_code != 200:
        raise MedicaoRecusada(f"{rota} respondeu HTTP {r.status_code}; a medição não vale")
    r.read()


def medir_navegador(url: str, cookies: list[dict[str, Any]], vezes: int) -> tuple[Serie | None, str | None]:
    """Carregamento inicial no Chromium. Sem Playwright → (None, motivo)."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return None, "Playwright não instalado (chega com a 010-T12)"
    amostras: list[float] = []
    with sync_playwright() as p:
        navegador = p.chromium.launch()
        try:
            for _ in range(vezes):
                ctx = navegador.new_context(base_url=url)  # contexto novo = cache vazio (primeiro acesso)
                ctx.add_cookies(cookies)
                pagina = ctx.new_page()
                inicio = time.perf_counter()
                pagina.goto("/app/painel", wait_until="commit")
                pagina.wait_for_selector(SELETOR_PRONTO, state="visible", timeout=ESPERA_MAXIMA_MS)
                amostras.append(time.perf_counter() - inicio)
                ctx.close()
        finally:
            navegador.close()
    return Serie("/app/painel (navegador)", amostras), None


def medir(url: str, usuario: str, senha: str, vezes: int = 30, *, navegador: bool = True) -> Resultado:
    if not 5 <= vezes <= 1000:
        raise MedicaoRecusada("--vezes deve ficar entre 5 e 1000")
    url = url.rstrip("/")
    res = Resultado(url=url, vezes=vezes, medido_em=datetime.now(UTC).isoformat(timespec="seconds"))
    with httpx.Client(base_url=url, follow_redirects=False, timeout=60) as cliente:
        entrar(cliente, usuario, senha)
        series = medir_servidor(cliente, vezes)
        cookies = [{"name": c.name, "value": c.value, "url": url} for c in cliente.cookies.jar]
    res.servidor = [s.resumo() for s in series]
    res.servidor_atende = all(s.p95 <= META_SERVIDOR_P95_S for s in series)
    if navegador:
        serie, motivo = medir_navegador(url, cookies, vezes)
    else:
        serie, motivo = None, "desligado por --sem-navegador"
    res.navegador_motivo = motivo
    if serie is not None:
        fracao = fracao_ate(serie.amostras_s, META_CARREGAMENTO_S)
        res.navegador = serie.resumo() | {"fracao_ate_3s": arred(fracao)}
        res.carregamento_atende = fracao >= META_FRACAO
    return res


def texto(res: Resultado) -> str:
    linhas = [f"Medição de {res.url} ({res.vezes} vezes por rota, {res.medido_em})"]
    for s in res.servidor:
        linhas.append(
            f"  servidor {s['rota']}: p50 {s['p50_s']:.3f} s · p95 {s['p95_s']:.3f} s · máx {s['max_s']:.3f} s"
        )
    linhas.append(f"  servidor p95 ≤ {META_SERVIDOR_P95_S:.0f} s: {'sim' if res.servidor_atende else 'NÃO'}")
    if res.navegador:
        n = res.navegador
        linhas.append(
            f"  navegador: p50 {n['p50_s']:.3f} s · p95 {n['p95_s']:.3f} s · "
            f"{n['fracao_ate_3s'] * 100:.0f}% até {META_CARREGAMENTO_S:.0f} s"
        )
    else:
        linhas.append(f"  navegador: não medido — {res.navegador_motivo}")
    linhas.append(f"CA008-16: {res.ca008_16}")
    return "\n".join(linhas)
