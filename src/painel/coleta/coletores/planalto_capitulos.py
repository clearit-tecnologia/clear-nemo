"""Coletor `planalto_capitulos`: texto compilado da LC 214/2025, comparado por capítulo (spec 001 §6.6).

Segmenta o texto por capítulo (o caminho LIVRO > TÍTULO > CAPÍTULO identifica cada um, porque a
numeração dos capítulos recomeça em cada título) e calcula o hash normalizado de cada capítulo.
A comparação com a versão anterior e a criação dos itens `alteracao_capitulo` ficam na persistência.
O capítulo cujo título casa com `capitulo_trilha_zfm` (ZFM e Áreas de Livre Comércio) vai para a
trilha `zona_franca`.

Divisor versão 2 (`VERSAO_DIVISOR`):
- cabeçalho é a linha inteira e em maiúsculas ("TÍTULO V", "CAPÍTULO II-A", "CAPÍTULO I – TÍTULO"); remissões
  quebradas no meio do artigo ("Título V deste Livro", "Capítulo III deste Título;") não mudam o caminho;
- texto riscado por estilo (`text-decoration: line-through`, forma usual do Planalto) sai junto com
  `<strike>/<s>/<del>`;
- título (ou livro) com artigos fora de capítulo vira segmento próprio ("LIVRO II > TÍTULO I"), em vez de o
  texto ser descartado;
- cabeçalho que repete o caminho atual (o Planalto reescreve "LIVRO III / TÍTULO I" incluídos pela LC 227/2026
  no meio do Capítulo III) não abre segmento: o texto continua no capítulo corrente.
"""

from __future__ import annotations

import re

from bs4 import Tag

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

VERSAO_DIVISOR = "2"  # muda rótulos/hashes dos capítulos: entra na versao_normalizacao

_RISCADO = re.compile(r"text-decoration\s*:[^;]*line-through", re.IGNORECASE)
_ARTIGO = re.compile(r"^Art\.?(?:\s*\d|\s*$)")  # "Art. 12" ou "Art." com o número na linha seguinte
_NOTA = re.compile(r"^\((?:Inclu[íi]d|Reda[çc][ãa]o|Revogad|Vide|Vig[êe]ncia|Produ[çc][ãa]o)", re.IGNORECASE)
_MAX_LINHAS_TITULO = 8
_SEPARADOR = " -–—"


def texto_vigente(alvo: Tag) -> str:
    """Texto do elemento sem o que está riscado (revogado/alterado), uma linha por nó de texto."""
    for tachado in alvo.find_all(["strike", "s", "del"]):
        tachado.decompose()  # texto revogado (tachado) não faz parte do texto compilado vigente
    for riscado in alvo.find_all(style=_RISCADO):
        if not riscado.decomposed:  # já pode ter saído com um ancestral riscado
            riscado.decompose()
    return alvo.get_text("\n")


def _cabecalho(rx: re.Pattern[str], linha: str) -> tuple[str, str] | None:
    """(cabeçalho, resto) se a linha é um cabeçalho estrutural; None se é texto (inclusive remissão no artigo)."""
    m = rx.match(linha)
    if m is None:
        return None
    rotulo = m.group(0).strip()
    resto = linha[m.end() :]
    if rotulo != rotulo.upper():
        return None  # "Título V deste Livro": no Planalto o cabeçalho vem em maiúsculas, a remissão não
    if resto and resto.strip() and resto.lstrip()[0] not in _SEPARADOR:
        return None  # cabeçalho ocupa a linha inteira (ou "CAPÍTULO I – NOME")
    return rotulo.upper(), resto.strip(_SEPARADOR + " ")


def _continua_nome(linha: str) -> bool:
    """Linha em maiúsculas com alguma letra ("CASHBACK", "AO IBS E À CBS") ou só pontuação (")")."""
    if linha != linha.upper():
        return False
    return any(ch.isalpha() and ch.isupper() for ch in linha) or re.fullmatch(r"[()\-–—,.;:]+", linha) is not None


