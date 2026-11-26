"""Resumo agregado das tabelas de referência para a IA e para a proposta de carga (Princípio 4; ADR-29).

O modelo não tem campo de texto livre: as chaves são enums (esfera, UF, regime, tipo de pendência) e os
valores são inteiros, as marcas `menos_de_<k>` e `entre_<a>_e_<b>` ou percentuais. `como_texto()` é
determinístico e `versao` é o SHA-256 do JSON canônico, gravado por quem consome (004, 005).

Supressão (D003-09, k = 3 por padrão e nunca menor que 3; auditoria de segurança/LGPD de 26/11/2026):

- células elementares: clientes por esfera + clientes sem esfera; fornecedores por regime + fornecedores sem
  regime (esta não é publicada sozinha). Contagem entre 1 e k−1 é **sensível**; zero continua zero;
- todo número publicado é a soma de um conjunto de células elementares (`_agregado`): exato se nenhuma é
  sensível; senão, só o intervalo que já se deduz das demais (`menos_de_<k>` para uma célula,
  `entre_<a>_e_<b>` para somas). Assim qualquer valor de 1 a k−1 numa célula sensível continua coerente com
  tudo o que foi publicado (totais e pendências incluídos), e nenhuma célula se reconstrói por subtração;
- presença de esfera numa UF só com contagem UF × esfera ≥ k; percentual de compras só de regime com ≥ k.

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
Intervalo = Annotated[str, StringConstraints(pattern=r"^entre_[0-9]+_e_[1-9][0-9]*$")]
Contagem = int | Faixa | Intervalo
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
K_MINIMO_PISO = 3  # com k = 2, `menos_de_2` seria o próprio valor (1): não há supressão abaixo disso


class ResumoReferencia(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    versao: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
    k_minimo: int = Field(ge=K_MINIMO_PISO)
    atualizado_em: date | None
    total_clientes: Contagem
    clientes_por_esfera: dict[Esfera, Contagem]
    esferas_por_uf: dict[UF, tuple[Esfera, ...]]
    total_fornecedores: Contagem
    fornecedores_por_regime: dict[Regime, Contagem]
    compras_por_regime_pct: dict[Regime, Percentual] | None
    pendencias: dict[TipoPendencia, Contagem]

    def como_texto(self) -> str:
        """Texto pt-BR determinístico para prompts e para a tela da proposta."""
        k = self.k_minimo
        linhas = [
            "Resumo agregado das tabelas de referência da ClearIT (sem dados individuais; "
            f'quantidades entre 1 e {k - 1} aparecem como "menos de {k}"; totais que as incluem, como faixa).'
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
        elif not self.compras_por_regime_pct:
            linhas.append(f"Participação nas compras por regime: omitida (nenhum regime com pelo menos {k} fornecedores).")
        else:
            linhas.append(
                "Participação nas compras por regime: "
                + "; ".join(
                    f"{_ROTULO_REGIME[r]}: {_texto_pct(self.compras_por_regime_pct[r])}"
                    for r in REGIMES
                    if r in self.compras_por_regime_pct
                )
                + f" (regimes com menos de {k} fornecedores omitidos)."
            )
        linhas.append(
            "Pendências de cadastro: "
            + "; ".join(f"{_ROTULO_PENDENCIA[t]}: {_texto_contagem(self.pendencias[t])}" for t in npendencias.TIPOS)
            + "."
        )
        return "\n".join(linhas)


def _texto_contagem(c: Contagem) -> str:
    return c.replace("_", " ") if isinstance(c, str) else str(c)  # "menos de 3", "entre 7 e 10"


def _texto_pct(valor: Decimal) -> str:
    return f"{valor:.2f}".replace(".", ",") + "%"


def _agregado(celulas: Iterable[int], k: int) -> Contagem:
    """Soma publicada de células elementares, com supressão complementar.

    Sem célula sensível (1 ≤ n < k), a soma é exata. Com s células sensíveis e soma E das demais, publica só
    [E + s, E + s·(k−1)], que já se deduz das marcas das próprias células: o número publicado não acrescenta
    informação sobre nenhuma célula sensível (cada uma continua podendo ser qualquer valor de 1 a k−1)."""
    exatas = 0
    sensiveis = 0
    for n in celulas:
        if 0 < n < k:
            sensiveis += 1
        else:
            exatas += n
    if sensiveis == 0:
        return exatas
    if exatas == 0 and sensiveis == 1:
        return f"menos_de_{k}"
    return f"entre_{exatas + sensiveis}_e_{exatas + sensiveis * (k - 1)}"


def k_minimo_configurado() -> int:
    """`PAINEL_REFERENCIA_RESUMO_K_MINIMO` (padrão 3, mínimo 3; D003-09 ainda aberta)."""
    bruto = os.environ.get("PAINEL_REFERENCIA_RESUMO_K_MINIMO", "3").strip()
    if not bruto.isdigit() or int(bruto) < K_MINIMO_PISO:
        raise ConfiguracaoInvalida(
            f"PAINEL_REFERENCIA_RESUMO_K_MINIMO precisa ser um inteiro maior ou igual a {K_MINIMO_PISO}"
        )
    return int(bruto)


def _montar(
    clientes: Iterable[ClientePublico],
    fornecedores: Iterable[Fornecedor],
    atualizado_em: datetime | date | None,
    k_minimo: int,
) -> ResumoReferencia:
    if k_minimo < K_MINIMO_PISO:
        raise ValueError(f"k_minimo precisa ser pelo menos {K_MINIMO_PISO}")
    k = k_minimo
    clientes = list(clientes)
    fornecedores = list(fornecedores)
    por_esfera = Counter(c.esfera for c in clientes)  # chave None = sem esfera (pendência)
    # Mitigação provisória até a D003-09 ser decidida: a presença de uma esfera numa UF só aparece com pelo
    # menos k clientes daquela esfera naquela UF; UF × esfera com 1 a k−1 clientes não aparece (nem a UF, se
    # ficar vazia). Assim a presença nunca revela uma célula pequena.
    por_uf_esfera = Counter((c.uf, c.esfera) for c in clientes if c.esfera is not None)
    por_uf: dict[str, set[str]] = {}
    for (uf, esfera), n in por_uf_esfera.items():
        if n >= k:
            por_uf.setdefault(uf, set()).add(esfera)
    por_regime = Counter(f.regime for f in fornecedores)  # chave None = sem regime (pendência)
    compras: dict[str, Decimal] | None = None
    if any(f.percentual_compras is not None for f in fornecedores):  # D003-08: sem a coluna, só contagens
        somas = {r: Decimal(0) for r in REGIMES}
        for f in fornecedores:
            if f.percentual_compras is not None and f.regime is not None:
                somas[f.regime] += f.percentual_compras
        # regime com menos de k fornecedores: o percentual seria o de poucos fornecedores identificáveis
        compras = {r: v.quantize(_CENTAVO) for r, v in somas.items() if por_regime.get(r, 0) >= k}
    if isinstance(atualizado_em, datetime):
        atualizado_em = tempo.para_local(atualizado_em).date()
    campos: dict[str, Any] = {
        "k_minimo": k_minimo,
        "atualizado_em": atualizado_em,
        "total_clientes": _agregado([*(por_esfera.get(e, 0) for e in ESFERAS), por_esfera.get(None, 0)], k),
        "clientes_por_esfera": {e: _agregado([por_esfera.get(e, 0)], k) for e in ESFERAS},
        "esferas_por_uf": {uf: tuple(e for e in ESFERAS if e in esf) for uf, esf in sorted(por_uf.items())},
        "total_fornecedores": _agregado([*(por_regime.get(r, 0) for r in REGIMES), por_regime.get(None, 0)], k),
        "fornecedores_por_regime": {r: _agregado([por_regime.get(r, 0)], k) for r in REGIMES},
        "compras_por_regime_pct": compras,
        "pendencias": {
            "cliente_sem_esfera": _agregado([por_esfera.get(None, 0)], k),
            # DESCONHECIDO + sem regime: a célula "sem regime" não aparece sozinha e não sai de pendência − DESCONHECIDO
            "fornecedor_regime_desconhecido": _agregado([por_regime.get("DESCONHECIDO", 0), por_regime.get(None, 0)], k),
        },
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
