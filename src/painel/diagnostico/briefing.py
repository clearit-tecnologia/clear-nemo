"""Briefing ao fornecedor do sistema fiscal (RF26, CA005-09, CA005-10; plano 005 §7.4, D005-11).

- Nota técnica com diff não vazio: `campos_afetados` vêm do diff da 002 (código); a IA contribui só com
  `o_que_mudou`. Se a IA devolver `null`, o código gera o briefing assim mesmo e registra a divergência.
- Demais itens: vale o briefing da IA, ou `None` (sem efeito em sistema).
- Prazos de homologação e produção vêm das datas tipadas da 002. Em NT, data ausente aparece como
  "não informado na NT" e marca `prazo_pendente` (o sistema nunca estima).
- `texto_pronto`: template pt-BR, datas dd/mm/aaaa. O sistema não envia nada (o fiscal envia fora do painel).
"""

from __future__ import annotations

import string
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from painel.diagnostico.regras.juridico import Divergencia
from painel.diagnostico.regras.prazos import TIPO_NT
from painel.nucleo.tempo import formatar_data

NAO_INFORMADO = "não informado na NT"
NAO_SE_APLICA = "não se aplica"
ROTULO_OPERACAO = {"incluido": "incluído", "removido": "removido", "alterado": "alterado"}

_TEMPLATE = string.Template(
    """Assunto: Adequação do sistema fiscal: $titulo

Prezados,

Informamos uma mudança normativa que afeta o sistema fiscal (backoffice/emissor) usado pela ClearIT.

Norma: $norma
O que mudou: $o_que_mudou

Campos e regras afetados:
$campos

Prazos:
- Homologação: $homologacao
- Produção: $producao

Pedimos que confirmem o planejamento da adequação e a data prevista de liberação.

Atenciosamente,
Time fiscal da ClearIT"""
)


@dataclass(frozen=True)
class CampoAfetado:
    chave: str
    operacao: str  # incluido | removido | alterado
    antes: str | None
    depois: str | None

    def como_registro(self) -> dict:
        return {"chave": self.chave, "operacao": self.operacao, "antes": self.antes, "depois": self.depois}


@dataclass(frozen=True)
class Briefing:
    o_que_mudou: str
    campos_afetados: tuple[CampoAfetado, ...]
    campos_origem: str  # diff_nt | ia | rn19 (gerado por código, sem campos)
    homologacao: date | None
    producao: date | None
    e_nt: bool
    texto_pronto: str

    @property
    def prazo_pendente(self) -> bool:
        return self.e_nt and (self.homologacao is None or self.producao is None)

    def como_registro(self) -> dict:
        return {
            "o_que_mudou": self.o_que_mudou,
            "campos_afetados": [c.como_registro() for c in self.campos_afetados],
            "campos_origem": self.campos_origem,
            "prazo": {
                "homologacao": self.homologacao.isoformat() if self.homologacao else None,
                "producao": self.producao.isoformat() if self.producao else None,
            },
            "prazo_pendente": self.prazo_pendente,
            "texto_pronto": self.texto_pronto,
        }


def texto_prazo(d: date | None, e_nt: bool) -> str:
    if d is not None:
        return formatar_data(d)
    return NAO_INFORMADO if e_nt else NAO_SE_APLICA


def _linha_campo(c: CampoAfetado) -> str:
    op = ROTULO_OPERACAO.get(c.operacao, c.operacao)
    if c.operacao == "alterado" and (c.antes or c.depois):
        return f"- {c.chave} ({op}): de “{c.antes or '—'}” para “{c.depois or '—'}”"
    valor = c.depois if c.operacao == "incluido" else c.antes
    return f"- {c.chave} ({op})" + (f": “{valor}”" if valor else "")


def renderizar(
    *,
    titulo: str,
    norma: str,
    o_que_mudou: str,
    campos: Sequence[CampoAfetado],
    homologacao: date | None,
    producao: date | None,
    e_nt: bool,
) -> str:
    return _TEMPLATE.substitute(
        titulo=titulo,
        norma=norma,
        o_que_mudou=o_que_mudou,
        campos="\n".join(_linha_campo(c) for c in campos) or "- Nenhum campo listado.",
        homologacao=texto_prazo(homologacao, e_nt),
        producao=texto_prazo(producao, e_nt),
    )


def montar(
    *,
    tipo_item: str | None,
    titulo: str,
    nt_numero: str | None,
    nt_versao: str | None,
    o_que_mudou_ia: str | None,
    campos_ia: Sequence[CampoAfetado],
    campos_diff: Sequence[CampoAfetado],
    homologacao: date | None,
    producao: date | None,
    exigido_rn19: bool = False,
) -> tuple[Briefing | None, list[Divergencia]]:
    """`exigido_rn19`: a ação da RN19 leva o briefing anexado; em NT com produção ele existe mesmo sem diff."""
    e_nt = tipo_item == TIPO_NT
    divergencias: list[Divergencia] = []
    if e_nt and (campos_diff or exigido_rn19):
        campos, origem = (tuple(campos_diff), "diff_nt") if campos_diff else (tuple(campos_ia), "ia")
        if o_que_mudou_ia is None:
            if campos_diff:
                o_que_mudou = (
                    f"Nova versão da nota técnica com {len(campos_diff)} campo(s) ou regra(s) alterado(s), "
                    "listados abaixo."
                )
            else:
                o_que_mudou = "Nota técnica com data de produção; confirmar os ajustes necessários no sistema fiscal."
                origem = "rn19"
            divergencias.append(Divergencia("briefing", "null", "gerado", "briefing_nt_diff"))
        else:
            o_que_mudou = o_que_mudou_ia
    elif o_que_mudou_ia is not None:
        campos, origem, o_que_mudou = tuple(campos_ia), "ia", o_que_mudou_ia
    else:
        return None, divergencias
    norma = titulo
    if e_nt and nt_numero:
        norma += f" (NT {nt_numero}" + (f", versão {nt_versao})" if nt_versao else ")")
    texto = renderizar(
        titulo=titulo,
        norma=norma,
        o_que_mudou=o_que_mudou,
        campos=campos,
        homologacao=homologacao if e_nt else None,
        producao=producao if e_nt else None,
        e_nt=e_nt,
    )
    return (
        Briefing(
            o_que_mudou=o_que_mudou,
            campos_afetados=campos,
            campos_origem=origem,
            homologacao=homologacao if e_nt else None,
            producao=producao if e_nt else None,
            e_nt=e_nt,
            texto_pronto=texto,
        ),
        divergencias,
    )
