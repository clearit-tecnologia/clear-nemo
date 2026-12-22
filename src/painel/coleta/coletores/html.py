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
- `incluir_link` (lista de permissão, regex sobre a URL absoluta) restringe os candidatos ao padrão de URL do
  documento (ex.: `/noticias/<número>` na Sefaz-AM), sem mudar a contagem da quebra silenciosa.
- Data de publicação (`publicado_em`): 1) na lista, pelo `seletor_data` dentro do item do link (o ancestral mais
  próximo com exatamente uma data e sem link de outro documento; ambíguo = sem data); 2) senão, na página HTML do
  ato baixada: metadados `article:published_time`/`datePublished`, `.documentPublished` ou "Publicado em
  dd/mm/aaaa hhhmm" do Plone.
  Datas sem fuso valem no `fuso_data` da fonte (padrão America/Manaus); só data = meia-noite nesse fuso. A captura
  recebe a data mais recente da lista (como no coletor `rss`).
- Item explícito (`seletor_item`, ex.: `.panel` do CGIBS): data e título valem por item. `seletor_titulo` vira o
  título e a base da `regra_chave` do 1º documento do item; os demais documentos do item (anexos do ato) ficam
  "título — texto do link", sem chave de ato. `ignorar_no_rotulo` tira do rótulo textos como "(.pdf 481,30 KBytes)".
- Título e chave por modelo (`modelo_titulo`, `modelo_chave`; listas de legislação da Suframa, 22/12/2026): o link
  só diz o número ("12.955") e aponta para o Planalto/DOU; o tipo vem de regras declaradas (`tipos_ato`, regex na URL
  do link ou no texto do item), o ano de `ano_na_url` ou da data do item, a descrição de `seletor_titulo`. Ex.:
  "Decreto nº 12.955 — Regulamenta a CBS ...", chave `decreto:12955/2026`. Tipo desconhecido = sem tipo inventado e
  sem chave.
- `nao_baixar_link`: candidato só com título/data/chave da lista, sem requisição (visualizador do DOU em in.gov.br,
  domínio que bloqueia robôs; documento já monitorado por outra fonte, como a LC 214).
- Anexos já conhecidos são reconsultados (GET condicional quando o servidor oferece ETag ou
  Last-Modified; senão, uma vez por dia), no máximo `max_revalidacoes` por execução.
