"""Parser estrutural e diff de nota técnica (spec 002 §5.4, plano 002 ADR-20). Determinístico, sem LLM.

Entrada: páginas extraídas do PDF (texto e tabelas por página). Saída: campos de leiaute (chave = ID do
campo ou grupo+tag), regras de validação (chave = código) e datas tipadas (homologação, produção,
vigência, prazo). Página com cara de leiaute e tabela não reconhecida marca `estrutura_parcial`.
O diff compara por chave e aponta a página das duas versões; o diff textual por página fica como apoio.
"""

from __future__ import annotations

import difflib
import hashlib
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Protocol

import yaml

from painel.classificacao.regras import DataRegra, ItemParaClassificar, Regras
from painel.coleta.termos import sem_acento

VERSAO = "diff-nt-1"
ATRIBUTOS_CAMPO = ("grupo", "campo", "descricao", "tipo", "ocorrencia", "tamanho")


class PaginaComTabelas(Protocol):
    n: int
    texto: str
    tabelas: tuple[tuple[tuple[str | None, ...], ...], ...]


@dataclass(frozen=True)
class CampoNT:
    chave: str
    atributos: dict[str, str]
    pagina: int
    trecho: str


@dataclass(frozen=True)
class RegraNT:
    codigo: str
    texto: str
    pagina: int


@dataclass
class EstruturaNT:
    campos: dict[str, CampoNT] = field(default_factory=dict)
    regras: dict[str, RegraNT] = field(default_factory=dict)
    datas: dict[str, DataRegra] = field(default_factory=dict)  # tipo_data -> data
    estrutura_parcial: bool = False
    paginas_parciais: list[int] = field(default_factory=list)

    def para_json(self) -> dict[str, Any]:
        return {
            "versao": VERSAO,
            "campos": {k: {"atributos": c.atributos, "pagina": c.pagina} for k, c in self.campos.items()},
            "regras": {k: {"texto": r.texto, "pagina": r.pagina} for k, r in self.regras.items()},
            "datas": {
                k: {"data": d.data.isoformat(), "trecho": d.trecho, "pagina": d.pagina} for k, d in self.datas.items()
            },
            "estrutura_parcial": self.estrutura_parcial,
            "paginas_parciais": self.paginas_parciais,
        }


@dataclass(frozen=True)
class EntradaDiff:
    secao: str  # campo | regra | data
    operacao: str  # incluido | removido | alterado
    chave: str
    atributo: str | None = None
    valor_anterior: str | None = None
    valor_novo: str | None = None
    pagina_anterior: int | None = None
    pagina_nova: int | None = None
    trecho_anterior: str | None = None
    trecho_novo: str | None = None


def _norm(celula: str | None) -> str:
    return " ".join(sem_acento(celula or "").split())


class ParserNT:
    def __init__(self, caminho: Path = Path("config/classificacao.yaml"), regras: Regras | None = None) -> None:
        bruto = Path(caminho).read_bytes()
        cfg = yaml.safe_load(bruto)["nt"]
        self.versao = f"{VERSAO}/{hashlib.sha256(bruto).hexdigest()[:12]}"
        self._leiaute = {k: {_norm(a) for a in v} for k, v in cfg["leiaute"].items()}
        self._regras = {k: {_norm(a) for a in v} for k, v in cfg["regras"].items()}
        self._marcadores = [_norm(m) for m in cfg["marcadores_leiaute"]]
        self._datas = regras or Regras(caminho)

    def analisar(self, paginas: Sequence[PaginaComTabelas], *, publicado_em: date | None = None) -> EstruturaNT:
        e = EstruturaNT()
        for p in paginas:
            reconheceu = False
            for tabela in p.tabelas:
                if not tabela:
                    continue
                cab = [_norm(c) for c in tabela[0]]
                mapa_l = self._mapear(cab, self._leiaute)
                mapa_r = self._mapear(cab, self._regras)
                if "campo" in mapa_l and len(mapa_l) >= 3:
                    self._campos(tabela[1:], mapa_l, p.n, e)
                    reconheceu = True
                elif {"codigo", "texto"} <= mapa_r.keys():
                    self._regras_validacao(tabela[1:], mapa_r, p.n, e)
                    reconheceu = True
            texto_norm = _norm(p.texto)
            if not reconheceu and sum(m in texto_norm for m in self._marcadores) >= 2:
                e.estrutura_parcial = True
                e.paginas_parciais.append(p.n)
        item = ItemParaClassificar(
            item_id="nt",
            papel="oficial",
            natureza="documento",
            titulo="",
            fonte_codigo="nt",
            publicado_em=publicado_em,
            paginas=tuple(p.texto for p in paginas),
        )
        for d in self._datas._datas_do_texto(item):
            e.datas.setdefault(d.tipo_data, d)  # a primeira de cada tipo (seção de cronograma)
        return e

    @staticmethod
    def _mapear(cabecalho: list[str], aliases: dict[str, set[str]]) -> dict[str, int]:
        mapa: dict[str, int] = {}
        for i, c in enumerate(cabecalho):
            for nome, nomes in aliases.items():
                if c in nomes and nome not in mapa:
                    mapa[nome] = i
        return mapa

    @staticmethod
    def _campos(linhas, mapa: dict[str, int], pagina: int, e: EstruturaNT) -> None:
        for linha in linhas:
            valores = {nome: " ".join((linha[i] or "").split()) for nome, i in mapa.items() if i < len(linha)}
            if not valores.get("campo"):
                continue
            chave = valores.get("id") or f"{valores.get('grupo', '')}/{valores['campo']}"
            atributos = {k: v for k, v in valores.items() if k in ATRIBUTOS_CAMPO}
            e.campos[chave] = CampoNT(chave, atributos, pagina, " | ".join(v for v in valores.values() if v)[:300])

    @staticmethod
    def _regras_validacao(linhas, mapa: dict[str, int], pagina: int, e: EstruturaNT) -> None:
        for linha in linhas:
            codigo = " ".join((linha[mapa["codigo"]] or "").split())
            texto = " ".join((linha[mapa["texto"]] or "").split()) if mapa["texto"] < len(linha) else ""
            if codigo:
                e.regras[codigo] = RegraNT(codigo, texto, pagina)


