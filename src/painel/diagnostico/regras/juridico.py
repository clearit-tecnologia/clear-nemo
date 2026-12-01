"""Encaminhamento ao jurídico (RN16, CA005-20, CA005-21; spec 005 §5.9, plano 005 §7.3 etapas 9 e 10, ADR-53).

`requer_juridico` é um OU monotônico, nesta ordem de origem:
1. `regra`: algum contorno envolve aditivo contratual, revisão de preço em contrato público, estrutura
   societária ou litígio;
2. `termo`: o texto de um contorno cita um termo da lista (PRESUMIDO(fis-d005-15)) sem a categoria
   correspondente em `envolve`;
3. `ia`: a IA sugeriu `true` com justificativa.
Nada desmarca. Toda vez que a regra (categoria ou termo) marca e a IA não marcou, ou um termo aparece sem a
categoria, a divergência é registrada com o termo encontrado.

`destaque_contrato`: contorno com `contrato` ou `licitacao` e jurídico `false` (destaque na revisão, RN14).
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

OBRIGATORIAS = ("aditivo_contratual", "revisao_preco_contrato_publico", "estrutura_societaria", "litigio")
DESTAQUE = ("contrato", "licitacao")
ROTULO_CATEGORIA = {
    "aditivo_contratual": "aditivo contratual",
    "revisao_preco_contrato_publico": "revisão de preço em contrato público",
    "licitacao": "licitação",
    "contrato": "contrato",
    "estrutura_societaria": "estrutura societária",
    "litigio": "litígio",
}
PRESUMIDO_ID = "fis-d005-15"
DESTINO_PRESUMIDO_ID = "dir-d005-06"


@dataclass(frozen=True)
class Contorno:
    alternativa: str
    riscos: str
    envolve: tuple[str, ...]


@dataclass(frozen=True)
class Divergencia:
    campo: str
    valor_ia: str | None
    valor_regra: str | None
    regra: str
    termo: str | None = None


@dataclass(frozen=True)
class ResultadoJuridico:
    requer: bool
    origem: str | None  # regra | termo | ia | None
    motivos: tuple[str, ...]
    termos: tuple[str, ...]
    destaque_contrato: bool
    divergencias: tuple[Divergencia, ...] = field(default=())


def _sem_acento(texto: str) -> str:
    decomposto = unicodedata.normalize("NFD", texto.casefold())
    return " ".join("".join(c for c in decomposto if not unicodedata.combining(c)).split())


def termos_no_texto(texto: str, termos: Sequence[str]) -> list[str]:
    """Termos (sem diferenciar caixa nem acento) que aparecem como palavra inteira no texto."""
    alvo = _sem_acento(texto)
    achados = []
    for termo in termos:
        t = _sem_acento(termo)
        if t and re.search(rf"(?<!\w){re.escape(t)}(?!\w)", alvo):
            achados.append(termo)
    return achados


def avaliar(
    contornos: Sequence[Contorno],
    *,
    ia_requer: bool,
    ia_justificativa: str | None,
    termos: Mapping[str, Sequence[str]],
) -> ResultadoJuridico:
    origem: str | None = None
    motivos: list[str] = []
    achados: list[str] = []
    divergencias: list[Divergencia] = []
    destaque = False

    for n, c in enumerate(contornos, start=1):
        cats = [x for x in c.envolve if x in OBRIGATORIAS]
        for cat in cats:
            motivos.append(f"Contorno {n} envolve {ROTULO_CATEGORIA[cat]} (RN16).")
            origem = origem or "regra"
            if not ia_requer:
                divergencias.append(Divergencia("requer_juridico", "false", "true", f"rn16_categoria:{cat}"))
        if any(x in DESTAQUE for x in c.envolve):
            destaque = True
        texto = f"{c.alternativa}\n{c.riscos}"
        for cat, lista in termos.items():
            if cat in c.envolve:
                continue  # a categoria já foi marcada: o termo só confirma
            for termo in termos_no_texto(texto, lista):
                if termo not in achados:
                    achados.append(termo)
                motivos.append(
                    f"Contorno {n} cita “{termo}” sem a categoria {ROTULO_CATEGORIA.get(cat, cat)} (lista de termos)."
                )
                divergencias.append(
                    Divergencia(
                        "requer_juridico", "false" if not ia_requer else "true", "true", f"rn16_termo:{cat}", termo
                    )
                )
                origem = origem or "termo"

    if ia_requer:
        if (ia_justificativa or "").strip():
            if origem is None:
                origem = "ia"
            motivos.append(f"Sugestão da IA: {ia_justificativa.strip()}")  # type: ignore[union-attr]
        elif origem is None:
            motivos.append("A IA sugeriu o jurídico sem justificativa; a sugestão não foi aplicada.")

    requer = origem is not None
    return ResultadoJuridico(
        requer=requer,
        origem=origem,
        motivos=tuple(motivos),
        termos=tuple(achados),
        destaque_contrato=destaque and not requer,
        divergencias=tuple(divergencias),
    )
