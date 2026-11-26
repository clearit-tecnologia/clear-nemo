"""Resumo agregado das tabelas de referência para a IA e para a proposta de carga (Princípio 4; ADR-29).

O modelo não tem campo de texto livre: as chaves são enums (esfera, UF, regime, tipo de pendência) e os
valores são inteiros, a marca `menos_de_<k>` ou percentuais. Contagens entre 1 e k−1 viram `menos_de_<k>`
(D003-09, k = 3 por padrão; zero continua zero, ausência não identifica ninguém). `como_texto()` é
determinístico e `versao` é o SHA-256 do JSON canônico, gravado por quem consome (004, 005).

Lê só pela porta `FonteReferencia`: este módulo não importa o adaptador de banco nem o serviço de carga.
"""

from __future__ import annotations

import hashlib
import json
import os
from collections import Counter
from collections.abc import Iterable
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from painel.nucleo import tempo
from painel.nucleo.config import ConfiguracaoInvalida
from painel.referencia import pendencias as npendencias
from painel.referencia.fontes import ClientePublico, FonteReferencia, Fornecedor
from painel.referencia.pendencias import TipoPendencia

Esfera = Literal["UNIAO", "ESTADO", "DF", "MUNICIPIO"]
Regime = Literal["SIMPLES", "SIMPLES_HIBRIDO", "REGULAR", "MEI", "DESCONHECIDO"]
UF = Literal[
    "AC", "AL", "AM", "AP", "BA", "CE", "DF", "ES", "GO", "MA", "MG", "MS", "MT", "PA",
    "PB", "PE", "PI", "PR", "RJ", "RN", "RO", "RR", "RS", "SC", "SE", "SP", "TO",
]  # fmt: skip
Faixa = Annotated[str, StringConstraints(pattern=r"^menos_de_[1-9][0-9]*$")]
Contagem = int | Faixa
Percentual = Annotated[Decimal, Field(ge=0, decimal_places=2)]

ESFERAS: tuple[str, ...] = ("UNIAO", "ESTADO", "DF", "MUNICIPIO")
REGIMES: tuple[str, ...] = ("SIMPLES", "SIMPLES_HIBRIDO", "REGULAR", "MEI", "DESCONHECIDO")
_ROTULO_ESFERA = {"UNIAO": "União", "ESTADO": "Estado", "DF": "Distrito Federal", "MUNICIPIO": "Município"}
_ROTULO_REGIME = {
    "SIMPLES": "Simples Nacional",
    "SIMPLES_HIBRIDO": "Simples híbrido",
    "REGULAR": "regime regular",
    "MEI": "MEI",
    "DESCONHECIDO": "regime desconhecido",
}
_ROTULO_PENDENCIA = {
    "cliente_sem_esfera": "clientes públicos sem esfera",
    "fornecedor_regime_desconhecido": "fornecedores sem regime conhecido",
}
_CENTAVO = Decimal("0.01")


