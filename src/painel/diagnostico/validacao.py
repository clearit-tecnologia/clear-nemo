"""Validação P2 da saída do diagnóstico (plano 005 §7.3 etapas 1 a 6; CA005-04, 05, 06, 15, 18, 19).

Ordem: schema → `a_avaliar` ↔ pendências → fundamento citável (item da lista, fonte oficial, `contem_trecho`) →
detector de R$ e percentual → trechos de benefício. A saída nunca é consertada (Princípio 2): ou passa inteira
(só trechos que não conferem são **removidos** e registrados), ou é descartada com um motivo.

- Trecho de fundamento que não aparece no texto do item: removido (escopo `fundamento`); sem fundamento
  restante, a saída é descartada (`trecho_inexistente`; `sem_fundamento` se veio vazia).
- Item fora da lista de citáveis (`item_nao_citavel`) ou de fonte complementar (`fonte_complementar`): descarta.
- Sugestão de benefício com trecho que não confere ou código fora do Mapa: só a sugestão é removida.

Módulo puro: recebe os textos já carregados (e mascarados, M2) e não acessa banco. Mensagens em pt-BR servem à
nova versão humana (006) e ao log; nunca repetem a saída inteira.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from painel.diagnostico.ia_modelos import BeneficioAfetadoIA, SaidaDiagnostico
from painel.diagnostico.regras import monetario
from painel.nucleo import texto as ntexto

VERSAO = "validacao-1"

MENSAGENS = {
    "saida_invalida": "A saída não segue o schema do diagnóstico.",
    "a_avaliar_sem_pendencia": "Efeito “a avaliar” exige dizer o que falta em pendências (RN12).",
    "pendencia_sem_a_avaliar": "Pendências de avaliação só existem com o efeito “a avaliar”.",
    "sem_fundamento": "Diagnóstico sem fundamento é descartado (RN13).",
    "trecho_inexistente": "Nenhum trecho do fundamento aparece literalmente no texto citado (RN13).",
    "item_nao_citavel": "O fundamento cita um item fora da lista de itens citáveis.",
    "fonte_complementar": "O fundamento cita fonte complementar; só fonte oficial fundamenta (Princípio 1).",
    "valor_monetario": "Texto com valor em R$ ou “reais”: a IA não calcula valores (Princípio 2).",
    "percentual_fora_do_fundamento": (
        "Percentual fora de citação literal do fundamento (só em “como afeta”, entre aspas; D005-05)."
    ),
}


@dataclass(frozen=True)
class ItemCitavel:
    item_id: str
    papel: str  # oficial | complementar (papel da fonte; nunca inferido)
    titulo: str
    texto: str  # texto completo extraído, já mascarado como foi ao LLM (M2)
    fonte_codigo: str
    documento_versao_id: int | None = None
    paginas: tuple[str, ...] = ()


@dataclass(frozen=True)
class Descarte:
    escopo: str  # saida | fundamento | beneficio
    motivo: str
    detalhe: str | None = None


@dataclass(frozen=True)
class FundamentoValido:
    ordem: int
    item_id: str
    trecho: str
    pagina: int | None
    fonte_codigo: str
    documento_versao_id: int | None
    papel: str = "oficial"

    def como_registro(self) -> dict[str, Any]:
        return {
            "ordem": self.ordem,
            "item_id": self.item_id,
            "trecho": self.trecho,
            "pagina": self.pagina,
            "fonte": self.fonte_codigo,
            "documento_versao_id": self.documento_versao_id,
        }


@dataclass
class ResultadoValidacao:
    saida: SaidaDiagnostico | None
    fundamentos: list[FundamentoValido] = field(default_factory=list)
    beneficios: list[BeneficioAfetadoIA] = field(default_factory=list)
    descartes: list[Descarte] = field(default_factory=list)  # parciais (trechos) e, se houver, o da saída
    motivo: str | None = None  # motivo do descarte da saída inteira

    @property
    def valida(self) -> bool:
        return self.motivo is None

    @property
    def mensagens(self) -> list[str]:
        return [MENSAGENS.get(d.motivo, d.motivo) + (f" ({d.detalhe})" if d.detalhe else "") for d in self.descartes]

    def _descartar(self, motivo: str, detalhe: str | None = None) -> ResultadoValidacao:
        self.motivo = motivo
        self.descartes.append(Descarte("saida", motivo, detalhe))
        return self


def textos_gerados(s: SaidaDiagnostico) -> list[tuple[str, str]]:
    """(campo, texto) de todo texto escrito pela IA, exceto os trechos citados (fundamento e benefício)."""
    textos = [("como_afeta", s.como_afeta)]
    textos += [(f"pendencias_avaliacao[{i}]", p) for i, p in enumerate(s.pendencias_avaliacao)]
    for i, a in enumerate(s.o_que_fazer):
        textos.append((f"o_que_fazer[{i}].acao", a.acao))
    for i, c in enumerate(s.como_contornar):
        textos += [(f"como_contornar[{i}].alternativa", c.alternativa), (f"como_contornar[{i}].riscos", c.riscos)]
    if s.justificativa_juridico:
        textos.append(("justificativa_juridico", s.justificativa_juridico))
    b = s.briefing_fornecedor_sistema
    if b is not None:
        textos.append(("briefing.o_que_mudou", b.o_que_mudou))
        for i, c in enumerate(b.campos_afetados):
            textos += [
                (f"briefing.campos_afetados[{i}].{k}", v)
                for k, v in (("chave", c.chave), ("antes", c.antes), ("depois", c.depois))
                if v
            ]
    return textos


def validar(
    dados: SaidaDiagnostico | dict[str, Any] | str,
    citaveis: Mapping[str, ItemCitavel],
    *,
    beneficios_validos: Collection[str] = (),
) -> ResultadoValidacao:
    # 1. schema (no caminho da IA o ServicoIA já validou; aqui vale para contrato e versão humana)
    if isinstance(dados, SaidaDiagnostico):
        s = dados
    else:
        try:
            s = (
                SaidaDiagnostico.model_validate_json(dados)
                if isinstance(dados, str)
                else SaidaDiagnostico.model_validate(dados)
            )
        except ValidationError as erro:
            locais = sorted({".".join(str(p) for p in e["loc"]) or "(raiz)" for e in erro.errors()})
            return ResultadoValidacao(None)._descartar("saida_invalida", "campos: " + ", ".join(locais[:5]))
    r = ResultadoValidacao(s)

    # 2. a_avaliar ↔ pendências (RN12)
    pendencias = [p for p in s.pendencias_avaliacao if p.strip()]
    if s.efeito == "a_avaliar" and not pendencias:
        return r._descartar("a_avaliar_sem_pendencia")
    if s.efeito != "a_avaliar" and s.pendencias_avaliacao:
        return r._descartar("pendencia_sem_a_avaliar", f"efeito {s.efeito}")

    # 3. fundamento citável: lista, papel oficial e trecho literal
    if not s.fundamento:
        return r._descartar("sem_fundamento")
    for i, f in enumerate(s.fundamento):
        item = citaveis.get(f.item_id)
        if item is None:
            return r._descartar("item_nao_citavel", f"fundamento[{i}]")
        if item.papel != "oficial":
            return r._descartar("fonte_complementar", f"fundamento[{i}]")
    for i, f in enumerate(s.fundamento):
        item = citaveis[f.item_id]
        if not ntexto.contem_trecho(item.texto, f.trecho):
            r.descartes.append(Descarte("fundamento", "trecho_inexistente", f"fundamento[{i}]"))
            continue
        r.fundamentos.append(
            FundamentoValido(
                ordem=len(r.fundamentos) + 1,
                item_id=item.item_id,
                trecho=f.trecho,
                pagina=ntexto.pagina_do_trecho(item.paginas, f.trecho) if item.paginas else None,
                fonte_codigo=item.fonte_codigo,
                documento_versao_id=item.documento_versao_id,
            )
        )
    if not r.fundamentos:
        return r._descartar("trecho_inexistente", "nenhum trecho do fundamento confere")

    # 4. detector monetário e de percentual (D005-05), sobre todo texto gerado fora dos trechos citados
    trechos = [f.trecho for f in r.fundamentos]
    for campo, texto in textos_gerados(s):
        literal = monetario.valor_monetario(texto)
        if literal:
            return r._descartar("valor_monetario", f"{campo}: {literal}")
        pct = monetario.percentual_fora_do_fundamento(texto, trechos, permite_citacao=campo == "como_afeta")
        if pct:
            return r._descartar("percentual_fora_do_fundamento", f"{campo}: {pct}")

    # 5. sugestões de benefício: código do Mapa e trecho literal em algum item citável oficial
    oficiais = [c for c in citaveis.values() if c.papel == "oficial"]
    for i, b in enumerate(s.beneficios_afetados):
        if b.beneficio_id not in beneficios_validos:
            r.descartes.append(Descarte("beneficio", "beneficio_inexistente", f"beneficios_afetados[{i}]"))
        elif not any(ntexto.contem_trecho(c.texto, b.trecho) for c in oficiais):
            r.descartes.append(Descarte("beneficio", "trecho_inexistente", f"beneficios_afetados[{i}]"))
        else:
            r.beneficios.append(b)
    return r
