"""Camada 2 do filtro: LLM pelo `ServicoIA` + validação de domínio (spec 004 §5.2, plano 004 §7.1 a §7.3).

Entrada (D004-15): notícia vai só com o título e o resumo RSS (se houver nos metadados); ato oficial vai com o
título e os primeiros `camada2_caracteres_texto` caracteres do texto extraído. O contexto da ClearIT leva só os
temas, as exclusões, o texto do perfil e o **resumo agregado** das tabelas de referência (Princípio 4).

Validação (ADR-42), sempre contra o texto **enviado** (já mascarado, M2):
- qualquer elemento de `trechos` fora do texto → a saída inteira é rejeitada (`saida_invalida`, nova tentativa);
- tema fora do perfil ou com trecho não literal → só o tema cai (`descarte_ia`);
- alteração sem trecho literal → só a alteração cai e não eleva (CA004-17);
- `leiaute` já resolvido pelo diff (só sem gramática: `externo`/`fixo`) → descartado;
- schema v2 (20/12/2026): `manchete` e `impacto` validados por `manchete.validar` (números no título ou nos trechos
  citados); campo inválido vira null, sem derrubar a avaliação.

O modelo pydantic segue a versão de schema configurada para a tarefa (`MODELOS`): v1 continua legível.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field, replace

from painel.nucleo import texto as ntexto
from painel.nucleo.config import ConfiguracaoInvalida
from painel.nucleo.fila import FalhaTemporaria
from painel.relevancia import manchete as rmanchete
from painel.relevancia.config import ConfigRelevancia
from painel.relevancia.ia_modelos import SaidaRelevancia, SaidaRelevanciaV2
from painel.relevancia.tipos import PerfilRelevancia, Relevancia

log = logging.getLogger(__name__)
TAREFA = "relevancia_camada2"
MODELOS: dict[int, type[SaidaRelevancia] | type[SaidaRelevanciaV2]] = {1: SaidaRelevancia, 2: SaidaRelevanciaV2}


def modelo_da_tarefa(servico) -> type[SaidaRelevancia] | type[SaidaRelevanciaV2]:
    """Modelo da versão de schema configurada em `config/ia.yaml`; sem configuração legível, o mais novo."""
    try:
        versao = servico.tarefas.tarefa(TAREFA).schema_.versao
    except (AttributeError, ConfiguracaoInvalida):  # serviço de teste sem `tarefas`
        return MODELOS[max(MODELOS)]
    if versao not in MODELOS:
        raise ValueError(f"schema `relevancia` v{versao} sem modelo em camada2.MODELOS")
    return MODELOS[versao]


@dataclass(frozen=True)
class EntradaCamada2:
    item_id: str
    papel: str
    titulo: str
    resumo: str = ""  # ementa do ato ou resumo RSS da notícia
    paginas: tuple[str, ...] = ()
    tipo_item: str | None = None
    tributos: tuple[str, ...] = ()
    temas: tuple[str, ...] = ()
    leiaute_resolvido: bool = False  # diff de NT/tabela não vazio: `leiaute` já é alteração por regra
    sinais: tuple[str, ...] = ()  # ex.: reforço Zona Franca sem termo territorial (D004-03)


@dataclass(frozen=True)
class Descarte:
    campo: str  # trechos | temas | alteracoes
    valor: str | None
    trecho: str | None
    motivo: str  # trecho_nao_encontrado | tema_inexistente | alteracao_resolvida_por_regra


@dataclass(frozen=True)
class ResultadoCamada2:
    relevancia: Relevancia
    justificativa: str
    trechos: tuple[tuple[str, int | None], ...]
    temas: tuple[tuple[str, str, int | None], ...]  # código, trecho, página
    alteracoes: tuple[tuple[str, str, int | None], ...]  # tipo, trecho, página
    descartes: tuple[Descarte, ...] = ()
    ia_chamada_id: int | None = None
    prompt_versao: int | None = None
    schema_versao: int | None = None
    modelo: str | None = None
    adaptador: str | None = None
    texto_enviado: dict[str, str] = field(default_factory=dict)
    manchete: rmanchete.Manchete | None = None  # schema v2; None no v1

    @property
    def estrutural(self) -> bool:
        return bool(self.alteracoes)


class TrechoInventado(FalhaTemporaria):
    """Trecho de `trechos` que não está no texto enviado: rejeita a saída inteira (CA004-06)."""

    def __init__(self, detalhe: str, ia_chamada_id: int | None = None) -> None:
        super().__init__("saida_invalida", detalhe)
        self.ia_chamada_id = ia_chamada_id


# ---- montagem ---------------------------------------------------------------------------------


def texto_norma(e: EntradaCamada2, cfg: ConfigRelevancia) -> dict[str, str]:
    """D004-15. Complementar: só título + resumo; oficial: título + início do texto (ou a ementa, sem texto)."""
    if e.papel == "complementar":
        corpo = e.resumo or "(sem resumo na fonte)"
    else:
        corpo = "\n".join(e.paginas).strip()[: cfg.camada2_caracteres_texto] or e.resumo or "(sem texto extraído)"
    return {"titulo": e.titulo, "texto": corpo}


def contexto(e: EntradaCamada2, perfil: PerfilRelevancia, resumo_referencia: str) -> dict[str, str]:
    temas = "; ".join(f"{c}: {', '.join(p)}" for c, p in perfil.temas.items()) or "(nenhum)"
    nomes = perfil.nomes_exclusoes or {}
    exclusoes = "; ".join(nomes.get(c, c) for c in perfil.exclusoes) or "(nenhuma)"
    classificacao = (
        f"tipo {e.tipo_item or 'indefinido'}; tributos {', '.join(e.tributos) or 'nenhum'}; "
        f"temas {', '.join(e.temas) or 'nenhum'}"
    )
    sinais = list(e.sinais)
    if e.leiaute_resolvido:
        sinais.append("o diff da versão anterior já mostrou alteração de leiaute (resolvida por regra)")
    return {
        "perfil": perfil.texto_para_ia or "(sem texto do perfil)",
        "temas": temas,
        "exclusoes": exclusoes,
        "resumo_referencia": resumo_referencia or "Resumo agregado das tabelas de referência: indisponível.",
        "classificacao": classificacao,
        "sinais": "; ".join(sinais) or "nenhum",
        "papel": e.papel,
    }


def especializar(codigos_temas: frozenset[str], leiaute_resolvido: bool) -> Callable[[dict], dict]:
    """Enums dinâmicos (plano 004 §7.2): temas do perfil vigente; `leiaute` fora quando o diff já resolveu."""

    def aplicar(schema: dict) -> dict:
        if codigos_temas:
            schema["$defs"]["TemaRelevanciaIA"]["properties"]["codigo"] = {"enum": sorted(codigos_temas)}
        else:
            schema["properties"]["temas"]["maxItems"] = 0
        if leiaute_resolvido:
            tipo = schema["$defs"]["AlteracaoIA"]["properties"]["tipo"]
            tipo["enum"] = [t for t in tipo["enum"] if t != "leiaute"]
        return schema

    return aplicar


# ---- validação de domínio (pura) ----------------------------------------------------------------


def validar(
    saida: SaidaRelevancia | SaidaRelevanciaV2,
    texto_prova: str,
    *,
    titulo: str = "",
    paginas: tuple[str, ...] = (),
    codigos_temas: frozenset[str],
    leiaute_resolvido: bool,
    ia_chamada_id: int | None = None,
) -> ResultadoCamada2:
    def pagina(trecho: str) -> int | None:
        return ntexto.pagina_do_trecho(paginas, trecho) if paginas else None

    for t in saida.trechos:
        if not ntexto.contem_trecho(texto_prova, t):
            raise TrechoInventado("trecho da justificativa não está no texto enviado", ia_chamada_id)
    descartes: list[Descarte] = []
    temas: list[tuple[str, str, int | None]] = []
    for tm in saida.temas:
        if tm.codigo not in codigos_temas:
            log.warning("tema fora do perfil descartado", extra={"tema": tm.codigo})
            descartes.append(Descarte("temas", tm.codigo, tm.trecho, "tema_inexistente"))
        elif not ntexto.contem_trecho(texto_prova, tm.trecho):
            log.warning("tema sem trecho literal descartado", extra={"tema": tm.codigo})
            descartes.append(Descarte("temas", tm.codigo, tm.trecho, "trecho_nao_encontrado"))
        else:
            temas.append((tm.codigo, tm.trecho, pagina(tm.trecho)))
    alteracoes: list[tuple[str, str, int | None]] = []
    for alt in saida.alteracoes:
        if alt.tipo == "leiaute" and leiaute_resolvido:
            descartes.append(Descarte("alteracoes", alt.tipo, alt.trecho, "alteracao_resolvida_por_regra"))
        elif not ntexto.contem_trecho(texto_prova, alt.trecho):
            descartes.append(Descarte("alteracoes", alt.tipo, alt.trecho, "trecho_nao_encontrado"))  # CA004-17
        else:
            alteracoes.append((alt.tipo, alt.trecho, pagina(alt.trecho)))
    resumo = (
        rmanchete.validar(saida.manchete, saida.impacto, titulo=titulo, trechos=saida.trechos)
        if isinstance(saida, SaidaRelevanciaV2)
        else None
    )
    return ResultadoCamada2(
        relevancia=saida.relevancia,
        justificativa=saida.justificativa.strip(),
        trechos=tuple((t, pagina(t)) for t in saida.trechos),
        temas=tuple(temas),
        alteracoes=tuple(alteracoes),
        descartes=tuple(descartes),
        ia_chamada_id=ia_chamada_id,
        manchete=resumo,
    )


# ---- execução ---------------------------------------------------------------------------------


def executar(
    servico,
    e: EntradaCamada2,
    perfil: PerfilRelevancia,
    cfg: ConfigRelevancia,
    *,
    resumo_referencia: str,
    tentativa: int = 1,
) -> ResultadoCamada2:
    """Chama o LLM fora de transação. Saída fora do schema ou com trecho inventado → `FalhaTemporaria`."""
    saida = servico.executar(
        TAREFA,
        texto_norma=texto_norma(e, cfg),
        contexto=contexto(e, perfil, resumo_referencia),
        Modelo=modelo_da_tarefa(servico),
        especializar=especializar(perfil.codigos_temas, e.leiaute_resolvido),
        tentativa=tentativa,
    )
    titulo = saida.texto_enviado.get("titulo", "")
    prova = titulo + "\n" + saida.texto_enviado.get("texto", "")
    r = validar(
        saida.dados,
        prova,
        titulo=titulo,
        paginas=e.paginas,
        codigos_temas=perfil.codigos_temas,
        leiaute_resolvido=e.leiaute_resolvido,
        ia_chamada_id=saida.ia_chamada_id,
    )
    return replace(
        r,
        prompt_versao=saida.prompt_versao,
        schema_versao=saida.schema_versao,
        modelo=saida.modelo,
        adaptador=saida.adaptador,
        texto_enviado=dict(saida.texto_enviado),
    )