class ResumoReferencia(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    versao: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
    k_minimo: int = Field(ge=1)
    atualizado_em: date | None
    total_clientes: Contagem
    clientes_por_esfera: dict[Esfera, Contagem]
    esferas_por_uf: dict[UF, tuple[Esfera, ...]]
    total_fornecedores: Contagem
    fornecedores_por_regime: dict[Regime, Contagem]
    compras_por_regime_pct: dict[Regime, Percentual] | None
    pendencias: dict[TipoPendencia, int]

    def como_texto(self) -> str:
        """Texto pt-BR determinístico para prompts e para a tela da proposta."""
        k = self.k_minimo
        linhas = [
            "Resumo agregado das tabelas de referência da ClearIT (sem dados individuais; "
            f'quantidades entre 1 e {k - 1} aparecem como "menos de {k}").'
        ]
        if self.total_clientes == 0 and self.total_fornecedores == 0:
            linhas.append("Sem dados de referência carregados.")
            return "\n".join(linhas)
        linhas.append(
            "Atualização: "
            + (self.atualizado_em.strftime("%d/%m/%Y") if self.atualizado_em else "sem carga aprovada")
            + "."
        )
        linhas.append(f"Clientes públicos: {_texto_contagem(self.total_clientes)}.")
        linhas.append(
            "Clientes públicos por esfera: "
            + "; ".join(f"{_ROTULO_ESFERA[e]}: {_texto_contagem(self.clientes_por_esfera[e])}" for e in ESFERAS)
            + "."
        )
        if self.esferas_por_uf:
            linhas.append(
                "Esferas com clientes por UF: "
                + "; ".join(
                    f"{uf}: {', '.join(_ROTULO_ESFERA[e] for e in esf)}" for uf, esf in sorted(self.esferas_por_uf.items())
                )
                + "."
            )
        linhas.append(f"Fornecedores: {_texto_contagem(self.total_fornecedores)}.")
        linhas.append(
            "Fornecedores por regime: "
            + "; ".join(f"{_ROTULO_REGIME[r]}: {_texto_contagem(self.fornecedores_por_regime[r])}" for r in REGIMES)
            + "."
        )
        if self.compras_por_regime_pct is None:
            linhas.append("Participação nas compras por regime: não informada (sem percentual_compras nos fornecedores).")
        else:
            linhas.append(
                "Participação nas compras por regime: "
                + "; ".join(f"{_ROTULO_REGIME[r]}: {_texto_pct(self.compras_por_regime_pct[r])}" for r in REGIMES)
                + "."
            )
        linhas.append(
            "Pendências de cadastro: "
            + "; ".join(f"{_ROTULO_PENDENCIA[t]}: {self.pendencias[t]}" for t in npendencias.TIPOS)
            + "."
        )
        return "\n".join(linhas)


def _texto_contagem(c: Contagem) -> str:
    return c.replace("_", " ") if isinstance(c, str) else str(c)


def _texto_pct(valor: Decimal) -> str:
    return f"{valor:.2f}".replace(".", ",") + "%"


def _contagem(n: int, k: int) -> Contagem:
    return f"menos_de_{k}" if 0 < n < k else n


def k_minimo_configurado() -> int:
    """`PAINEL_REFERENCIA_RESUMO_K_MINIMO` (padrão 3; D003-09 ainda aberta)."""
    bruto = os.environ.get("PAINEL_REFERENCIA_RESUMO_K_MINIMO", "3").strip()
    if not bruto.isdigit() or int(bruto) < 1:
        raise ConfiguracaoInvalida("PAINEL_REFERENCIA_RESUMO_K_MINIMO precisa ser um inteiro maior que zero")
    return int(bruto)


def _montar(
    clientes: Iterable[ClientePublico],
    fornecedores: Iterable[Fornecedor],
    atualizado_em: datetime | date | None,
    k_minimo: int,
) -> ResumoReferencia:
    if k_minimo < 1:
        raise ValueError("k_minimo precisa ser maior que zero")
    clientes = list(clientes)
    fornecedores = list(fornecedores)
    por_esfera = Counter(c.esfera for c in clientes if c.esfera is not None)
    por_uf: dict[str, set[str]] = {}
    for c in clientes:
        if c.esfera is not None:
            por_uf.setdefault(c.uf, set()).add(c.esfera)
    por_regime = Counter(f.regime for f in fornecedores if f.regime is not None)
    compras: dict[str, Decimal] | None = None
    if any(f.percentual_compras is not None for f in fornecedores):  # D003-08: sem a coluna, só contagens
        compras = {r: Decimal(0) for r in REGIMES}
        for f in fornecedores:
            if f.percentual_compras is not None and f.regime is not None:
                compras[f.regime] += f.percentual_compras
        compras = {r: v.quantize(_CENTAVO) for r, v in compras.items()}
    if isinstance(atualizado_em, datetime):
        atualizado_em = tempo.para_local(atualizado_em).date()
    campos: dict[str, Any] = {
        "k_minimo": k_minimo,
        "atualizado_em": atualizado_em,
        "total_clientes": _contagem(len(clientes), k_minimo),
        "clientes_por_esfera": {e: _contagem(por_esfera.get(e, 0), k_minimo) for e in ESFERAS},
        "esferas_por_uf": {uf: tuple(e for e in ESFERAS if e in esf) for uf, esf in sorted(por_uf.items())},
        "total_fornecedores": _contagem(len(fornecedores), k_minimo),
        "fornecedores_por_regime": {r: _contagem(por_regime.get(r, 0), k_minimo) for r in REGIMES},
        "compras_por_regime_pct": compras,
        "pendencias": npendencias.contar(npendencias.calcular(clientes, fornecedores)),
    }
    provisorio = ResumoReferencia.model_validate({"versao": "0" * 64, **campos})
    canonico = json.dumps(
        provisorio.model_dump(mode="json", exclude={"versao"}), sort_keys=True, ensure_ascii=False, separators=(",", ":")
    )
    return provisorio.model_copy(update={"versao": hashlib.sha256(canonico.encode("utf-8")).hexdigest()})


def resumo_agregado(con: Any, fonte: FonteReferencia, k_minimo: int = 3) -> ResumoReferencia:
    """Resumo das tabelas vigentes lidas pela porta (o que a 004 e a 005 enviam à IA)."""
    situacao = fonte.situacao(con)
    return _montar(fonte.clientes_publicos(con), fonte.fornecedores(con), situacao.atualizado_em, k_minimo)


def resumo_da_diferenca(
    *,
    clientes: Iterable[ClientePublico] = (),
    fornecedores: Iterable[Fornecedor] = (),
    atualizado_em: datetime | date | None = None,
    k_minimo: int = 3,
) -> ResumoReferencia:
    """Mesma forma do resumo, sobre um recorte da comparação da proposta (incluídos, alterados ou ausentes).

    Usado para mostrar à administradora o efeito agregado da carga antes da aprovação (adendo, D003-01):
    nunca linhas, sempre contagens com a mesma supressão."""
    return _montar(clientes, fornecedores, atualizado_em, k_minimo)
