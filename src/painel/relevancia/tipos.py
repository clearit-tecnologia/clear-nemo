"""Tipos compartilhados do filtro de relevância (spec 004). Módulo puro."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Literal

Relevancia = Literal["alta", "media", "baixa", "nao_se_aplica"]
NIVEIS: tuple[Relevancia, ...] = ("nao_se_aplica", "baixa", "media", "alta")
_ORDEM = {n: i for i, n in enumerate(NIVEIS)}

# Motivos que vêm de regra de prazo (consolidação): marcam "prazo vencido" quando a data passa (D004-11).
MOTIVOS_DE_PRAZO = frozenset({"vigencia_proxima", "alteracao_vigencia_90d", "vigencia_365d"})


def nivel(r: str) -> int:
    try:
        return _ORDEM[r]
    except KeyError:
        raise ValueError(f"relevância desconhecida: {r!r}") from None


def maior(*rs: str) -> Relevancia:
    return max(rs, key=nivel)  # type: ignore[return-value]


@dataclass(frozen=True)
class Motivo:
    """Por que o item ficou com a relevância: regra, termo e trecho sempre que houver (O2)."""

    codigo: str
    regra: str
    detalhe: str | None = None
    termo: str | None = None
    trecho: str | None = None
    pagina: int | None = None
    data: date | None = None

    @property
    def rotulo(self) -> str:
        """Exibição: `exclusao:combustiveis`; demais motivos pelo código."""
        return f"exclusao:{self.detalhe}" if self.codigo == "exclusao" and self.detalhe else self.codigo


@dataclass(frozen=True)
class PerfilRelevancia:
    """O que o filtro lê do Perfil Fiscal (plano 004 §6.3): temas, exclusões e termos da trilha Zona Franca."""

    versao: str
    temas: Mapping[str, tuple[str, ...]]  # código -> palavras-chave (só temas ativos)
    exclusoes: Mapping[str, tuple[str, ...]]
    termos_zona_franca: tuple[str, ...]
    texto_para_ia: str = ""
    nomes_temas: Mapping[str, str] | None = None
    nomes_exclusoes: Mapping[str, str] | None = None

    @property
    def codigos_temas(self) -> frozenset[str]:
        return frozenset(self.temas)

    @classmethod
    def de_vigente(cls, p) -> PerfilRelevancia:
        """A partir de `painel.referencia.perfil.PerfilVigente` (leitor real da 003)."""
        return cls(
            versao=p.versao,
            temas={c: tuple(t.palavras_chave) for c, t in p.temas.items()},
            exclusoes={c: tuple(x.palavras_chave) for c, x in p.exclusoes.items()},
            termos_zona_franca=tuple(p.termos_zona_franca),
            texto_para_ia=p.texto_para_ia,
            nomes_temas={c: t.nome for c, t in p.temas.items()},
            nomes_exclusoes={c: x.nome for c, x in p.exclusoes.items()},
        )

    @classmethod
    def de_documento(cls, doc, versao: str) -> PerfilRelevancia:
        """A partir de `painel.referencia.perfil.DocumentoPerfil` (testes e conjunto fictício, sem banco)."""
        ativos = [t for t in doc.temas if t.ativo]
        return cls(
            versao=versao,
            temas={t.codigo: tuple(t.palavras_chave) for t in ativos},
            exclusoes={x.codigo: tuple(x.palavras_chave) for x in doc.exclusoes},
            termos_zona_franca=tuple(doc.trilha_zona_franca.termos),
            texto_para_ia=doc.empresa.texto.strip(),
            nomes_temas={t.codigo: t.nome for t in ativos},
            nomes_exclusoes={x.codigo: x.nome for x in doc.exclusoes},
        )
