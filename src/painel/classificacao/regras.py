"""Regras determinísticas da classificação (spec 002 §5.2–5.3, plano 002 ADR-19, Princípio 2).

A regra vem antes do LLM: tipo, número/versão de NT, tributos e temas por palavra-chave e datas por
padrão são resolvidos aqui, com o trecho como prova. Só o que faltar vai ao LLM (uma chamada por item).
Itens complementares (manchetes e proposições) **nunca** vão ao LLM (D002-13, regra destacada na spec).

Módulo puro: recebe os dados do item e o Perfil Fiscal; não acessa banco.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Literal

import yaml

from painel.coleta.chaves import partes_nota_tecnica
from painel.coleta.termos import Termos
from painel.nucleo import texto as ntexto

TipoData = Literal["vigencia", "homologacao", "producao", "prazo"]
NATUREZAS_SEM_VIGENCIA = {"manchete", "proposicao", "versao_calculadora"}  # D002-09
_FRASE = re.compile(r"[^.;\n]+(?:[.;]|$)", re.M)


@dataclass(frozen=True)
class Tema:
    codigo: str
    palavras_chave: tuple[str, ...]


@dataclass(frozen=True)
class Perfil:
    """Porta de leitura do Perfil Fiscal (spec 003): só códigos e palavras-chave dos temas."""

    versao: str
    temas: tuple[Tema, ...]

    @property
    def codigos(self) -> frozenset[str]:
        return frozenset(t.codigo for t in self.temas)


@dataclass(frozen=True)
class ItemParaClassificar:
    item_id: str
    papel: Literal["oficial", "complementar"]
    natureza: str
    titulo: str
    fonte_codigo: str
    chave_canonica: str | None = None
    publicado_em: date | None = None
    metadados: dict[str, Any] = field(default_factory=dict)  # da ocorrência (ementa, tipo_ato do DOU...)
    paginas: tuple[str, ...] = ()  # texto extraído, por página (vazio se não houver documento)

    @property
    def texto(self) -> str:
        return "\n".join(self.paginas)


@dataclass(frozen=True)
class Atributo:
    campo: Literal["tipo", "tributo", "tema"]
    valor: str
    regra: str
    trecho: str | None = None
    pagina: int | None = None


@dataclass(frozen=True)
class DataRegra:
    tipo_data: TipoData
    data: date
    trecho: str
    regra: str
    pagina: int | None = None
    expressao_relativa: str | None = None


@dataclass
class ResultadoRegras:
    regras_versao: str
    tipo: Atributo | None = None
    tipo_detalhe: str | None = None
    tributos: list[Atributo] = field(default_factory=list)
    temas: list[Atributo] = field(default_factory=list)
    datas: list[DataRegra] = field(default_factory=list)
    nt_portal: str | None = None
    nt_numero: str | None = None
    nt_versao: str | None = None
    vigencia_estado: Literal["identificada", "nao_identificada", "nao_aplicavel"] = "nao_identificada"
    faltando: set[str] = field(default_factory=set)  # o que o LLM ainda pode resolver (vazio = sem LLM)


class Regras:
    def __init__(self, caminho: Path = Path("config/classificacao.yaml")) -> None:
        bruto = Path(caminho).read_bytes()
        cfg = yaml.safe_load(bruto)
        self.versao = f"classificacao-{cfg['versao']}/{hashlib.sha256(bruto).hexdigest()[:12]}/{ntexto.VERSAO}"
        self._tipos = [(r["regra"], re.compile(r["padrao"]), r["tipo"], r.get("detalhe")) for r in cfg["tipos"]]
        self._release = set(cfg.get("fontes_release", []))
        self._tributos = {codigo: Termos(termos) for codigo, termos in cfg["tributos"].items()}
        self._datas = [(tipo, Termos(termos)) for tipo, termos in cfg["datas"].items()]
        self.fontes_diff_nt = set(cfg.get("diff_nt", {}).get("fontes", []))

    # ---- entrada principal ------------------------------------------------------------------

    def aplicar(self, item: ItemParaClassificar, perfil: Perfil) -> ResultadoRegras:
        r = ResultadoRegras(regras_versao=self.versao)
        base = self._texto_base(item)
        self._tipo(item, r)
        self._nota_tecnica(item, r)
        self._tributos_e_temas(item, base, perfil, r)
        if r.tipo is not None and r.tipo.valor == "tabela":
            r.vigencia_estado = "nao_aplicavel"
        elif item.natureza in NATUREZAS_SEM_VIGENCIA:
            r.vigencia_estado = "nao_aplicavel"
        else:
            r.datas = self._datas_do_texto(item)
            r.vigencia_estado = (
                "identificada" if any(d.tipo_data == "vigencia" for d in r.datas) else "nao_identificada"
            )
        if item.papel == "oficial":  # D002-13: complementar nunca vai ao LLM
            if r.tipo is None:
                r.faltando.add("tipo")
            if not r.tributos:
                r.faltando.add("tributos")
            if not r.temas:
                r.faltando.add("temas")
            if r.vigencia_estado == "nao_identificada":
                r.faltando.add("datas")
            if not item.paginas and r.faltando - {"tipo"}:
                r.faltando &= {"tipo"}  # sem texto extraído não há trecho para provar tributo/tema/data
        return r

    # ---- partes -----------------------------------------------------------------------------

    @staticmethod
    def _texto_base(item: ItemParaClassificar) -> str:
        partes = [item.titulo, str(item.metadados.get("ementa") or "")]
        if item.paginas:
            partes.append(item.texto)
        return "\n".join(p for p in partes if p)

    def _tipo(self, item: ItemParaClassificar, r: ResultadoRegras) -> None:
        natureza = item.natureza
        if natureza == "proposicao":
            r.tipo = Atributo("tipo", "proposicao", "natureza_proposicao")
        elif natureza == "manchete":
            r.tipo = Atributo("tipo", "noticia", "natureza_manchete")
        elif natureza == "versao_calculadora":
            r.tipo, r.tipo_detalhe = Atributo("tipo", "outro", "natureza_versao_calculadora"), "versao_calculadora"
        elif natureza == "alteracao_capitulo":
            r.tipo, r.tipo_detalhe = Atributo("tipo", "lei", "natureza_alteracao_capitulo"), "texto_compilado"
        elif (item.chave_canonica or "").startswith("tabela:"):
            r.tipo = Atributo("tipo", "tabela", "chave_tabela")
        elif item.fonte_codigo in self._release:
            r.tipo = Atributo("tipo", "release", "fonte_release", trecho=item.titulo[:300])
        else:
            for nome, padrao, tipo, detalhe in self._tipos:
                for alvo in (item.titulo, str(item.metadados.get("tipo_ato") or "")):
                    if alvo and padrao.search(alvo):
                        r.tipo, r.tipo_detalhe = Atributo("tipo", tipo, nome, trecho=alvo[:300]), detalhe
                        return

    def _nota_tecnica(self, item: ItemParaClassificar, r: ResultadoRegras) -> None:
        if r.tipo is None or r.tipo.valor != "nota_tecnica":
            return
        partes = partes_nota_tecnica(item.titulo) or partes_nota_tecnica(item.texto[:3000])
        if partes:
            r.nt_numero, r.nt_versao = partes
        chave = item.chave_canonica or ""
        r.nt_portal = "nfse" if chave.startswith("nt-nfse:") or "nfse" in item.fonte_codigo else "nfe"

    def _tributos_e_temas(self, item, base: str, perfil: Perfil, r: ResultadoRegras) -> None:
        if r.tipo is not None and r.tipo.valor == "tabela":  # spec 002 §5.5
            r.tributos = [Atributo("tributo", c, "tabela_cclasstrib") for c in ("CBS", "IBS")]
            if "cclasstrib" in perfil.codigos:
                r.temas = [Atributo("tema", "cclasstrib", "tabela_cclasstrib")]
            return
        for codigo, termos in self._tributos.items():
            achado = _trecho_com(base, termos)
            if achado:
                r.tributos.append(
                    Atributo(
                        "tributo",
                        codigo,
                        f"palavra_chave_{codigo.lower()}",
                        trecho=achado,
                        pagina=ntexto.pagina_do_trecho(item.paginas, achado),
                    )
                )
        for tema in perfil.temas:
            achado = _trecho_com(base, Termos(list(tema.palavras_chave)))
            if achado:
                r.temas.append(
                    Atributo(
                        "tema",
                        tema.codigo,
                        f"palavra_chave_tema:{tema.codigo}",
                        trecho=achado,
                        pagina=ntexto.pagina_do_trecho(item.paginas, achado),
                    )
                )

    def _datas_do_texto(self, item: ItemParaClassificar) -> list[DataRegra]:
        saida: list[DataRegra] = []
        vistos: set[tuple[str, date]] = set()
        for n, pagina in enumerate(item.paginas or (item.titulo,), start=1):
            for m in _FRASE.finditer(pagina):
                frase = " ".join(m.group(0).split())
                if not frase:
                    continue
                tipo = next((t for t, termos in self._datas if termos.casa(frase)), None)
                if tipo is None:
                    continue
                encontradas = ntexto.datas_absolutas(frase) + ntexto.datas_relativas(
                    frase, publicado_em=item.publicado_em
                )
                for d in encontradas:
                    chave = (tipo, d.data)
                    if chave in vistos:
                        continue
                    vistos.add(chave)
                    saida.append(
                        DataRegra(
                            tipo_data=tipo,
                            data=d.data,
                            trecho=frase[:400],
                            regra=f"data_{d.padrao}",
                            pagina=n if item.paginas else None,
                            expressao_relativa=d.expressao_relativa,
                        )
                    )
        return saida


def _trecho_com(texto: str, termos: Termos) -> str | None:
    """Primeira frase do texto que contém um dos termos (o trecho que prova o atributo)."""
    for m in _FRASE.finditer(texto):
        frase = " ".join(m.group(0).split())
        if frase and termos.casa(frase):
            return frase[:300]
    return None
