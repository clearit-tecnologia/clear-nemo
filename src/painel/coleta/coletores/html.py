"""Coletor `html`: páginas de listagem dos portais oficiais (spec 001 §6.1, §6.5).

- Seletor de conteúdo obrigatório: ausente = falha `seletor_ausente` (nunca cai no `<body>`).
- Conteúdo normalizado abaixo do mínimo = falha `conteudo_curto`.
- Links só do mesmo site da fonte (host da fonte ou `dominios_permitidos`); os de outros domínios
  (ex.: "compartilhar no Facebook") são ignorados antes de qualquer requisição. robots.txt de terceiro
  que proíba um link descarta só o link, sem suspender a fonte.
- Página mudou: links novos (filtrados) viram candidatos; fonte oficial arquiva o anexo (PDF/XML)
  ou, sem anexo, a própria página do link.
- Links que não são documento ficam de fora (D001, homologação de 20/12/2026): o link para a própria página
  (botão "Copiar para área de transferência" do gov.br), os que estão em `ignorar_links_em` (compartilhamento,
  tags, paginação) e as URLs de `excluir_link` (busca/tags do Plone). A contagem da quebra silenciosa
  (`total_candidatos`) continua sobre todos os links do mesmo site, para não quebrar o histórico.
- Título do candidato: texto do link; rótulo genérico (botão de copiar/compartilhar/imprimir, "Saiba mais",
  só número) cai no `title` do link e, se for página HTML baixada, no `<h1 class="documentFirstHeading">`/`<h1>`
  ou no `<title>` dela; por fim, no nome do arquivo da URL.
- Anexos já conhecidos são reconsultados (GET condicional quando o servidor oferece ETag ou
  Last-Modified; senão, uma vez por dia), no máximo `max_revalidacoes` por execução.
"""

from __future__ import annotations

import logging
import re
from datetime import timedelta
from pathlib import PurePosixPath
from urllib.parse import urldefrag, urljoin, urlsplit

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

log = logging.getLogger(__name__)

# Rótulos que não identificam o documento: botões de copiar/compartilhar/imprimir, chamadas genéricas, atalhos.
_ROTULO_GENERICO = re.compile(
    r"^(?:link para )?(?:copiar\b|compartilh|imprimir\b|enviar por e-?mail\b|voltar\b|ir para\b|pular para\b"
    r"|filtrar\b|clique aqui\b|acesse aqui\b|leia mais\b|saiba mais\b|veja mais\b|ver mais\b|confira\b)"
    r"|^(?:download|baixar|baixe aqui|abrir|acessar|aqui|link|pdf|arquivo|anexo)$",
    re.IGNORECASE,
)
# Sufixo do <title> do gov.br: "Decretos — Superintendência da Zona Franca de Manaus - Suframa"
_SUFIXO_TITULO = re.compile(r"\s+[—–|]\s+.*$")

_TIPOS_ANEXO = ("application/pdf", "application/xml", "text/xml", "application/zip", "application/octet-stream")


