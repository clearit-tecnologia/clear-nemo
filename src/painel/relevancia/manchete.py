"""Manchete e impacto do item no feed, escritos pela IA (PRESUMIDO(fis-d004-manchete-ia), 20/12/2026).

Antes de abrir o item, o feed mostra por que ele importa: uma `manchete` (até `MAX_MANCHETE` caracteres, fato e
efeito para a ClearIT) e o `impacto` (1 ou 2 frases). A tela rotula como "Resumo gerado pela IA" (`ORIGEM`).

Duas origens, a mesma validação (`validar`):
- `camada2`: os dois campos vêm na saída da camada 2 (schema `relevancia` v2), junto da avaliação;
- `lote`: itens que a camada 1 decide sozinha (lei da reforma, trilha Zona Franca com termo) não passam pela IA. Para
  eles, o trabalho `relevancia_manchete.gerar` (fila `ia`, prioridade baixa) pede só a manchete e o impacto, para
  itens `alta`/`media` sem manchete da classificação vigente. Ele **nunca** altera a relevância decidida por regra.

Validação (a mesma regra de números do chatbot, plano 007 §7.4): todo número da manchete e do impacto precisa
estar no título do item ou num dos trechos citados (literais, já conferidos). Se não estiver, só aquele campo é
descartado (null), com o motivo gravado em `relevancia.manchete_ia` e log WARNING (sem o conteúdo). Manchete acima
de `MAX_MANCHETE` caracteres também cai. Nada é "consertado" (P2).

Texto do lote (adendo de 21/12/2026): `texto_para_manchete` manda a ementa e o texto limpo (sem linhas de sumário,
números de página e cabeçalhos repetidos) até `manchete.max_caracteres` de `config/relevancia.yaml`, limitado também
por `max_tokens_entrada` da tarefa (`limite_texto`). Com os 1000 caracteres da camada 2, atos longos chegavam só com
o sumário. Item sem texto vai só com o título (o prompt v2 escreve a manchete a partir dele quando basta).

Regeração: a tabela é imutável e `tem_manchete` impede um segundo trabalho. Com `versao_prompt` (comando
`painel relevancia manchetes --refazer-vazias`), registro do lote **sem manchete** gravado com prompt anterior à
versão vigente não conta; cada versão do prompt refaz o item no máximo uma vez. Nada é apagado nem alterado: a linha
nova entra e `vigentes` já lê a mais recente.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Literal

import psycopg

from painel.nucleo import texto as ntexto
from painel.relevancia.ia_modelos import SaidaManchete
from painel.relevancia.tipos import PerfilRelevancia

log = logging.getLogger(__name__)

TAREFA = "relevancia_manchete"
TIPO_TRABALHO = "relevancia_manchete.gerar"  # fora de 'relevancia.%': não marca o item "em avaliação" no feed
ORIGEM = "IA"  # rótulo para a tela: "Resumo gerado pela IA"
MAX_MANCHETE = 110
RELEVANCIAS_COM_MANCHETE = ("alta", "media")

Campo = Literal["manchete", "impacto"]
MotivoDescarte = Literal["numero_ausente", "longa_demais", "trecho_nao_encontrado", "valor_monetario"]

# RN10: "R$" só dentro de citação literal da fonte; manchete e impacto são texto da IA (mesma regra do chatbot).
_MONETARIO = re.compile(r"r\$|\breais\b|\d\s*(mil|milh[oõ]es|bilh[oõ]es|bi|mi)\b", re.IGNORECASE)


@dataclass(frozen=True)
class Manchete:
    manchete: str | None
    impacto: str | None
    descartes: tuple[tuple[Campo, MotivoDescarte], ...] = ()

    def descarte(self, campo: Campo) -> str | None:
        return next((m for c, m in self.descartes if c == campo), None)


# O modelo às vezes devolve o texto "null" em vez do null do JSON (homolog3, 21/12/2026): é ausência, não manchete.
_VAZIOS = frozenset({"null", "none", "n/a", "-"})


def _limpo(valor: str | None) -> str | None:
    valor = " ".join(valor.split()) if valor else ""
    return None if not valor or valor.lower() in _VAZIOS else valor


def validar(
    manchete: str | None, impacto: str | None, *, titulo: str, trechos: tuple[str, ...] | list[str]
) -> Manchete:
    """Campo a campo: número fora do título e dos trechos, valor monetário (RN10) ou manchete longa → null."""
    base = "\n".join([titulo, *trechos])
    saida: dict[str, str | None] = {"manchete": _limpo(manchete), "impacto": _limpo(impacto)}
    descartes: list[tuple[Campo, MotivoDescarte]] = []
    for campo in ("manchete", "impacto"):
        valor = saida[campo]
        if valor is None:
            continue
        motivo: MotivoDescarte | None = None
        if campo == "manchete" and len(valor) > MAX_MANCHETE:
            motivo = "longa_demais"
        elif _MONETARIO.search(valor):
            motivo = "valor_monetario"
        elif ntexto.numeros_ausentes(valor, base):
            motivo = "numero_ausente"
        if motivo is not None:
            log.warning("campo da manchete da IA descartado", extra={"campo": campo, "motivo": motivo})
            descartes.append((campo, motivo))  # type: ignore[arg-type]
            saida[campo] = None
    return Manchete(saida["manchete"], saida["impacto"], tuple(descartes))


def sem_base(motivo: MotivoDescarte) -> Manchete:
    """Os dois campos descartados (ex.: trecho citado fora do texto)."""
    return Manchete(None, None, (("manchete", motivo), ("impacto", motivo)))


# ---- lote: itens decididos pela camada 1 ----------------------------------------------------------------------------

# Linha de sumário: pontilhado (ou sublinhado) seguido do número da página ("CAPÍTULO I ........ 6").
_SUMARIO = re.compile(r"(?:[.…_]\s?){4,}\s*\d{1,4}$")
_SO_PONTILHADO = re.compile(r"^(?:[.…_]\s?)+$")
_TITULO_SUMARIO = frozenset({"sumário", "sumario", "índice", "indice"})
# Linha que é só número de página: "6", "- 6 -", "Página 6 de 40", "pág. 6/40".
_NUMERO_PAGINA = re.compile(r"^[-–—\s]*(?:p[áa]g(?:ina)?\.?\s*)?\d{1,4}(?:\s*(?:de|/)\s*\d{1,4})?[-–—\s]*$", re.I)
# Linhas repetidas (cabeçalho e rodapé de página, título repetido) só a partir deste tamanho: linha curta repetida
# ("Seção I", "RESOLVE:") pode ser texto legítimo e custa pouco.
_MINIMO_REPETIDA = 20
_VAO_SUMARIO = 2
_CARACTERES_POR_TOKEN = 2  # mesma conta do diagnóstico: cerca de metade da entrada para o texto


def limite_texto(max_caracteres: int, cfg_ia=None) -> int:
    """Teto do texto da manchete: `manchete.max_caracteres`, sem passar de 2 caracteres por token de
    `max_tokens_entrada` da tarefa (o resto da entrada fica para o prompt e o Perfil)."""
    if cfg_ia is None:
        return max_caracteres
    return min(max_caracteres, cfg_ia.max_tokens_entrada * _CARACTERES_POR_TOKEN)


def _linhas_limpas(paginas: tuple[str, ...] | list[str], vistos: set[str]) -> list[str]:
    todas = [linha.strip() for pagina in paginas for linha in pagina.splitlines() if linha.strip()]
    sumario = [bool(_SUMARIO.search(linha)) for linha in todas]
    linhas: list[str] = []
    for i, linha in enumerate(todas):
        # Entrada de sumário quebrada em duas linhas: a linha solta entre linhas de sumário (até 2 de distância de
        # cada lado) é parte do sumário. Linha só de pontilhado (supressão em ato que altera outro) não conta aqui.
        dentro = any(sumario[max(0, i - _VAO_SUMARIO) : i]) and any(sumario[i + 1 : i + 1 + _VAO_SUMARIO])
        if sumario[i] or dentro or _SO_PONTILHADO.match(linha) or _NUMERO_PAGINA.match(linha):
            continue
        chave = ntexto.normalizar_para_comparacao(linha)
        if chave.rstrip(":") in _TITULO_SUMARIO:
            continue
        if len(chave) >= _MINIMO_REPETIDA:
            if chave in vistos:
                continue
            vistos.add(chave)
        linhas.append(linha)
    return linhas


def _cortar(texto: str, limite: int) -> str:
    if len(texto) <= limite:
        return texto
    corte = texto[:limite]
    quebra = corte.rfind("\n")
    if quebra >= limite * 0.8:  # termina numa linha inteira quando não perde muito
        return corte[:quebra].rstrip()
    espaco = corte.rfind(" ")
    return (corte[:espaco] if espaco > 0 else corte).rstrip()


def texto_para_manchete(
    *, titulo: str, ementa: str = "", paginas: tuple[str, ...] | list[str] = (), max_caracteres: int
) -> str:
    """Texto do trabalho da manchete: ementa (se não estiver já no início do texto) e o texto extraído limpo, até
    `max_caracteres`. Tira linhas de sumário (pontilhado + página), números de página e linhas repetidas (cabeçalho,
    título de novo). O título vai à parte (variável `titulo` do prompt). Sem ementa e sem texto → "" (só o título)."""
    vistos = {ntexto.normalizar_para_comparacao(titulo)}
    corpo = "\n".join(_linhas_limpas(paginas, vistos))
    ementa = " ".join(ementa.split())
    partes = []
    if ementa and not ntexto.contem_trecho(corpo[: max_caracteres // 2 + len(ementa)], ementa):
        partes.append(ementa)
    if corpo:
        partes.append(corpo)
    return _cortar("\n".join(partes), max_caracteres)


@dataclass(frozen=True)
class MancheteGerada:
    adaptador: str
    resultado: Manchete
    ia_chamada_id: int | None = None
    prompt_versao: int | None = None
    schema_versao: int | None = None
    modelo: str | None = None
    trechos: tuple[str, ...] = field(default_factory=tuple)


def gerar(
    servico,
    *,
    titulo: str,
    texto: str,
    perfil: PerfilRelevancia,
    relevancia: str,
    motivos: str,
    tentativa: int = 1,
) -> MancheteGerada:
    """Chama o LLM fora de transação. Saída fora do schema → `FalhaTemporaria` (a fila tenta de novo); trecho
    fora do texto → os dois campos descartados (registrado, sem nova tentativa)."""
    saida = servico.executar(
        TAREFA,
        texto_norma={"titulo": titulo, "texto": texto or "(sem texto)"},
        contexto={
            "perfil": perfil.texto_para_ia or "(sem texto do perfil)",
            "relevancia": relevancia,
            "motivos": motivos or "nenhum",
        },
        Modelo=SaidaManchete,
        tentativa=tentativa,
    )
    enviado_titulo = saida.texto_enviado.get("titulo", "")
    prova = enviado_titulo + "\n" + saida.texto_enviado.get("texto", "")
    d: SaidaManchete = saida.dados
    comum = {
        "adaptador": saida.adaptador,
        "ia_chamada_id": saida.ia_chamada_id,
        "prompt_versao": saida.prompt_versao,
        "schema_versao": saida.schema_versao,
        "modelo": saida.modelo,
    }
    if not all(ntexto.contem_trecho(prova, t) for t in d.trechos):
        log.warning("manchete da IA com trecho fora do texto; descartada", extra={"tarefa": TAREFA})
        return MancheteGerada(resultado=sem_base("trecho_nao_encontrado"), **comum)
    r = validar(d.manchete, d.impacto, titulo=enviado_titulo, trechos=d.trechos)
    return MancheteGerada(resultado=r, trechos=tuple(d.trechos), **comum)


# ---- persistência ---------------------------------------------------------------------------------------------------


def gravar(
    con: psycopg.Connection,
    *,
    item_id: str,
    avaliacao_id: str,
    classificacao_id: str,
    origem: Literal["camada2", "lote"],
    m: Manchete,
    adaptador: str,
    ia_chamada_id: int | None = None,
    prompt_versao: int | None = None,
    schema_versao: int | None = None,
    modelo: str | None = None,
) -> int:
    """Grava na transação de quem chamou (imutável: uma manchete nova é uma linha nova)."""
    linha = con.execute(
        """INSERT INTO relevancia.manchete_ia (item_id, avaliacao_id, classificacao_id, origem, manchete, impacto,
             manchete_descarte, impacto_descarte, ia_chamada_id, prompt_versao, schema_versao, modelo, adaptador)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (
            item_id,
            str(avaliacao_id),
            str(classificacao_id),
            origem,
            m.manchete,
            m.impacto,
            m.descarte("manchete"),
            m.descarte("impacto"),
            ia_chamada_id,
            prompt_versao,
            schema_versao,
            modelo,
            adaptador,
        ),
    ).fetchone()
    return linha["id"]