"""

from __future__ import annotations

import logging
import re
import string
from datetime import datetime, timedelta
from pathlib import PurePosixPath
from typing import NamedTuple
from urllib.parse import urldefrag, urljoin, urlsplit
from zoneinfo import ZoneInfo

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

# "17/12/2026", "26/06/2020 16h16", "26/06/2020 às 16:16"
_DATA_BR = re.compile(
    r"\b(\d{1,2})/(\d{1,2})/(\d{4})(?:\s*(?:,|-|às|as)?\s*(\d{1,2})\s*(?:h|:)\s*(\d{2})?)?", re.IGNORECASE
)
_DATA_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?$")
_PUBLICADO_EM = re.compile(r"publicad[oa] em\s*:?\s*", re.IGNORECASE)
# Data de publicação na página do ato (ordem de preferência): metadados e o "Publicado em" do Plone do gov.br.
_META_DATA = (
    'meta[property="article:published_time"]',
    'meta[itemprop="datePublished"]',
    'meta[name="DC.date.issued"]',
    'meta[name="dcterms.issued"]',
)
_ELEMENTOS_DATA = (".documentPublished", ".documentByLine")

_TIPOS_ANEXO = ("application/pdf", "application/xml", "text/xml", "application/zip", "application/octet-stream")


class _Link(NamedTuple):
    url: str
    rotulo: str | None  # None = rótulo genérico (cai no <h1>/<title> da página ou no nome do arquivo)
    data: datetime | None = None
    gera_chave: bool = True  # False: documento secundário do item (anexo do ato), sem chave de ato
    texto_chave: str | None = None  # `modelo_chave` preenchido: única base da `regra_chave` vinda da lista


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
        resultado.publicado_em = max((lk.data for lk in links if lk.data), default=None)
        if mudou:
            for link in links:
                if link.url in anterior.urls_conhecidas:
                    continue
                candidato = self._candidato(fonte, ctx, p, link, proprios)
                if candidato is not None:
                    resultado.candidatos.append(candidato)
        resultado.revalidacoes = self._revalidar(ctx, p, {lk.url for lk in links}, proprios)
        return resultado

    # ---- links e candidatos -----------------------------------------------------------------

    def _links(
        self, conteudo, base: str, url_fonte: str, p: ParametrosHtml, proprios: set[str]
    ) -> tuple[list[_Link], int]:
        """Links que podem ser documento (rótulo, data na lista, se o rótulo gera chave) e o total de links do mesmo
        site (antes de tirar os que não são documento: base da quebra silenciosa, D001-16)."""
        filtro = re.compile(p.filtro_link, re.IGNORECASE) if p.filtro_link else None
        excluir = re.compile(p.excluir_link, re.IGNORECASE) if p.excluir_link else None
        incluir = re.compile(p.incluir_link, re.IGNORECASE) if p.incluir_link else None
        fuso = ZoneInfo(p.fuso_data)
        ignorados = set(map(id, conteudo.select(p.ignorar_links_em))) if p.ignorar_links_em else set()
        itens = set(map(id, conteudo.select(p.seletor_item))) if p.seletor_item else set()
        item_de: dict[str, object] = {}  # URL → item da lista (seletor_item) do seu primeiro <a>
        propria = {_sem_barra(base), _sem_barra(url_fonte)}
        vistos: dict[str, str | None] = {}
        textos: dict[str, str] = {}  # URL → texto do 1º <a> (campo {texto}/{numero} dos modelos)
        ancoras: dict[int, str] = {}  # id(<a>) → URL, só dos links que podem ser documento
        por_url: dict[str, list] = {}  # URL → seus <a> (título e imagem do mesmo item, p.ex.)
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
                or (incluir and not incluir.search(url))
                or (ignorados and any(id(el) in ignorados for el in (a, *a.parents)))
            ):
                continue
            rotulo = _rotulo(_texto(a, p.ignorar_no_rotulo)) or _rotulo(" ".join((a.get("title") or "").split()))
            if vistos.get(url) is None:
                vistos[url] = rotulo
            textos.setdefault(url, _texto(a, p.ignorar_no_rotulo))
            ancoras[id(a)] = url
            por_url.setdefault(url, []).append(a)
            if itens and url not in item_de:
                item = next((el for el in a.parents if id(el) in itens), None)
                if item is not None:
                    item_de[url] = item
        datas: dict[str, datetime | None] = {}
        if p.seletor_data:
            for url, elementos in por_url.items():
                if url in item_de:  # item explícito: a data dele vale para todos os seus documentos
                    datas[url] = next(
                        (d for el in item_de[url].select(p.seletor_data) if (d := _data_do_elemento(el, fuso))), None
                    )
                    continue
                datas[url] = next(
                    (d for a in elementos if (d := _data_no_item(a, url, conteudo, p.seletor_data, fuso, ancoras))),
                    None,
                )
        # Título por item (seletor_titulo): o 1º documento do item é o ato (título e chave do item); os demais (ex.:
        # ZIP das notas técnicas no mesmo painel) levam "título do item — texto do link" e não geram chave de ato.
        principal: dict[int, str] = {}
        modelos = bool(p.modelo_titulo or p.modelo_chave)
        regras_tipo = [(r.tipo, _regex(r.url), _regex(r.texto)) for r in p.tipos_ato]
        ano_url = _regex(p.ano_na_url)
        links = []
        for url, rotulo in vistos.items():
            item = item_de.get(url)
            titulo_item = None
            if item is not None and p.seletor_titulo:
                el = item.select_one(p.seletor_titulo)
                titulo_item = _rotulo(_texto(el, p.ignorar_no_rotulo)) if el is not None else None
            montado = texto_chave = None
            if modelos:
                texto_tipo = _texto(item, p.ignorar_no_rotulo) if item is not None else textos.get(url, "")
                campos = _campos(
                    url, textos.get(url, ""), texto_tipo, titulo_item, datas.get(url), regras_tipo, ano_url, fuso
                )
                montado = _preencher(p.modelo_titulo, campos)
                texto_chave = _preencher(p.modelo_chave, campos)
            if titulo_item is None:
                links.append(_Link(url, montado or rotulo, datas.get(url), texto_chave=texto_chave))
            elif principal.setdefault(id(item), url) == url:
                links.append(_Link(url, montado or titulo_item, datas.get(url), texto_chave=texto_chave))
            else:
                complemento = rotulo or _nome_na_url(url)
                links.append(_Link(url, f"{titulo_item} — {complemento}", datas.get(url), gera_chave=False))
        return links, len(total)

    def _eh_anexo(self, url: str, p: ParametrosHtml) -> bool:
        return PurePosixPath(urlsplit(url).path.lower()).suffix in {e.lower() for e in p.extensoes_anexo}

    def _candidato(
        self,
        fonte: FonteVigente,
        ctx: ContextoColeta,
        p: ParametrosHtml,
        link: _Link,
        proprios: set[str],
    ) -> Candidato | None:
        url, rotulo, data = link.url, link.rotulo, link.data
        titulo = rotulo or _nome_na_url(url)
        regra = p.regra_chave if link.gera_chave else None
        base_chave = link.texto_chave if p.modelo_chave else rotulo  # com modelo, nunca a descrição (cita outros atos)
        chave = chaves.aplicar_regra(regra, base_chave) if regra and base_chave else None
        if fonte.papel == "complementar":
            return Candidato(
                url=url, titulo=titulo, natureza="manchete", chave_referida=chaves.chave_ato(titulo), publicado_em=data
            )
        anexo = None
        if p.baixar_anexos and not (p.nao_baixar_link and re.search(p.nao_baixar_link, url, re.IGNORECASE)):
            r = _get_link(ctx, url, proprios)
            if r is None:
                return None
        else:
            r = None
        if r is LINK_QUEBRADO:
            r = None
        if r is not None:
            nome = PurePosixPath(urlsplit(url).path).name or None
            anexo = Anexo(
                url=url, conteudo=r.conteudo, tipo_mime=r.tipo_mime, nome_original=nome, metadados=_validadores(r)
            )
            if (
                not self._eh_anexo(url, p)
                and r.tipo_mime == "text/html"
                and (rotulo is None or (chave is None and regra) or data is None)
            ):
                # página do ato: o título completo costuma estar no <h1>; a data, no "Publicado em" ou nos metadados
                soup = normalizacao.html_para_soup(r.conteudo, r.cabecalhos.get("content-type"))
                h1 = _h1(soup)
                if rotulo is None:
                    titulo = h1 or _titulo_html(soup) or titulo
                if chave is None and regra and h1:
                    chave = chaves.aplicar_regra(regra, h1)
                if data is None:
                    data = _data_na_pagina(soup, ZoneInfo(p.fuso_data))
        return Candidato(
            url=url, titulo=titulo, natureza="documento", chave_canonica=chave, anexo=anexo, publicado_em=data
        )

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
            if r is None or r is LINK_QUEBRADO:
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


def _regex(padrao: str | None) -> re.Pattern[str] | None:
    return re.compile(padrao, re.IGNORECASE) if padrao else None


_NUMERO_LINK = re.compile(r"\d{1,3}(?:\.\d{3})+|\d+")


def _campos(
    url: str,
    texto: str,
    texto_tipo: str,
    titulo: str | None,
    data: datetime | None,
    regras_tipo: list[tuple[str, re.Pattern[str] | None, re.Pattern[str] | None]],
    ano_url: re.Pattern[str] | None,
    fuso: ZoneInfo,
) -> dict[str, str | None]:
    """Campos dos modelos de título/chave de um link (ver `ParametrosHtml.modelo_titulo`); ausente = None.
    A regra de tipo por texto casa com `texto_tipo`: o texto do item inteiro (ex.: a linha "LC 227 14/01/2026 ...",
    em que o "LC" fica fora do link) ou, sem item, o do link."""
    tipo = next(
        (
            t
            for t, re_url, re_texto in regras_tipo
            if (re_url and re_url.search(url)) or (re_texto and re_texto.search(texto_tipo))
        ),
        None,
    )
    numero = m.group(0) if (m := _NUMERO_LINK.search(texto)) else None
    ano = None
    if ano_url and (m := ano_url.search(url)):
        ano = next((g for g in m.groups() if g), None)
    if ano is None and data is not None:
        ano = str(data.astimezone(fuso).year)
    return {"tipo": tipo, "numero": numero, "texto": texto or None, "titulo": titulo, "ano": ano}


def _preencher(modelos: list[str], campos: dict[str, str | None]) -> str | None:
    """O 1º modelo com todos os campos preenchidos; None se nenhum (não se inventa tipo, número nem ano)."""
    for modelo in modelos:
        nomes = [c for _, c, _, _ in string.Formatter().parse(modelo) if c]
        if all(campos.get(n) for n in nomes):
            return " ".join(modelo.format(**campos).split())
    return None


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


def ler_data(texto: str | None, fuso: ZoneInfo) -> datetime | None:
    """Data de publicação em `texto`: ISO 8601 (com ou sem fuso) ou dd/mm/aaaa [hh:mm | hhhmm]; sem fuso = `fuso`;
    só data = meia-noite em `fuso`. None se não houver data válida."""
    texto = " ".join((texto or "").split())
    if not texto:
        return None
    try:
        if _DATA_ISO.match(texto):
            d = datetime.fromisoformat(texto.replace("Z", "+00:00"))
            return d if d.tzinfo else d.replace(tzinfo=fuso)
        m = _DATA_BR.search(texto)
        if m is None:
            return None
        dia, mes, ano, hora, minuto = m.groups()
        return datetime(int(ano), int(mes), int(dia), int(hora or 0), int(minuto or 0), tzinfo=fuso)
    except ValueError:  # 31/02, 25h etc.
        return None


def _texto(el, ignorar: str | None) -> str:
    """Texto do elemento, sem o de descendentes que casam com `ignorar` (ex.: "<small>(.pdf 481,30 KBytes)</small>"),
    e sem alterar a árvore."""
    if not ignorar:
        return " ".join(el.get_text(" ").split())
    fora = set(map(id, el.select(ignorar)))
    partes = [t for t in el.find_all(string=True) if not any(id(pai) in fora for pai in t.parents)]
    return " ".join(" ".join(partes).split())


def _data_do_elemento(el, fuso: ZoneInfo) -> datetime | None:
    for valor in (el.get("datetime"), el.get("content"), el.get("title")):
        if d := ler_data(valor, fuso):
            return d
    texto = " ".join(el.get_text(" ").split())
    if m := _PUBLICADO_EM.search(texto):  # "Publicado em 26/06/2020 16h16 Atualizado em ..."
        texto = texto[m.end() :]
    return ler_data(texto, fuso)


def _data_no_item(a, url: str, conteudo, seletor: str, fuso: ZoneInfo, ancoras: dict[int, str]) -> datetime | None:
    """Data do item da lista que contém o link `a` (para `url`): sobe pelos ancestrais (sem passar de `conteudo`) até
    o primeiro com algum elemento de `seletor`. Sem data se, antes disso, o ancestral já engloba o link de outro
    documento (item sem data não herda a do vizinho) ou se houver mais de uma data (chegou à lista inteira)."""
    for el in (a, *a.parents):
        if el is not a and any(ancoras.get(id(x), url) != url for x in el.find_all("a", href=True)):
            return None
        achados = el.select(seletor)
        if achados:
            return _data_do_elemento(achados[0], fuso) if len(achados) == 1 else None
        if el is conteudo:
            break
    return None


def _data_na_pagina(soup, fuso: ZoneInfo) -> datetime | None:
    """Data de publicação na página do ato: metadados (`article:published_time` etc.) e, no Plone do gov.br,
    `.documentPublished` / "Publicado em" de `.documentByLine`."""
    for seletor in _META_DATA:
        for el in soup.select(seletor):
            if d := ler_data(el.get("content"), fuso):
                return d
    for seletor in _ELEMENTOS_DATA:
        for el in soup.select(seletor):
            if seletor == ".documentByLine" and not _PUBLICADO_EM.search(el.get_text(" ")):
                continue  # só "Atualizado em": não é a publicação
            if d := _data_do_elemento(el, fuso):
                return d
    return None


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


LINK_QUEBRADO = object()  # sentinela: 404/410 em site de terceiro


def _get_link(ctx: ContextoColeta, url: str, proprios: set[str], **kwargs):
    """GET de um link da página. robots.txt de terceiro (ex.: redirecionamento ou host em `dominios_permitidos`)
    que proíba o link só o descarta (None); o robots.txt do próprio host da fonte continua suspendendo-a."""
    try:
        return ctx.http.get(url, **kwargs)
    except FalhaColeta as falha:
        terceiro = (falha.dominio or urlsplit(url).hostname or "").lower() not in proprios
        if falha.tipo == "http" and falha.status in (404, 410) and terceiro:
            # 22/12/2026: a lista da Suframa aponta para página do Planalto que não existe mais (HTTP 404). Link
            # quebrado em site de terceiro não derruba a fonte: o item fica com o que a lista diz, sem documento.
            log.warning("link de terceiro inexistente; item sem documento", extra={"status": falha.status, "url": url})
            return LINK_QUEBRADO
        if falha.tipo != "robots" or not terceiro:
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
