"""Coletor `calculadora_versao`: detector de nova versão da base da Calculadora de Tributos (RF03, D001-04).

A base é o repositório oficial `ReceitaFederal/calculadora-rtc-regime-regular`; a versão é a **tag**
das releases, lida do feed Atom público. Cada tag é um item (`versao_calculadora`, chave
`calculadora-rtc:<tag>`); nova tag = item "Nova versão da base da Calculadora: X → Y". Na 1ª coleta
as tags existentes entram como linha de base. **Nada é calculado e nenhum valor é importado**: o
coletor só lê a URL configurada.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime

from painel.coleta import normalizacao, xmlseguro
from painel.coleta.contrato import Candidato, ContextoColeta, FalhaColeta, FonteVigente, ResultadoColeta
from painel.coleta.http import falha_desafio, parece_desafio
from painel.coleta.parametros import ParametrosCalculadora


def _data(valor: str) -> datetime | None:
    try:
        d = datetime.fromisoformat(valor.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=UTC)


def versoes_atom(conteudo: bytes, origem: str) -> list[tuple[str, str, datetime | None]]:
    """(tag, link, data) das entradas do feed de releases, da mais recente para a mais antiga."""
    try:
        raiz = xmlseguro.ler(conteudo, origem)
    except FalhaColeta:
        if parece_desafio(conteudo):
            raise falha_desafio(origem, conteudo) from None
        raise
    if xmlseguro.local(raiz.tag) != "feed":
        raise FalhaColeta("formato_invalido", f"{origem} não é um feed Atom")
    saida = []
    for e in xmlseguro.filhos(raiz, "entry"):
        link = next((lk.get("href") for lk in xmlseguro.filhos(e, "link") if lk.get("href")), "") or ""
        tag = link.rstrip("/").rsplit("/tag/", 1)[-1] if "/tag/" in link else xmlseguro.texto(e, "title")
        tag = tag.strip()
        if tag:
            saida.append((tag, link, _data(xmlseguro.texto(e, "updated"))))
    return saida  # ordem do feed (mais nova primeiro); `updated` muda quando editam uma release antiga


class ColetorCalculadora:
    tipo = "calculadora_versao"
    Parametros = ParametrosCalculadora

    def coletar(self, fonte: FonteVigente, ctx: ContextoColeta) -> ResultadoColeta:
        p = ParametrosCalculadora.model_validate(fonte.parametros)
        resp = ctx.http.get(fonte.url)
        if p.extrator == "atom_releases":
            versoes = versoes_atom(resp.conteudo, fonte.url)
        else:
            versoes = [(self._versao_unica(resp, p, fonte.url), fonte.url, None)]
        if len(versoes) < p.minimo_versoes:
            raise FalhaColeta("formato_invalido", f"nenhuma versão encontrada em {fonte.url}")
        tags = [v[0] for v in versoes]
        anterior = ctx.anterior.metadados.get("versao_atual")
        res = ResultadoColeta(
            hash_normalizado=normalizacao.hash_texto("\n".join(sorted(tags))),
            versao_normalizacao=normalizacao.versao([p.extrator]),
            url=resp.url,
            total_candidatos=len(tags),
            publicado_em=versoes[0][2],
            metadados={"versao_atual": tags[0], "versao_anterior": anterior},
        )
        if res.hash_normalizado == ctx.anterior.hash_normalizado:
            return res
        anterior_da_vez = anterior
        for tag, link, data in reversed(versoes):  # da mais antiga para a mais nova
            url = link or f"{fonte.url}#{tag}"
            if url in ctx.anterior.urls_conhecidas:
                anterior_da_vez = tag
                continue
            de = f"{anterior_da_vez} → " if anterior_da_vez and anterior_da_vez != tag else ""
            res.candidatos.append(
                Candidato(
                    url=url,
                    titulo=f"Nova versão da base da Calculadora: {de}{tag}",
                    natureza="versao_calculadora",
                    chave_canonica=f"calculadora-rtc:{tag}",
                    publicado_em=data,
                    metadados={"versao": tag, "versao_anterior": anterior_da_vez},
                )
            )
            anterior_da_vez = tag  # várias tags novas: cada uma aponta a sua anterior
        return res

    @staticmethod
    def _versao_unica(resp, p: ParametrosCalculadora, origem: str) -> str:
        if not p.caminho:
            raise FalhaColeta("formato_invalido", f"extrator {p.extrator} exige 'caminho'")
        if p.extrator == "json":
            try:
                valor = json.loads(resp.conteudo)
                for parte in p.caminho.split("."):
                    valor = valor[int(parte)] if isinstance(valor, list) else valor[parte]
            except (ValueError, KeyError, IndexError, TypeError):
                raise FalhaColeta("formato_invalido", f"versão não encontrada em {origem} ({p.caminho})") from None
            return str(valor).strip()
        m = re.search(p.caminho, resp.conteudo.decode("utf-8", errors="replace"))
        if not m or not m.groups():
            raise FalhaColeta("formato_invalido", f"versão não encontrada em {origem} (regex)")
        return m.group(1).strip()
