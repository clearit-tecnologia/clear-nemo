"""Saída estruturada do pré-diagnóstico (schema `diagnostico` v1, plano 005 §7.2, ADR-17 e ADR-51).

O JSON Schema em `recursos_ia/schemas/diagnostico/v1.json` é gerado deste modelo
(`python -m painel.diagnostico.ia_modelos`); um teste de contrato garante que os dois são iguais.

O que a IA **não** decide fica fora do schema e é calculado por código (Princípio 2): datas dos prazos,
urgência, nível de prioridade, esforço do diagnóstico (o maior entre as ações, D006-10), `requer_juridico`
final, ação da RN19 e prazos do briefing. Nenhum campo de valor monetário.

`fundamento` declara `minItems: 1` para a gramática, mas o modelo aceita lista vazia: assim a saída sem
fundamento chega à validação de domínio e vira `descarte` com `sem_fundamento` (CA005-04), em vez de se perder
como "saída inválida".
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Efeito = Literal["positivo", "negativo", "neutro", "misto", "a_avaliar"]
Area = Literal["fiscal", "fornecedor_sistema", "juridico", "contratos_e_precos", "comercial", "ti", "outra"]
Esforco = Literal["baixo", "medio", "alto"]
Envolve = Literal[
    "aditivo_contratual",
    "revisao_preco_contrato_publico",
    "licitacao",
    "contrato",
    "estrutura_societaria",
    "litigio",
]
StatusBeneficio = Literal["mantido", "alterado", "extinto", "substituido", "em_duvida"]
Operacao = Literal["incluido", "removido", "alterado"]

ARQUIVO_SCHEMA = Path(__file__).resolve().parent.parent / "recursos_ia" / "schemas" / "diagnostico" / "v1.json"


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class AcaoIA(_Base):
    acao: str = Field(max_length=300)
    prazo_sugerido_dias_da_vigencia: int | None = Field(ge=-365, le=365)  # relativo à data de referência
    area_sugerida: Area
    esforco: Esforco  # D006-10: obrigatório por ação já no v1


class ContornoIA(_Base):
    alternativa: str = Field(max_length=500)
    riscos: str = Field(max_length=500)
    envolve: list[Envolve] = Field(max_length=6)


class FundamentoIA(_Base):
    item_id: str = Field(max_length=36)  # enum dos itens citáveis, aplicado na especialização
    trecho: str = Field(max_length=400)


class CampoAfetadoIA(_Base):
    chave: str = Field(max_length=120)
    operacao: Operacao
    antes: str | None = Field(max_length=200)
    depois: str | None = Field(max_length=200)


class BriefingIA(_Base):
    o_que_mudou: str = Field(max_length=800)
    campos_afetados: list[CampoAfetadoIA] = Field(max_length=20)  # fixado vazio quando há diff de NT (CA005-09)


class BeneficioAfetadoIA(_Base):
    beneficio_id: str = Field(max_length=80)  # enum do Mapa vigente, aplicado na especialização
    status_sugerido: StatusBeneficio
    trecho: str = Field(max_length=400)


class SaidaDiagnostico(_Base):
    efeito: Efeito
    pendencias_avaliacao: list[str] = Field(max_length=5)
    como_afeta: str = Field(max_length=1500)
    o_que_fazer: list[AcaoIA] = Field(max_length=6)
    como_contornar: list[ContornoIA] = Field(max_length=4)
    fundamento: list[FundamentoIA] = Field(max_length=6, json_schema_extra={"minItems": 1})
    confianca: float = Field(ge=0, le=1)
    requer_juridico: bool
    justificativa_juridico: str | None = Field(max_length=300)
    briefing_fornecedor_sistema: BriefingIA | None
    beneficios_afetados: list[BeneficioAfetadoIA] = Field(max_length=5)


def schema_json() -> dict:
    return SaidaDiagnostico.model_json_schema()


def gravar_schema(destino: Path = ARQUIVO_SCHEMA) -> Path:
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(json.dumps(schema_json(), ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return destino


if __name__ == "__main__":
    print(gravar_schema(Path(sys.argv[1]) if len(sys.argv) > 1 else ARQUIVO_SCHEMA))
