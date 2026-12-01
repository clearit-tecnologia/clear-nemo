"""Registro `diagnostico_registro` v1 = saída validada + campos calculados por código (plano 005 §7.2 e §7.3
etapas 7 a 12). Função pura: a mesma montagem serve à IA e (depois) à nova versão humana da 006.

Calculado aqui, nunca pela IA (Princípio 2): `prazo_sugerido_data` de cada ação, ação da RN19 em
`o_que_fazer[0]`, prioridade (matriz), esforço do diagnóstico, `requer_juridico` final, `destaque_contrato`,
`baixa_confianca`, `vigencia_pendente` e o briefing (campos do diff e prazos).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from painel.diagnostico import briefing as nbriefing
from painel.diagnostico.configuracao import ConfigDiagnostico
from painel.diagnostico.regras import juridico, prazos, prioridade, rn19
from painel.diagnostico.regras.juridico import Divergencia
from painel.diagnostico.validacao import ResultadoValidacao

VERSAO_REGISTRO = 1


@dataclass(frozen=True)
class ContextoRegras:
    tipo_item: str | None
    titulo: str
    nt_numero: str | None
    nt_versao: str | None
    datas: Mapping[str, date]  # tipo_data → data (a menor de cada tipo)
    hoje: date  # data de geração em São Paulo
    campos_diff: Sequence[nbriefing.CampoAfetado] = ()


@dataclass(frozen=True)
class Registro:
    conteudo: dict[str, Any]
    colunas: dict[str, Any]
    divergencias: list[Divergencia] = field(default_factory=list)


def montar(r: ResultadoValidacao, c: ContextoRegras, cfg: ConfigDiagnostico) -> Registro:
    if not r.valida or r.saida is None:
        raise ValueError("só uma saída válida vira registro")
    s = r.saida
    divergencias: list[Divergencia] = []

    ref = prazos.data_referencia(c.tipo_item, c.datas)
    acoes: list[dict[str, Any]] = []
    acao19 = rn19.calcular(
        tipo_item=c.tipo_item,
        nt_numero=c.nt_numero,
        nt_versao=c.nt_versao,
        producao=c.datas.get("producao"),
        hoje=c.hoje,
        dias_antes=cfg.rn19.dias_antes,
        esforco=cfg.rn19.esforco,
    )
    if acao19 is not None:
        acoes.append(acao19.como_registro())  # D006-09: sempre o_que_fazer[0]
        if not any(a.area_sugerida == "fornecedor_sistema" for a in s.o_que_fazer):
            divergencias.append(Divergencia("acao_rn19", "ausente", "incluida", "rn19"))
    for a in s.o_que_fazer:
        d = prazos.prazo_data(ref.data, a.prazo_sugerido_dias_da_vigencia)
        acoes.append(
            {
                "acao": a.acao,
                "prazo_sugerido_dias_da_vigencia": a.prazo_sugerido_dias_da_vigencia,
                "prazo_sugerido_data": d.isoformat() if d else None,
                "area_sugerida": a.area_sugerida,
                "esforco": a.esforco,
                "origem": "ia",
                "prazo_esgotado": False,
            }
        )

    prio = prioridade.calcular(
        data_ref=ref.data,
        tipo_data=ref.tipo,
        hoje=c.hoje,
        esforcos=[a["esforco"] for a in acoes],
        corte_alta=cfg.urgencia_dias.alta,
        corte_media=cfg.urgencia_dias.media,
        matriz=cfg.matriz,
    )

    jur = juridico.avaliar(
        [juridico.Contorno(x.alternativa, x.riscos, tuple(x.envolve)) for x in s.como_contornar],
        ia_requer=s.requer_juridico,
        ia_justificativa=s.justificativa_juridico,
        termos={k: tuple(v) for k, v in cfg.juridico_termos.termos.items()},
    )
    divergencias += jur.divergencias

    bia = s.briefing_fornecedor_sistema
    brief, div_brief = nbriefing.montar(
        tipo_item=c.tipo_item,
        titulo=c.titulo,
        nt_numero=c.nt_numero,
        nt_versao=c.nt_versao,
        o_que_mudou_ia=bia.o_que_mudou if bia else None,
        campos_ia=[
            nbriefing.CampoAfetado(x.chave, x.operacao, x.antes, x.depois) for x in (bia.campos_afetados if bia else ())
        ],
        campos_diff=c.campos_diff,
        homologacao=c.datas.get("homologacao"),
        producao=c.datas.get("producao"),
        exigido_rn19=acao19 is not None,
    )
    divergencias += div_brief

    baixa = s.confianca < cfg.limiar_baixa_confianca
    conteudo: dict[str, Any] = {
        "versao_registro": VERSAO_REGISTRO,
        "efeito": s.efeito,
        "pendencias_avaliacao": list(s.pendencias_avaliacao),
        "como_afeta": s.como_afeta,
        "o_que_fazer": acoes,
        "como_contornar": [
            {"alternativa": x.alternativa, "riscos": x.riscos, "envolve": list(x.envolve)} for x in s.como_contornar
        ],
        "prioridade": {
            "nivel": prio.nivel,
            "urgencia": prio.urgencia,
            "esforco": prio.esforco,
            "justificativa": prio.justificativa,
            "data_referencia": ref.data.isoformat() if ref.data else None,
            "data_referencia_tipo": ref.tipo,
            "dias": prio.dias,
        },
        "fundamento": [f.como_registro() for f in r.fundamentos],
        "confianca": s.confianca,
        "baixa_confianca": baixa,
        "requer_juridico": jur.requer,
        "juridico": {
            "origem": jur.origem,
            "motivos": list(jur.motivos),
            "termos": list(jur.termos),
            "sugestao_ia": s.requer_juridico,
            "justificativa_ia": s.justificativa_juridico,
            "termos_versao": cfg.juridico_termos.versao,
        },
        "destaque_contrato": jur.destaque_contrato,
        "vigencia_pendente": ref.pendente,
        "briefing": brief.como_registro() if brief else None,
        "beneficios_afetados": [
            {"beneficio_id": b.beneficio_id, "status_sugerido": b.status_sugerido, "trecho": b.trecho}
            for b in r.beneficios
        ],
        "rn19": {
            "aplicada": acao19 is not None,
            "prazo_esgotado": bool(acao19 and acao19.prazo_esgotado),
        },
    }
    colunas = {
        "efeito": s.efeito,
        "nivel": prio.nivel,
        "urgencia": prio.urgencia,
        "esforco": prio.esforco,
        "confianca": round(s.confianca, 3),
        "baixa_confianca": baixa,
        "requer_juridico": jur.requer,
        "requer_juridico_origem": jur.origem,
        "destaque_contrato": jur.destaque_contrato,
        "vigencia_pendente": ref.pendente,
        "data_referencia": ref.data,
        "rn19_aplicada": acao19 is not None,
        "rn19_prazo_esgotado": bool(acao19 and acao19.prazo_esgotado),
        "tem_briefing": brief is not None,
        "briefing_prazo_pendente": bool(brief and brief.prazo_pendente),
    }
    return Registro(conteudo, colunas, divergencias)
