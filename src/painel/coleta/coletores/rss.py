"""Coletor `rss` (fontes complementares; spec 001 §6.1, Princípio 1).

Guarda **só** título, link e data. Não arquiva o feed bruto. Hash sobre a lista ordenada de
(título, link). Feed vazio quando o histórico tinha itens = falha `feed_vazio`.
"""

from __future__ import annotations

from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

from painel.coleta import chaves, normalizacao, xmlseguro
from painel.coleta.contrato import Candidato, ContextoColeta, FalhaColeta, FonteVigente, ResultadoColeta
from painel.coleta.http import falha_desafio, parece_desafio
from painel.coleta.parametros import ParametrosRss


def _data(valor: str) -> datetime | None:
    valor = valor.strip()
    if not valor:
        return None
    try:
        d = parsedate_to_datetime(valor)
    except (TypeError, ValueError):
        try:
            d = datetime.fromisoformat(valor.replace("Z", "+00:00"))
        except ValueError:
            return None
    return d if d.tzinfo else d.replace(tzinfo=UTC)


class ColetorRss:
    verificar_quebra = True  # D001-16: lista vazia ou muito menor que o habitual é falha
    tipo = "rss"
    Parametros = ParametrosRss

    def coletar(self, fonte: FonteVigente, ctx: ContextoColeta) -> ResultadoColeta:
        p = ParametrosRss.model_validate(fonte.parametros)
        resp = ctx.http.get(fonte.url)
        try:
            raiz = xmlseguro.ler(resp.conteudo, fonte.url)
        except FalhaColeta:
            if parece_desafio(resp.conteudo):
                raise falha_desafio(resp.url, resp.conteudo) from None
            raise
        itens: list[tuple[str, str, datetime | None]] = []
        if xmlseguro.local(raiz.tag) == "feed":  # Atom
            for e in xmlseguro.filhos(raiz, "entry"):
                link = next(
                    (
                        lk.get("href")
                        for lk in xmlseguro.filhos(e, "link")
                        if lk.get("rel", "alternate") == "alternate" and lk.get("href")
                    ),
                    None,
                )
                data = _data(xmlseguro.texto(e, "published") or xmlseguro.texto(e, "updated"))
                itens.append((xmlseguro.texto(e, "title"), (link or "").strip(), data))
        elif xmlseguro.local(raiz.tag) == "rss":
            canais = xmlseguro.filhos(raiz, "channel")
            if not canais:
                raise FalhaColeta("formato_invalido", f"RSS sem <channel> em {fonte.url}")
            for i in xmlseguro.filhos(canais[0], "item"):
                itens.append(
                    (xmlseguro.texto(i, "title"), xmlseguro.texto(i, "link"), _data(xmlseguro.texto(i, "pubDate")))
                )
        else:
            raise FalhaColeta("formato_invalido", f"documento em {fonte.url} não é RSS nem Atom")

        itens = [(t, lk, d) for t, lk, d in itens if t and lk.startswith(("http://", "https://"))]
        if not itens:
            historico = ctx.anterior.itens_historico[: p.minimo_itens_historico]
            if historico and all(n > 0 for n in historico):
                raise FalhaColeta("feed_vazio", f"feed sem itens em {fonte.url}; as últimas capturas tinham itens")
        assinatura = "\n".join(sorted(f"{t}\t{lk}" for t, lk, _ in itens))
        res = ResultadoColeta(
            hash_normalizado=normalizacao.hash_texto(normalizacao.normalizar(assinatura) if itens else ""),
            versao_normalizacao=normalizacao.versao([]),
            url=resp.url,
            total_candidatos=len(itens),
            publicado_em=max((d for _, _, d in itens if d), default=None),
        )
        for titulo, link, data in itens:
            if link in ctx.anterior.urls_conhecidas:
                continue
            res.candidatos.append(
                Candidato(
                    url=link,
                    titulo=titulo,
                    natureza="manchete",
                    publicado_em=data,
                    chave_referida=chaves.chave_ato(titulo) if p.regra_chave_referida else None,
                )
            )
        return res