class ColetorHtml:
    verificar_quebra = True  # D001-16: lista vazia ou muito menor que o habitual é falha
    tipo = "html"
    Parametros = ParametrosHtml

    def coletar(self, fonte: FonteVigente, ctx: ContextoColeta) -> ResultadoColeta:
        p = ParametrosHtml.model_validate(fonte.parametros)
        resp = ctx.http.get(fonte.url)
        soup = normalizacao.limpar_html(normalizacao.html_para_soup(resp.conteudo, resp.cabecalhos.get("content-type")))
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
        proprios = {h for h in (urlsplit(fonte.url).hostname, urlsplit(resp.url).hostname) if h}
        links, total = self._links(conteudo, resp.url, fonte.url, p, proprios)
        resultado.total_candidatos = total
        anterior = ctx.anterior
        mudou = (
            resultado.hash_normalizado != anterior.hash_normalizado
            or resultado.versao_normalizacao != anterior.versao_normalizacao
        )
        if mudou:
            for url, titulo in links:
                if url in anterior.urls_conhecidas:
                    continue
                candidato = self._candidato(fonte, ctx, p, url, titulo, proprios)
                if candidato is not None:
                    resultado.candidatos.append(candidato)
        resultado.revalidacoes = self._revalidar(ctx, p, {u for u, _ in links}, proprios)
        return resultado

    # ---- links e candidatos -----------------------------------------------------------------

    def _links(
        self, conteudo, base: str, url_fonte: str, p: ParametrosHtml, proprios: set[str]
    ) -> tuple[list[tuple[str, str | None]], int]:
        """(url, rótulo ou None se genérico) dos links que podem ser documento, e o total de links do mesmo site
        (antes de tirar os que não são documento: base da quebra silenciosa, D001-16)."""
        filtro = re.compile(p.filtro_link, re.IGNORECASE) if p.filtro_link else None
        excluir = re.compile(p.excluir_link, re.IGNORECASE) if p.excluir_link else None
        ignorados = set(map(id, conteudo.select(p.ignorar_links_em))) if p.ignorar_links_em else set()
        propria = {_sem_barra(base), _sem_barra(url_fonte)}
        vistos: dict[str, str | None] = {}
        total: set[str] = set()
        for a in conteudo.select(p.seletor_links):
            href = (a.get("href") or "").strip()
            if not href or href.startswith(("mailto:", "javascript:", "tel:")):
                continue
            url = urldefrag(urljoin(base, href)).url
            if urlsplit(url).scheme not in ("http", "https"):
                continue
            if not _mesmo_site(url, proprios, p):
                continue
            if filtro and not filtro.search(url):
                continue
            total.add(url)
            if (
                _sem_barra(url) in propria
                or (excluir and excluir.search(url))
                or (ignorados and any(id(el) in ignorados for el in (a, *a.parents)))
            ):
                continue
            rotulo = _rotulo(" ".join(a.get_text(" ").split())) or _rotulo(" ".join((a.get("title") or "").split()))
            if vistos.get(url) is None:
                vistos[url] = rotulo
        return list(vistos.items()), len(total)

    def _eh_anexo(self, url: str, p: ParametrosHtml) -> bool:
        return PurePosixPath(urlsplit(url).path.lower()).suffix in {e.lower() for e in p.extensoes_anexo}

    def _candidato(
        self,
        fonte: FonteVigente,
        ctx: ContextoColeta,
        p: ParametrosHtml,
        url: str,
        rotulo: str | None,
        proprios: set[str],
    ) -> Candidato | None:
        titulo = rotulo or _nome_na_url(url)
        chave = chaves.aplicar_regra(p.regra_chave, rotulo) if p.regra_chave and rotulo else None
        if fonte.papel == "complementar":
            return Candidato(url=url, titulo=titulo, natureza="manchete", chave_referida=chaves.chave_ato(titulo))
        anexo = None
        if p.baixar_anexos:
            r = _get_link(ctx, url, proprios)
            if r is None:
                return None
            nome = PurePosixPath(urlsplit(url).path).name or None
            anexo = Anexo(
                url=url, conteudo=r.conteudo, tipo_mime=r.tipo_mime, nome_original=nome, metadados=_validadores(r)
            )
            if (
                not self._eh_anexo(url, p)
                and r.tipo_mime == "text/html"
                and (rotulo is None or (chave is None and p.regra_chave))
            ):
                # página do ato: o título completo costuma estar no <h1>
                soup = normalizacao.html_para_soup(r.conteudo, r.cabecalhos.get("content-type"))
                h1 = _h1(soup)
                if rotulo is None:
                    titulo = h1 or _titulo_html(soup) or titulo
                if chave is None and p.regra_chave and h1:
                    chave = chaves.aplicar_regra(p.regra_chave, h1)
        return Candidato(url=url, titulo=titulo, natureza="documento", chave_canonica=chave, anexo=anexo)

    # ---- revalidação ------------------------------------------------------------------------

    def _revalidar(
        self, ctx: ContextoColeta, p: ParametrosHtml, presentes: set[str], proprios: set[str]
    ) -> list[RevalidacaoAnexo]:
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
            r = _get_link(ctx, url, proprios, cabecalhos=cab or None, aceitar=(200, 304))
            if r is None:
                continue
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


def _rotulo(texto: str) -> str | None:
    """O texto, se identifica o documento; None se vazio, só número/pontuação ou rótulo genérico."""
    if not texto or not any(c.isalpha() for c in texto) or _ROTULO_GENERICO.search(texto):
        return None
    return texto


def _h1(soup) -> str | None:
    """Título do ato na página: `h1.documentFirstHeading` (Plone do gov.br) ou o primeiro `<h1>` com texto útil."""
    for h1 in (*soup.select("h1.documentFirstHeading"), *soup.find_all("h1")):
        if texto := _rotulo(" ".join(h1.get_text(" ").split())):
            return texto
    return None


def _titulo_html(soup) -> str | None:
    if soup.title is None:
        return None
    return _rotulo(_SUFIXO_TITULO.sub("", " ".join(soup.title.get_text(" ").split())))


def _nome_na_url(url: str) -> str:
    caminho = urlsplit(url).path.rstrip("/")
    return PurePosixPath(caminho).name or url


def _sem_barra(url: str) -> str:
    return urldefrag(url).url.rstrip("/")


def _mesmo_site(url: str, proprios: set[str], p: ParametrosHtml) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    if not host:
        return False
    if host in proprios:
        return True
    return any(host == d or host.endswith("." + d) for d in p.dominios_permitidos)


def _get_link(ctx: ContextoColeta, url: str, proprios: set[str], **kwargs):
    """GET de um link da página. robots.txt de terceiro (ex.: redirecionamento ou host em `dominios_permitidos`)
    que proíba o link só o descarta (None); o robots.txt do próprio host da fonte continua suspendendo-a."""
    try:
        return ctx.http.get(url, **kwargs)
    except FalhaColeta as falha:
        if falha.tipo != "robots" or (falha.dominio or "").lower() in proprios:
            raise
        log.debug("link descartado: robots.txt de terceiro proíbe", extra={"dominio": falha.dominio, "url": url})
        return None


def _validadores(r) -> dict[str, str]:
    val = {}
    if r.cabecalhos.get("etag"):
        val["etag"] = r.cabecalhos["etag"]
    if r.cabecalhos.get("last-modified"):
        val["last_modified"] = r.cabecalhos["last-modified"]
    return val