def comparar(anterior: EstruturaNT, nova: EstruturaNT) -> list[EntradaDiff]:
    saida: list[EntradaDiff] = []
    for chave in sorted(nova.campos.keys() - anterior.campos.keys()):
        c = nova.campos[chave]
        saida.append(EntradaDiff("campo", "incluido", chave, pagina_nova=c.pagina, trecho_novo=c.trecho))
    for chave in sorted(anterior.campos.keys() - nova.campos.keys()):
        c = anterior.campos[chave]
        saida.append(EntradaDiff("campo", "removido", chave, pagina_anterior=c.pagina, trecho_anterior=c.trecho))
    for chave in sorted(anterior.campos.keys() & nova.campos.keys()):
        a, n = anterior.campos[chave], nova.campos[chave]
        for atributo in ATRIBUTOS_CAMPO:
            if _norm(a.atributos.get(atributo)) != _norm(n.atributos.get(atributo)):
                saida.append(
                    EntradaDiff(
                        "campo",
                        "alterado",
                        chave,
                        atributo,
                        a.atributos.get(atributo),
                        n.atributos.get(atributo),
                        a.pagina,
                        n.pagina,
                        a.trecho,
                        n.trecho,
                    )
                )
    for codigo in sorted(nova.regras.keys() - anterior.regras.keys()):
        r = nova.regras[codigo]
        saida.append(EntradaDiff("regra", "incluido", codigo, valor_novo=r.texto, pagina_nova=r.pagina))
    for codigo in sorted(anterior.regras.keys() - nova.regras.keys()):
        r = anterior.regras[codigo]
        saida.append(EntradaDiff("regra", "removido", codigo, valor_anterior=r.texto, pagina_anterior=r.pagina))
    for codigo in sorted(anterior.regras.keys() & nova.regras.keys()):
        a, n = anterior.regras[codigo], nova.regras[codigo]
        if _norm(a.texto) != _norm(n.texto):
            saida.append(EntradaDiff("regra", "alterado", codigo, "texto", a.texto, n.texto, a.pagina, n.pagina))
    for tipo in sorted(anterior.datas.keys() | nova.datas.keys()):
        a, n = anterior.datas.get(tipo), nova.datas.get(tipo)
        if a and n and a.data == n.data:
            continue
        operacao = "alterado" if a and n else ("incluido" if n else "removido")
        saida.append(
            EntradaDiff(
                "data",
                operacao,
                tipo,
                "data",
                a.data.isoformat() if a else None,
                n.data.isoformat() if n else None,
                a.pagina if a else None,
                n.pagina if n else None,
                a.trecho if a else None,
                n.trecho if n else None,
            )
        )
    return saida


def diff_textual(anterior: Sequence[PaginaComTabelas], nova: Sequence[PaginaComTabelas]) -> str:
    """Diff textual por página (apoio), ignorando diferenças só de espaço e quebra de linha."""

    def linhas(paginas):
        saida = []
        for p in paginas:
            saida.extend(
                f"[p. {p.n}] {linha}" for linha in (" ".join(x.split()) for x in p.texto.splitlines()) if linha
            )
        return saida

    def sem_pagina(linha: str) -> str:
        return linha.split("] ", 1)[-1]

    a, n = linhas(anterior), linhas(nova)
    matcher = difflib.SequenceMatcher(a=[sem_pagina(x) for x in a], b=[sem_pagina(x) for x in n], autojunk=False)
    saida = []
    for op, i1, i2, j1, j2 in matcher.get_opcodes():
        if op == "equal":
            continue
        saida.extend(f"- {x}" for x in a[i1:i2])
        saida.extend(f"+ {x}" for x in n[j1:j2])
    return "\n".join(saida)
