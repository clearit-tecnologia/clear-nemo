"""Validação das fontes do catálogo nos portais reais (D001-02, tarefa T32).

Uma requisição por fonte (mais o robots.txt), pelo cliente educado: respeita robots.txt, ritmo de
2 s por domínio e user-agent com contato. Não baixa anexos, não faz login no INLABS, não chama APIs
de cálculo. Registra para cada URL: abre / lista itens datados / exige JS / bloqueada.

Uso (o contato do user-agent vem do ambiente, nunca do repositório):
    export PAINEL_BANCO_URL="postgresql://painel_app@/painel_dev?host=$HOME/.cache/painel-tributario/pg&port=54329"
    PAINEL_CONTATO_UA=<contato da D001-10> uv run python scripts/validar_fontes.py [--saida docs/validacao-fontes.md]
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from datetime import UTC, datetime
from pathlib import Path

from bs4 import BeautifulSoup

from painel.coleta import catalogo, normalizacao
from painel.coleta.contrato import FalhaColeta
from painel.coleta.http import ClienteEducado, parece_desafio

DATA = re.compile(r"\b\d{2}/\d{2}/\d{4}\b|\b\d{1,2}º? de [a-zç]+ de \d{4}\b", re.IGNORECASE)


def sondar(f, params: dict, cliente: ClienteEducado) -> dict:
    url = f.url
    if f.tipo == "inlabs":
        url = params["url_base"].rstrip("/") + "/"
    elif f.tipo == "api_legislativo":
        url = f.url.rstrip("/") + (
            "/proposicoes?keywords=CBS&itens=5"
            if params["casa"] == "camara"
            else "/materia/pesquisa/lista.json?palavraChave=CBS"
        )
    linha = {"codigo": f.codigo, "url": url, "situacao": "", "detalhe": ""}
    try:
        r = cliente.get(url, aceitar=(200,), cabecalhos={"Accept": "*/*"})
    except FalhaColeta as e:
        linha["situacao"] = "bloqueada" if e.bloqueio else f"falha ({e.tipo})"
        linha["detalhe"] = e.detalhe
        return linha
    if parece_desafio(r.conteudo) and f.tipo == "html":
        linha["situacao"], linha["detalhe"] = "bloqueada", "página de desafio/captcha"
        return linha
    if f.tipo in ("html", "planalto_capitulos"):
        soup = normalizacao.limpar_html(BeautifulSoup(r.conteudo, "lxml"))
        seletor = params.get("seletor_conteudo", "body")
        alvo = soup.select_one(seletor)
        if alvo is None:
            linha["situacao"], linha["detalhe"] = "seletor ausente", f"'{seletor}' não encontrado"
            return linha
        texto = normalizacao.normalizar(alvo.get_text(" "))
        filtro = re.compile(params["filtro_link"], re.I) if params.get("filtro_link") else None
        links = [
            a.get("href")
            for a in alvo.select(params.get("seletor_links", "a[href]"))
            if a.get("href") and (filtro is None or filtro.search(a.get("href")))
        ]
        datas = len(DATA.findall(alvo.get_text(" ")))
        js = len(texto) < 300 or (bool(soup.find("noscript")) and len(links) < 3)
        linha["situacao"] = "exige JS?" if js else "lista itens datados" if datas >= 3 else "abre"
        linha["detalhe"] = f"{len(texto)} caracteres no seletor, {len(links)} links, {datas} datas"
    elif f.tipo == "rss":
        n = len(re.findall(rb"<item[\s>]|<entry[\s>]", r.conteudo))
        linha["situacao"] = "lista itens datados" if n else "abre (sem itens)"
        linha["detalhe"] = f"{n} itens no feed"
    elif f.tipo == "calculadora_versao":
        n = len(re.findall(rb"<entry[\s>]", r.conteudo))
        linha["situacao"], linha["detalhe"] = ("lista itens datados" if n else "abre (sem versões)"), f"{n} releases"
    else:
        linha["situacao"], linha["detalhe"] = "abre", f"HTTP {r.status}, {len(r.conteudo)} bytes"
    return linha


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--catalogo", default="config/fontes.yaml")
    ap.add_argument("--saida")
    args = ap.parse_args()
    contato, banco = os.environ.get("PAINEL_CONTATO_UA"), os.environ.get("PAINEL_BANCO_URL")
    if not contato or not banco:
        print("Defina PAINEL_CONTATO_UA e PAINEL_BANCO_URL.", file=sys.stderr)
        return 2
    cat, efetivos = catalogo.carregar(Path(args.catalogo))
    linhas = []
    with ClienteEducado(url_banco=banco, contato=contato, timeout_s=30) as cliente:
        for f in cat.fontes:
            linha = sondar(f, efetivos[f.codigo], cliente)
            print(f"{linha['codigo']:<32} {linha['situacao']:<22} {linha['detalhe']}", flush=True)
            linhas.append(linha)
    if args.saida:
        agora = datetime.now(UTC).strftime("%d/%m/%Y %H:%M UTC")
        corpo = [
            f"# Validação das fontes nos portais reais (D001-02)\n\nExecutada em {agora}, pelo cliente educado.\n",
            "| Fonte | URL sondada | Resultado | Detalhe |",
            "| --- | --- | --- | --- |",
        ]
        corpo += [f"| `{x['codigo']}` | {x['url']} | {x['situacao']} | {x['detalhe']} |" for x in linhas]
        Path(args.saida).write_text("\n".join(corpo) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
