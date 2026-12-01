"""Geração do plano de ação a partir da versão aprovada (spec 006 §5.2; RN15, RN16, RN19; D006-01, D006-09, D006-12).

- Sem decisão `aprovado`/`ajustado` não há ação: o serviço recusa (`Conflito`) e o gatilho do banco também.
- As linhas vêm do `o_que_fazer` da versão aprovada (a RN19, quando existe, é a de origem `regra_rn19`; duplicadas
  são unidas aqui) e, com `requer_juridico`, da ação "Submeter ao jurídico" (RN16). As duas são obrigatórias: não
  podem ser desmarcadas (D006-09); depois, só canceladas com justificativa.
- PRESUMIDO(fis-d006-01): o executor é de qualquer área; o acompanhante fiscal é obrigatório e uma das
  administradoras.
- Prazo do jurídico (D006-12): 10 dias úteis ou 2 dias úteis antes da vigência, o que vier antes.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

import psycopg

from painel.nucleo import auditoria, eventos
from painel.nucleo.eventos import esquemas
from painel.referencia.acesso import TextoLivreRecusado, exigir_administradora, exigir_texto_livre_seguro
from painel.revisao import (
    AREAS,
    ESFORCOS,
    Autor,
    Conflito,
    ErroValidacao,
    NaoEncontrado,
    config,
    exigir_justificativa,
    prazos,
)
from painel.revisao.decisao import ORIGEM_EVENTO, _texto_seguro

log = logging.getLogger(__name__)

PREFIXO_JURIDICO = "Submeter ao jurídico"
MOTIVO_RN16 = "Obrigatória pela RN16: o diagnóstico exige manifestação do jurídico; não pode ser removida."
MOTIVO_RN19 = "Obrigatória pela RN19: o fornecedor do sistema fiscal precisa ser acionado; não pode ser removida."


@dataclass
class Linha:
    i: int
    origem: str
    indice: int | None
    descricao: str
    executor_area: str | None
    executor_nome: str | None
    acompanhante: str | None
    prazo: date | None
    esforco: str
    obrigatoria: bool
    motivo_obrigatoria: str | None = None


def aprovacao(con: psycopg.Connection, diagnostico_id: str) -> dict[str, Any]:
    """Decisão + versão aprovada. Sem diagnóstico → `NaoEncontrado`; sem aprovação → `Conflito`."""
    if con.execute("SELECT 1 FROM diagnostico.diagnostico WHERE id = %s", (diagnostico_id,)).fetchone() is None:
        raise NaoEncontrado("Pré-diagnóstico não encontrado.")
    r = con.execute(
        """SELECT d.decisao, d.versao_decidida_id, d.item_id, v.conteudo, v.requer_juridico, v.data_referencia
             FROM revisao.decisao d JOIN diagnostico.diagnostico_versao v ON v.id = d.versao_decidida_id
            WHERE d.diagnostico_id = %s""",
        (diagnostico_id,),
    ).fetchone()
    if r is None or r["decisao"] not in ("aprovado", "ajustado"):
        raise Conflito("Só diagnóstico aprovado (ou ajustado) gera ações (RN15).")
    return r


def ja_tem_acoes(con: psycopg.Connection, diagnostico_id: str) -> bool:
    return con.execute("SELECT 1 FROM revisao.acao WHERE diagnostico_id = %s", (diagnostico_id,)).fetchone() is not None


def descricao_juridico(conteudo: dict[str, Any]) -> str:
    contornos = [c["alternativa"].strip().rstrip(".") for c in conteudo.get("como_contornar", [])]
    texto = f"{PREFIXO_JURIDICO}: " + "; ".join(contornos) if contornos else PREFIXO_JURIDICO
    return texto[:1000]


def linhas_sugeridas(
    con: psycopg.Connection, diagnostico_id: str, hoje: date, *, acompanhante: str | None = None
) -> list[Linha]:
    ap = aprovacao(con, diagnostico_id)
    c = ap["conteudo"]
    cfg = config()
    linhas: list[Linha] = []
    rn19_visto = False
    for indice, a in enumerate(c.get("o_que_fazer", [])):
        origem = "regra_rn19" if a.get("origem") == "regra_rn19" else "ia"
        if origem == "regra_rn19":
            if rn19_visto:  # D006-09: duplicadas da RN19 viram uma só
                continue
            rn19_visto = True
        prazo = date.fromisoformat(a["prazo_sugerido_data"]) if a.get("prazo_sugerido_data") else None
        linhas.append(
            Linha(
                i=len(linhas),
                origem=origem,
                indice=indice,
                descricao=a["acao"],
                executor_area=a.get("area_sugerida") if a.get("area_sugerida") in AREAS else None,
                executor_nome=None,
                acompanhante=acompanhante,
                prazo=prazo,
                esforco=a.get("esforco") if a.get("esforco") in ESFORCOS else "medio",
                obrigatoria=origem == "regra_rn19",
                motivo_obrigatoria=MOTIVO_RN19 if origem == "regra_rn19" else None,
            )
        )
    if ap["requer_juridico"]:
        linhas.append(
            Linha(
                i=len(linhas),
                origem="regra_rn16",
                indice=None,
                descricao=descricao_juridico(c),
                executor_area="juridico",
                executor_nome=None,
                acompanhante=acompanhante,
                prazo=prazos.prazo_juridico(
                    hoje,
                    ap["data_referencia"],
                    dias_uteis=cfg.juridico.prazo_dias_uteis,
                    antes_da_vigencia_dias_uteis=cfg.juridico.antes_da_vigencia_dias_uteis,
                ),
                esforco=cfg.juridico.esforco_padrao,
                obrigatoria=True,
                motivo_obrigatoria=MOTIVO_RN16,
            )
        )
    return linhas


@dataclass(frozen=True)
class LinhaEnviada:
    """O que veio do formulário (texto cru); `prazo` como `aaaa-mm-dd`."""

    origem: str
    indice: int | None
    incluir: bool
    descricao: str | None
    executor_area: str | None
    executor_nome: str | None
    acompanhante: str | None
    prazo: str | None
    esforco: str | None


def _validar(
    sugeridas: list[Linha], enviadas: list[LinhaEnviada], acompanhantes: frozenset[str]
) -> list[tuple[Linha, dict[str, Any]]]:
    erros: list[str] = []
    por_chave = {(s.origem, s.indice): s for s in sugeridas}
    vistas: set[tuple[str, int | None]] = set()
    escolhidas: list[tuple[Linha, dict[str, Any]]] = []
    for n, e in enumerate(enviadas, start=1):
        s = por_chave.get((e.origem, e.indice))
        if s is None or (e.origem, e.indice) in vistas:
            erros.append(f"Ação {n}: linha desconhecida ou repetida; recarregue a página.")
            continue
        vistas.add((e.origem, e.indice))
        if not e.incluir:
            if s.obrigatoria:
                erros.append(f"Ação {n}: obrigatória por regra; não pode ser removida.")
            continue
        descricao = (e.descricao or "").strip()
        if not descricao:
            erros.append(f"Ação {n}: informe a descrição.")
        elif len(descricao) > 1000:
            erros.append(f"Ação {n}: a descrição tem no máximo 1000 caracteres.")
        elif s.origem == "regra_rn16" and not descricao.startswith(PREFIXO_JURIDICO):
            erros.append(f'Ação {n}: a ação do jurídico precisa começar por "{PREFIXO_JURIDICO}" (RN16).')
        if e.executor_area not in AREAS:
            erros.append(f"Ação {n}: escolha a área executora.")
        nome = (e.executor_nome or "").strip() or None
        if nome and len(nome) > 200:
            erros.append(f"Ação {n}: o nome do executor tem no máximo 200 caracteres.")
        elif nome:
            try:
                exigir_texto_livre_seguro(ator=nome)
            except TextoLivreRecusado:
                erros.append(f"Ação {n}: o executor não pode conter CPF ou CNPJ.")
        acomp = (e.acompanhante or "").strip().casefold()
        if acomp not in acompanhantes:
            erros.append(f"Ação {n}: escolha o acompanhante fiscal entre as administradoras.")
        try:
            prazo = date.fromisoformat((e.prazo or "").strip())
        except ValueError:
            prazo = None
            erros.append(f"Ação {n}: informe o prazo (data válida).")
        if e.esforco not in ESFORCOS:
            erros.append(f"Ação {n}: escolha o esforço.")
        escolhidas.append(
            (
                s,
                {
                    "descricao": descricao,
                    "executor_area": e.executor_area,
                    "executor_nome": nome,
                    "acompanhante": acomp,
                    "prazo": prazo,
                    "esforco": e.esforco,
                },
            )
        )
    for s in sugeridas:
        if s.obrigatoria and (s.origem, s.indice) not in vistas:
            erros.append(f'A ação obrigatória "{s.descricao[:80]}" não pode faltar no plano.')
    if not erros and not escolhidas:
        erros.append("Inclua pelo menos uma ação no plano.")
    if erros:
        raise ErroValidacao(erros)
    return escolhidas


def gravar_acoes(
    con: psycopg.Connection,
    *,
    diagnostico_id: str,
    enviadas: list[LinhaEnviada],
    justificativa: str,
    autor: Autor,
    agora: datetime,
    hoje: date,
    acompanhantes: frozenset[str],
) -> list[str]:
    """Cria as ações e as versões nº 1 (na transação de quem chamou). Devolve os ids na ordem das linhas."""
    ap = aprovacao(con, diagnostico_id)
    if ja_tem_acoes(con, diagnostico_id):
        raise Conflito("O plano de ação deste diagnóstico já foi gerado. Recarregue a página.")
    escolhidas = _validar(linhas_sugeridas(con, diagnostico_id, hoje), enviadas, acompanhantes)
    ids: list[str] = []
    try:
        with con.transaction():
            for s, v in escolhidas:
                acao_id = str(
                    con.execute(
                        """INSERT INTO revisao.acao (diagnostico_id, diagnostico_versao_id, item_id, origem,
                             indice_o_que_fazer, exige_anexo, criada_por, criada_em)
                           VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                        (
                            diagnostico_id,
                            ap["versao_decidida_id"],
                            ap["item_id"],
                            s.origem,
                            s.indice,
                            s.origem == "regra_rn16",
                            autor.ator,
                            agora,
                        ),
                    ).fetchone()["id"]
                )
                con.execute(
                    """INSERT INTO revisao.acao_versao (acao_id, numero, descricao, executor_area, executor_nome,
                         acompanhante, prazo, esforco, status, motivo, justificativa, autor, autor_id, criado_em)
                       VALUES (%s, 1, %s, %s, %s, %s, %s, %s, 'a_fazer', 'criacao', %s, %s, %s, %s)""",
                    (
                        acao_id,
                        v["descricao"],
                        v["executor_area"],
                        v["executor_nome"],
                        v["acompanhante"],
                        v["prazo"],
                        v["esforco"],
                        justificativa,
                        autor.ator,
                        autor.ator_id,
                        agora,
                    ),
                )
                eventos.publicar(
                    con,
                    esquemas.AcaoVersaoCriada(acao_id=acao_id, numero=1, motivo="criacao", status="a_fazer"),
                    origem=ORIGEM_EVENTO,
                    chave_agrupamento=f"acao:{acao_id}",
                )
                ids.append(acao_id)
    except psycopg.errors.UniqueViolation:
        raise Conflito("O plano de ação deste diagnóstico já foi gerado. Recarregue a página.") from None
    auditoria.registrar(
        con,
        ator=autor.ator,
        tipo_ator=autor.tipo,
        entidade="revisao.acao",
        entidade_id=diagnostico_id,
        operacao="criar",
        antes=None,
        depois={"diagnostico_id": diagnostico_id, "acao_ids": ids, "origens": [s.origem for s, _ in escolhidas]},
        justificativa=justificativa,
        origem=autor.origem,
        ator_id=autor.ator_id,
        perfil=autor.perfil,
        ip=autor.ip,
        sessao_id=autor.sessao_id,
        item_id=ap["item_id"],
    )
    eventos.publicar(
        con,
        esquemas.RevisaoAcoesCriadas(diagnostico_id=diagnostico_id, item_id=str(ap["item_id"]), acao_ids=ids),
        origem=ORIGEM_EVENTO,
        chave_agrupamento=f"diagnostico:{ap['item_id']}",
    )
    log.info("plano de ação gerado", extra={"diagnostico_id": diagnostico_id, "acoes": len(ids)})
    return ids


def criar_acoes(
    con: psycopg.Connection,
    *,
    diagnostico_id: str,
    enviadas: list[LinhaEnviada],
    justificativa: str,
    autor: Autor,
    agora: datetime,
    hoje: date,
    acompanhantes: frozenset[str],
    administradoras: frozenset[str],
) -> list[str]:
    justificativa = exigir_justificativa(justificativa)
    # sem CPF/CNPJ na justificativa nem na descrição das ações gravadas (privacidade, como na decisão)
    _texto_seguro(autor, justificativa, *(e.descricao for e in enviadas if e.incluir))
    exigir_administradora(con, autor.ator, f"gerar ações do diagnóstico {diagnostico_id}", lista=administradoras)
    with con.transaction():
        return gravar_acoes(
            con,
            diagnostico_id=diagnostico_id,
            enviadas=enviadas,
            justificativa=justificativa,
            autor=autor,
            agora=agora,
            hoje=hoje,
            acompanhantes=acompanhantes,
        )
