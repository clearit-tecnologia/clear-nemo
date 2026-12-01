"""Camada 1 do filtro: regras determinísticas (spec 004 §5.1, plano 004 §7.4, ADR-41). Módulo puro.

Ordem (a primeira que decidir vale):
1. **Trilha Zona Franca**: item de fonte da trilha (`coleta.item.trilha`, vem do catálogo, nunca da IA) ou termo
   da trilha no texto → `alta`. "Crédito presumido" e "revenda presencial" só disparam junto de termo territorial
   (D004-03); sozinhos, viram só reforço. A exclusão nunca é avaliada depois desta regra.
2. **Exclusão**: palavra-chave de uma exclusão no título, na ementa ou no início do texto ("tema principal",
   D004-17), sem tema do perfil na classificação nem palavra-chave de tema no texto → `nao_se_aplica`. Salvaguarda:
   termo da trilha Zona Franca no tema principal impede a exclusão.
3. **Sem termos da reforma**: sem termo da reforma no texto, sem tributo e sem tema do perfil → `nao_se_aplica`.
4. Demais casos → camada 2 (LLM).

Casamento por palavra inteira, sem diferenciar acento nem caixa (D001-15). Complementares: só título e ementa.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from painel.coleta.termos import Termos
from painel.nucleo import texto as ntexto
from painel.relevancia.config import ConfigRelevancia
from painel.relevancia.tipos import Motivo, PerfilRelevancia, Relevancia

_FRASE = re.compile(r"[^.;\n]+(?:[.;]|$)", re.M)
MAX_TRECHO = 300


@dataclass(frozen=True)
class EntradaCamada1:
    papel: str  # oficial | complementar
    trilha: str  # geral | zona_franca (de coleta.item)
    fonte_codigo: str
    titulo: str
    ementa: str = ""  # ementa do ato ou resumo da notícia (metadados da ocorrência)
    paginas: tuple[str, ...] = ()  # texto extraído por página (oficiais)
    temas: tuple[str, ...] = ()  # da classificação vigente
    tributos: tuple[str, ...] = ()

    @property
    def texto(self) -> str:
        return "\n".join(self.paginas)

    def texto_analisado(self) -> str:
        partes = [self.titulo, self.ementa]
        if self.papel == "oficial":
            partes.append(self.texto)
        return "\n".join(p for p in partes if p)

    def tema_principal(self, caracteres: int) -> str:
        partes = [self.titulo, self.ementa]
        if self.papel == "oficial":
            partes.append(self.texto[:caracteres])
        return "\n".join(p for p in partes if p)


@dataclass(frozen=True)
class ResultadoCamada1:
    relevancia: Relevancia | None  # None: segue para a camada 2
    motivo: Motivo | None = None
    reforcos: tuple[Motivo, ...] = field(default_factory=tuple)

    @property
    def decidiu(self) -> bool:
        return self.relevancia is not None


def _trecho_com(texto: str, termos: Termos) -> str | None:
    """Primeira frase que contém um dos termos (prova do motivo)."""
    for m in _FRASE.finditer(texto):
        frase = " ".join(m.group(0).split())
        if frase and termos.casa(frase):
            return frase[:MAX_TRECHO]
    return None


def _pagina(e: EntradaCamada1, trecho: str | None) -> int | None:
    return ntexto.pagina_do_trecho(e.paginas, trecho) if trecho and e.paginas else None


def _sensivel_a_caixa(texto: str, termos: list[str]) -> str | None:
    for t in termos:
        if re.search(r"(?<![\w])" + re.escape(t) + r"(?![\w])", texto):
            return t
    return None


def avaliar(e: EntradaCamada1, perfil: PerfilRelevancia, cfg: ConfigRelevancia) -> ResultadoCamada1:
    texto = e.texto_analisado()
    principal = e.tema_principal(cfg.tema_principal_caracteres)
    t_trilha = Termos(list(perfil.termos_zona_franca) + cfg.termos_zf_territoriais)
    condicionais = cfg.t_zf_condicionais.encontrados(texto)
    territoriais = t_trilha.encontrados(texto)

    # ---- 1. trilha Zona Franca (CA004-01, CA004-02; D004-03 e D004-05) ----
    if e.trilha == "zona_franca":
        return ResultadoCamada1(
            "alta",
            Motivo(
                "trilha_zona_franca",
                cfg.regra("trilha_zona_franca_fonte"),
                detalhe=f"fonte:{e.fonte_codigo}",
                termo=(territoriais or condicionais or [None])[0],
            ),
        )
    if territoriais:
        termo = territoriais[0]
        if condicionais:
            termo = f"{condicionais[0]} + {territoriais[0]}"
        trecho = _trecho_com(texto, Termos([territoriais[0]]))
        return ResultadoCamada1(
            "alta",
            Motivo(
                "trilha_zona_franca",
                cfg.regra("trilha_zona_franca_termo"),
                termo=termo,
                trecho=trecho,
                pagina=_pagina(e, trecho),
            ),
        )
    reforcos: tuple[Motivo, ...] = ()
    if condicionais:
        trecho = _trecho_com(texto, Termos([condicionais[0]]))
        reforcos = (
            Motivo(
                "reforco_zona_franca",
                cfg.regra("termo_zf_condicional"),
                detalhe="sem termo territorial (D004-03)",
                termo=condicionais[0],
                trecho=trecho,
                pagina=_pagina(e, trecho),
            ),
        )

    temas_perfil = perfil.codigos_temas
    tem_tema_classificado = bool(set(e.temas) & temas_perfil)
    termos_temas = Termos([p for palavras in perfil.temas.values() for p in palavras])

    # ---- 2. exclusão pelo tema principal (CA004-03, CA004-04; D004-17) ----
    salvaguarda_zf = bool(cfg.t_zf_condicionais.encontrados(principal))
    if not salvaguarda_zf and not tem_tema_classificado and not termos_temas.casa(texto):
        for codigo, palavras in perfil.exclusoes.items():
            termos_exc = Termos(list(palavras))
            achados = termos_exc.encontrados(principal)
            if achados:
                trecho = _trecho_com(principal, Termos([achados[0]]))
                return ResultadoCamada1(
                    "nao_se_aplica",
                    Motivo(
                        "exclusao",
                        cfg.regra("exclusao_tema_principal"),
                        detalhe=codigo,
                        termo=achados[0],
                        trecho=trecho,
                        pagina=_pagina(e, trecho),
                    ),
                    reforcos,
                )

    # ---- 3. sem termos da reforma ----
    if (
        not e.tributos
        and not tem_tema_classificado
        and not cfg.t_reforma.casa(texto)
        and _sensivel_a_caixa(texto, cfg.termos_reforma_sensiveis_a_caixa) is None
    ):
        return ResultadoCamada1(
            "nao_se_aplica", Motivo("sem_termos_da_reforma", cfg.regra("sem_termos_da_reforma")), reforcos
        )

    return ResultadoCamada1(None, None, reforcos)
