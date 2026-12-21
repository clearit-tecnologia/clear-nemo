"""Camada 1 do filtro: regras determinísticas (spec 004 §5.1, plano 004 §7.4, ADR-41). Módulo puro.

Ordem (a primeira que decidir vale):
0. **Lei da reforma**: item de fonte de `fontes_lei_da_reforma` (texto compilado da LC 214; linha de base) → `alta`,
   motivo `lei_da_reforma`. Vem antes da trilha porque o catálogo marca essa fonte como da trilha (20/12/2026).
1. **Trilha Zona Franca**:
   - item de fonte da trilha (`coleta.item.trilha`, vem do catálogo, nunca da IA) → `alta` só se o tema principal
     citar termo da trilha, termo condicional ou termo da reforma, sem contar o nome do próprio órgão
     (`termos_institucionais_trilha`). Sem termo, segue para as regras abaixo sem passar pelo item seguinte
     (PRESUMIDO(fis-d004-trilha-com-termo), 20/12/2026);
   - demais fontes: termo da trilha no texto → `alta`. "Crédito presumido" e "revenda presencial" só disparam junto
     de termo territorial (D004-03); sozinhos, viram só reforço.
   A exclusão nunca é avaliada depois desta regra.
2. **Exclusão**: palavra-chave de uma exclusão no título, na ementa ou no início do texto ("tema principal",
   D004-17), sem tema do perfil na classificação nem palavra-chave de tema no texto → `nao_se_aplica`. Salvaguarda:
   termo da trilha Zona Franca no tema principal impede a exclusão (em fonte da trilha, conta também o nome do
   órgão).
3. **Sem termos da reforma**: sem termo da reforma no texto, sem tributo e sem tema do perfil → `nao_se_aplica`.
4. Demais casos → camada 2 (LLM).

Casamento por palavra inteira, sem diferenciar acento nem caixa (D001-15). Complementares: só título e ementa.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from painel.coleta.termos import Termos, sem_acento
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


def _sem_institucionais(texto: str, cfg: ConfigRelevancia) -> str:
    """Texto normalizado (`sem_acento`) sem os nomes do órgão da trilha: "Suframa" e o nome por extenso
    ("Superintendência da Zona Franca de Manaus") não provam que o item trata da Zona Franca."""
    base = sem_acento(texto)
    for nome in cfg.termos_institucionais_trilha:
        padrao = r"(?<![\w])" + r"\s+".join(re.escape(p) for p in sem_acento(nome).split()) + r"(?![\w])"
        base = re.sub(padrao, " ", base)
    return base


def _termo_da_fonte_da_trilha(principal: str, t_trilha: Termos, cfg: ConfigRelevancia) -> str | None:
    """Fonte da trilha: primeiro termo do tema principal, ou None. Ordem: trilha (territorial ou do Perfil),
    condicional (D004-03: com fonte da trilha, conta) e termo da reforma (inclusive "IS" em caixa alta)."""
    limpo = _sem_institucionais(principal, cfg)
    for termos in (t_trilha, cfg.t_zf_condicionais, cfg.t_reforma):
        achados = termos.encontrados(limpo)
        if achados:
            return achados[0]
    return _sensivel_a_caixa(principal, cfg.termos_reforma_sensiveis_a_caixa)


def avaliar(e: EntradaCamada1, perfil: PerfilRelevancia, cfg: ConfigRelevancia) -> ResultadoCamada1:
    texto = e.texto_analisado()
    principal = e.tema_principal(cfg.tema_principal_caracteres)
    t_trilha = Termos(list(perfil.termos_zona_franca) + cfg.termos_zf_territoriais)
    condicionais = cfg.t_zf_condicionais.encontrados(texto)
    territoriais = t_trilha.encontrados(texto)
    fonte_da_trilha = e.trilha == "zona_franca"

    # ---- 0. lei da reforma (texto compilado, linha de base; 20/12/2026) ----
    if e.fonte_codigo in cfg.fontes_lei_da_reforma:
        return ResultadoCamada1(
            "alta", Motivo("lei_da_reforma", cfg.regra("lei_da_reforma_fonte"), detalhe=f"fonte:{e.fonte_codigo}")
        )

    # ---- 1. trilha Zona Franca (CA004-01, CA004-02; D004-03 e D004-05) ----
    if fonte_da_trilha:
        # PRESUMIDO(fis-d004-trilha-com-termo): a fonte sozinha não basta; o tema principal precisa citar o termo.
        termo = _termo_da_fonte_da_trilha(principal, t_trilha, cfg)
        if termo is not None:
            trecho = _trecho_com(principal, Termos([termo]))
            return ResultadoCamada1(
                "alta",
                Motivo(
                    "trilha_zona_franca",
                    cfg.regra("trilha_zona_franca_fonte"),
                    detalhe=f"fonte:{e.fonte_codigo}",
                    termo=termo,
                    trecho=trecho,
                    pagina=_pagina(e, trecho),
                ),
            )
        # Sem termo: "Suframa" no texto de notícia da própria Suframa não leva à regra por termo abaixo.
        territoriais = []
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
    salvaguarda_zf = bool(cfg.t_zf_condicionais.encontrados(principal)) or (
        fonte_da_trilha and t_trilha.casa(principal)  # fonte da trilha: até o nome do órgão protege da exclusão
    )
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