def _titulo(linhas: list[str], i: int, ehcabecalho) -> tuple[str, int]:
    """Nome do cabeçalho a partir da linha `i`: pula notas ("(Incluído pela Lei Complementar nº 227, de 2026)")
    e junta as linhas seguintes em maiúsculas (a quebra do HTML corta o nome: "... DO IBS E DA CBS (" / "CASHBACK"
    / ")"). Devolve (nome, índice da primeira linha depois do nome)."""
    while i < len(linhas) and _NOTA.match(linhas[i]):
        while i < len(linhas) and ")" not in linhas[i]:
            i += 1
        i += 1
    if i >= len(linhas) or ehcabecalho(linhas[i]):
        return "", i
    partes = [linhas[i]]
    i += 1
    while (
        i < len(linhas)
        and len(partes) < _MAX_LINHAS_TITULO
        and _continua_nome(linhas[i])
        and not _ARTIGO.match(linhas[i])
        and not ehcabecalho(linhas[i])
    ):
        partes.append(linhas[i])
        i += 1
    return re.sub(r"\(\s+|\s+\)", lambda m: m.group(0).strip(), " ".join(partes)), i


def segmentar(texto: str, p: ParametrosPlanalto) -> list[CapituloColetado]:
    cap = re.compile(p.padrao_capitulo, re.IGNORECASE)
    niveis = [re.compile(x, re.IGNORECASE) for x in p.padroes_hierarquia]
    zfm = re.compile(p.capitulo_trilha_zfm, re.IGNORECASE)
    linhas = [" ".join(linha.split()) for linha in texto.splitlines()]
    linhas = [linha for linha in linhas if linha]
    contexto: list[str] = ["" for _ in niveis]
    segmentos: list[tuple[str, str, list[str]]] = []
    # segmento aberto: (rótulo, título, corpo, é capítulo?)
    atual: tuple[str, str, list[str], bool] | None = None

    def e_cabecalho(linha: str) -> bool:
        return any(_cabecalho(rx, linha) for rx in [*niveis, cap])

    def fechar() -> None:
        nonlocal atual
        if atual is not None:
            rotulo, titulo, corpo, e_capitulo = atual
            # título/livro só vira segmento se tiver artigo próprio (senão é só o cabeçalho antes do capítulo)
            if e_capitulo or any(_ARTIGO.match(x) for x in corpo):
                segmentos.append((rotulo, titulo, corpo))
        atual = None

    i = 0
    while i < len(linhas):
        linha = linhas[i]
        achado = next(((n, c) for n, rx in enumerate(niveis) if (c := _cabecalho(rx, linha))), None)
        if achado is not None:
            nivel, (rotulo_nivel, resto) = achado
            if contexto[nivel] == rotulo_nivel and atual is not None:
                atual[2].append(linha)  # repetição do caminho atual (redação incluída): segue no segmento
                i += 1
                continue
            fechar()
            contexto[nivel] = rotulo_nivel
            for k in range(nivel + 1, len(contexto)):
                contexto[k] = ""
            inicio = i + 1
            if not resto:
                resto, i = _titulo(linhas, inicio, e_cabecalho)
            else:
                i = inicio
            atual = (" > ".join(c for c in contexto if c), resto, [linha, *linhas[inicio:i]], False)
            continue
        c = _cabecalho(cap, linha)
        if c is not None:
            fechar()
            rotulo_cap, resto = c
            rotulo = " > ".join([x for x in contexto if x] + [rotulo_cap])
            inicio = i + 1
            if not resto:
                resto, i = _titulo(linhas, inicio, e_cabecalho)
            else:
                i = inicio
            atual = (rotulo, resto, [linha, *linhas[inicio:i]], True)
            continue
        if atual is not None:
            atual[2].append(linha)
        i += 1
    fechar()

    vistos: dict[str, int] = {}
    saida = []
    for ordem, (rotulo, titulo, corpo) in enumerate(segmentos, start=1):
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
        texto = texto_vigente(alvo)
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
            versao_normalizacao=normalizacao.versao(
                [f"divisor:{VERSAO_DIVISOR}", p.padrao_capitulo, *p.padroes_hierarquia]
            ),
            url=resp.url,
            capitulos_documento=(
                Anexo(url=resp.url, conteudo=resp.conteudo, tipo_mime=resp.tipo_mime or "text/html"),
                capitulos,
            ),
            total_candidatos=len(capitulos),
            metadados={"chave_documento": p.chave_documento},
        )
