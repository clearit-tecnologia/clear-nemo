"""Coletor `html`: páginas de listagem dos portais oficiais (spec 001 §6.1, §6.5).

- Seletor de conteúdo obrigatório: ausente = falha `seletor_ausente` (nunca cai no `<body>`).
- Conteúdo normalizado abaixo do mínimo = falha `conteudo_curto`.
- Página mudou: links novos (filtrados) viram candidatos; fonte oficial arquiva o anexo (PDF/XML)
  ou, sem anexo, a própria página do link.
- Anexos já conhecidos são reconsultados (GET condicional quando o servidor oferece ETag ou
  Last-Modified; senão, uma vez por dia), no máximo `max_revalidacoes` por execução.
"""

from __future__ import annotations

import re
from datetime import timedelta
from pathlib import PurePosixPath
from urllib.parse import urldefrag, urljoin, urlsplit

from bs4 import BeautifulSoup

from painel.coleta import chaves, normalizacao
from painel.coleta.contrato import (
    Anexo,
    Candidato,
    ContextoColeta,
    FalhaColeta,
    FonteVigente,
    ResultadoColeta,
    RevalidacaoAnexo,
)
from painel.coleta.http import falha_desafio, parece_desafio
from painel.coleta.parametros import ParametrosHtml

_TIPOS_ANEXO = ("application/pdf", "application/xml", "text/xml", "application/zip", "application/octet-stream")


class ColetorHtml:
    verificar_quebra = True  # D001-16: lista vazia ou muito menor que o habitual é falha
    tipo = "html"
    Parametros = ParametrosHtml

    def coletar(self, fonte: FonteVigente, ctx: ContextoColeta) -> ResultadoColeta:
        p = ParametrosHtml.model_validate(fonte.parametros)
        resp = ctx.http.get(fonte.url)
        soup = normalizacao.limpar_html(BeautifulSoup(resp.conteudo, "lxml"))
        conteudo = soup.select_one(p.seletor_conteudo)
        if conteudo is None:
            if parece_desafio(resp.conteudo):
                raise falha_desafio(resp.url, resp.conteudo)
            raise FalhaColeta("seletor_ausente", f"seletor '{p.seletor_conteudo}' não encontrado em {fonte.url}")
        texto = normalizacao.normalizar(conteudo.get_text(" "), p.ruidos)
        if len(texto) < p.minimo_caracteres:
            raise FalhaColeta("conteudo_curto", f"conteúdo com {len(texto)} caracteres (mínimo {p.minimo_caracteres})")
        resultado = ResultadoColeta(
            hash_normalizado=normalizacao.hash_texto(texto),
            versao_normalizacao=normalizacao.versao(p.ruidos),
            url=resp.url,
            conteudo=Anexo(url=resp.url, conteudo=resp.conteudo, tipo_mime=resp.tipo_mime or "text/html"),
        )
        links = self._links(conteudo, resp.url, p)
        resultado.total_candidatos = len(links)
        anterior = ctx.anterior
        mudou = (
            resultado.hash_normalizado != anterior.hash_normalizado
            or resultado.versao_normalizacao != anterior.versao_normalizacao
        )
        if mudou:
            for url, titulo in links:
                if url in anterior.urls_conhecidas:
                    continue
                resultado.candidatos.append(self._candidato(fonte, ctx, p, url, titulo))
        resultado.revalidacoes = self._revalidar(ctx, p, {u for u, _ in links})
        return resultado

    # ---- links e candidatos -----------------------------------------------------------------

    def _links(self, conteudo, base: str, p: ParametrosHtml) -> list[tuple[str, str]]:
        filtro = re.compile(p.filtro_link, re.IGNORECASE) if p.filtro_link else None
        vistos: dict[str, str] = {}
        for a in conteudo.select(p.seletor_links):
            href = (a.get("href") or "").strip()
            if not href or href.startswith(("mailto:", "javascript:", "tel:")):
                continue
            url = urldefrag(urljoin(base, href)).url
            if urlsplit(url).scheme not in ("http", "https"):
                continue
            if filtro and not filtro.search(url):
                continue
            titulo = " ".join(a.get_text(" ").split()) or a.get("title") or PurePosixPath(urlsplit(url).path).name
            vistos.setdefault(url, titulo)
        return list(vistos.items())

    def _eh_anexo(self, url: str, p: ParametrosHtml) -> bool:
        return PurePosixPath(urlsplit(url).path.lower()).suffix in {e.lower() for e in p.extensoes_anexo}

    def _candidato(
        self, fonte: FonteVigente, ctx: ContextoColeta, p: ParametrosHtml, url: str, titulo: str
    ) -> Candidato:
        chave = chaves.aplicar_regra(p.regra_chave, titulo) if p.regra_chave else None
        if fonte.papel == "complementar":
            return Candidato(url=url, titulo=titulo, natureza="manchete", chave_referida=chaves.chave_ato(titulo))
        anexo = None
        if p.baixar_anexos:
            r = ctx.http.get(url)
            nome = PurePosixPath(urlsplit(url).path).name or None
            anexo = Anexo(
                url=url, conteudo=r.conteudo, tipo_mime=r.tipo_mime, nome_original=nome, metadados=_validadores(r)
            )
            if chave is None and p.regra_chave and not self._eh_anexo(url, p) and r.tipo_mime == "text/html":
                # página do ato: o título completo costuma estar no <h1>
                h1 = BeautifulSoup(r.conteudo, "lxml").find("h1")
                if h1 is not None:
                    chave = chaves.aplicar_regra(p.regra_chave, h1.get_text(" "))
        return Candidato(url=url, titulo=titulo, natureza="documento", chave_canonica=chave, anexo=anexo)

    # ---- revalidação ------------------------------------------------------------------------

    def _revalidar(self, ctx: ContextoColeta, p: ParametrosHtml, presentes: set[str]) -> list[RevalidacaoAnexo]:
        if not p.baixar_anexos or p.max_revalidacoes == 0:
            return []
        agora = ctx.relogio.agora()
        limite = timedelta(hours=p.revalidar_apos_h)
        pendentes = []
        for url, info in ctx.anterior.anexos_conhecidos.items():
            if url not in presentes:
                continue
            condicional = bool(info.get("etag") or info.get("last_modified"))
            verificado = info.get("verificado_em")
            if condicional or verificado is None or agora - verificado >= limite:
                pendentes.append((verificado or agora - timedelta(days=3650), url, info))
        pendentes.sort(key=lambda x: x[0])
        saida = []
        for _, url, info in pendentes[: p.max_revalidacoes]:
            cab = {}
            if info.get("etag"):
                cab["If-None-Match"] = info["etag"]
            if info.get("last_modified"):
                cab["If-Modified-Since"] = info["last_modified"]
            r = ctx.http.get(url, cabecalhos=cab or None, aceitar=(200, 304))
            val = _validadores(r)
            if r.status == 304:
                saida.append(RevalidacaoAnexo(url, None, val.get("etag"), val.get("last_modified")))
            else:
                nome = PurePosixPath(urlsplit(url).path).name or None
                saida.append(
                    RevalidacaoAnexo(
                        url,
                        Anexo(url=url, conteudo=r.conteudo, tipo_mime=r.tipo_mime, nome_original=nome, metadados=val),
                        val.get("etag"),
                        val.get("last_modified"),
                    )
                )
        return saida


def _validadores(r) -> dict[str, str]:
    val = {}
    if r.cabecalhos.get("etag"):
        val["etag"] = r.cabecalhos["etag"]
    if r.cabecalhos.get("last-modified"):
        val["last_modified"] = r.cabecalhos["last-modified"]
    return val