# Registro que não impede nova tentativa com `versao_prompt`: do lote, sem manchete (null ou o texto "null" gravado
# antes do commit b3824f3) e de prompt anterior. Parâmetros nomeados: %(versao)s (None = qualquer registro conta).
SQL_REGISTRO_QUE_CONTA = """NOT (%(versao)s::int IS NOT NULL AND m.origem = 'lote'
                 AND (m.manchete IS NULL OR lower(btrim(m.manchete)) = ANY(%(vazios)s))
                 AND coalesce(m.prompt_versao, 0) < %(versao)s::int)"""


def parametros_registro(versao_prompt: int | None) -> dict:
    return {"versao": versao_prompt, "vazios": sorted(_VAZIOS)}


def tem_manchete(
    con: psycopg.Connection, item_id: str, classificacao_id: str, *, versao_prompt: int | None = None
) -> bool:
    """Já há manchete (ou tentativa registrada) para a classificação vigente do item?

    Com `versao_prompt` (refazer as vazias), tentativa do lote sem manchete feita com prompt anterior não conta."""
    return (
        con.execute(
            f"""SELECT 1 FROM relevancia.manchete_ia m
                 WHERE m.item_id = %(item)s AND m.classificacao_id = %(classificacao)s AND {SQL_REGISTRO_QUE_CONTA}
                 LIMIT 1""",
            {"item": item_id, "classificacao": str(classificacao_id)} | parametros_registro(versao_prompt),
        ).fetchone()
        is not None
    )


def vigentes(con: psycopg.Connection, avaliacoes: list) -> dict[str, tuple[str | None, str | None]]:
    """Manchete e impacto mais recentes de cada item, só da classificação da avaliação vigente (texto novo = manchete
    nova). Chave: `item_id` em texto. Uma consulta para a página inteira (sem N+1)."""
    if not avaliacoes:
        return {}
    return {
        str(r["item_id"]): (_limpo(r["manchete"]), _limpo(r["impacto"]))  # registros já gravados com "null"
        for r in con.execute(
            """SELECT DISTINCT ON (m.item_id) m.item_id, m.manchete, m.impacto
                 FROM relevancia.avaliacao a
                 JOIN relevancia.manchete_ia m ON m.item_id = a.item_id AND m.classificacao_id = a.classificacao_id
                WHERE a.id = ANY(%s)
                ORDER BY m.item_id, m.criado_em DESC, m.id DESC""",
            (avaliacoes,),
        ).fetchall()
    }
