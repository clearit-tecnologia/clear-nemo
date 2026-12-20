"""Coletor `planalto_capitulos`: texto compilado da LC 214/2025, comparado por capítulo (spec 001 §6.6).

Segmenta o texto por capítulo (o caminho LIVRO > TÍTULO > CAPÍTULO identifica cada um, porque a
numeração dos capítulos recomeça em cada título) e calcula o hash normalizado de cada capítulo.
A comparação com a versão anterior e a criação dos itens `alteracao_capitulo` ficam na persistência.
O capítulo cujo título casa com `capitulo_trilha_zfm` (ZFM e Áreas de Livre Comércio) vai para a
trilha `zona_franca`.
"""

from __future__ import annotations

import re

from painel.coleta import normalizacao
from painel.coleta.contrato import (
    Anexo,
    CapituloColetado,
    ContextoColeta,
    FalhaColeta,
    FonteVigente,
    ResultadoColeta,
)
from painel.coleta.http import falha_desafio, parece_desafio
from painel.coleta.parametros import ParametrosPlanalto


def segmentar(texto: str, p: ParametrosPlanalto) -> list[CapituloColetado]:
    cap = re.compile(p.padrao_capitulo, re.IGNORECASE)
    niveis = [re.compile(x, re.IGNORECASE) for x in p.padroes_hierarquia]
    zfm = re.compile(p.capitulo_trilha_zfm, re.IGNORECASE)
    linhas = [" ".join(linha.split()) for linha in texto.splitlines()]
    linhas = [linha for linha in linhas if linha]
    contexto: list[str] = ["" for _ in niveis]
    capitulos: list[tuple[str, str, list[str]]] = []
    atual: tuple[str, str, list[str]] | None = None
    i = 0
    while i < len(linhas):
        linha = linhas[i]
        nivel = next((n for n, rx in enumerate(niveis) if rx.match(linha)), None)
        if nivel is not None:
            contexto[nivel] = niveis[nivel].match(linha).group(0).strip().upper()
            for k in range(nivel + 1, len(contexto)):
                contexto[k] = ""
            if atual is not None:
                capitulos.append(atual)
                atual = None
            i += 1
            continue
        m = cap.match(linha)
        if m:
            if atual is not None:
                capitulos.append(atual)
            rotulo = " > ".join([c for c in contexto if c] + [m.group(0).strip().upper()])
            resto = linha[m.end() :].strip(" -–—")
            if not resto and i + 1 < len(linhas):
                i += 1
                resto = linhas[i]
            atual = (rotulo, resto, [linha, resto])
        elif atual is not None:
            atual[2].append(linha)
        i += 1
    if atual is not None:
        capitulos.append(atual)

    vistos: dict[str, int] = {}
    saida = []
    for ordem, (rotulo, titulo, corpo) in enumerate(capitulos, start=1):
        vistos[rotulo] = vistos.get(rotulo, 0) + 1
        if vistos[rotulo] > 1:
            rotulo = f"{rotulo} ({vistos[rotulo]})"
        texto_cap = "\n".join(corpo)
        saida.append(
            CapituloColetado(
                ordem=ordem,
                rotulo=rotulo,
                titulo=titulo,
                hash_normalizado=normalizacao.hash_texto(normalizacao.normalizar(texto_cap)),
                texto=texto_cap,
                trilha="zona_franca" if zfm.search(titulo) else "geral",
            )
        )
    return saida


class ColetorPlanalto:
    verificar_quebra = True  # D001-16: lista vazia ou muito menor que o habitual é falha
    tipo = "planalto_capitulos"
    Parametros = ParametrosPlanalto

    def coletar(self, fonte: FonteVigente, ctx: ContextoColeta) -> ResultadoColeta:
        p = ParametrosPlanalto.model_validate(fonte.parametros)
        resp = ctx.http.get(fonte.url)
        soup = normalizacao.limpar_html(normalizacao.html_para_soup(resp.conteudo, resp.cabecalhos.get("content-type")))
        alvo = soup.select_one(p.seletor_conteudo)
        if alvo is None:
            if parece_desafio(resp.conteudo):
                raise falha_desafio(resp.url, resp.conteudo)
            raise FalhaColeta("seletor_ausente", f"seletor '{p.seletor_conteudo}' não encontrado em {fonte.url}")
        for tachado in alvo.find_all(["strike", "s", "del"]):
            tachado.decompose()  # texto revogado (tachado) não faz parte do texto compilado vigente
        texto = alvo.get_text("\n")
        if len(normalizacao.normalizar(texto)) < p.minimo_caracteres:
            raise FalhaColeta("conteudo_curto", f"texto compilado com menos de {p.minimo_caracteres} caracteres")
        capitulos = segmentar(texto, p)
        if len(capitulos) < p.minimo_capitulos:
            raise FalhaColeta(
                "formato_invalido", f"{len(capitulos)} capítulo(s) encontrado(s); mínimo {p.minimo_capitulos}"
            )
        assinatura = "\n".join(f"{c.rotulo}\t{c.hash_normalizado}" for c in capitulos)
        return ResultadoColeta(
            hash_normalizado=normalizacao.hash_texto(assinatura),
            versao_normalizacao=normalizacao.versao([p.padrao_capitulo, *p.padroes_hierarquia]),
            url=resp.url,
            capitulos_documento=(
                Anexo(url=resp.url, conteudo=resp.conteudo, tipo_mime=resp.tipo_mime or "text/html"),
                capitulos,
            ),
            total_candidatos=len(capitulos),
            metadados={"chave_documento": p.chave_documento},
        )
