"""Leitura da revisão e do plano de ação para as telas (006), o dashboard (008) e os alertas (009).

"Hoje" vem sempre de quem chama (data de São Paulo): a situação do prazo e a ordem sugerida são calculadas na
leitura, sem estado guardado.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import psycopg

from painel.diagnostico import consulta as dconsulta
from painel.nucleo import tempo
from painel.relevancia import razoes as rrazoes
from painel.revisao import TERMINAIS, config, ordem, prazos, sugestao
from painel.web.componentes import Versao

ROTULO_ORIGEM = {
    "ia": "Sugestão da IA",
    "regra_rn16": "Regra RN16 · jurídico",
    "regra_rn19": "Regra RN19 · fornecedor do sistema",
    "humano": "Incluída por pessoa",
}
ROTULO_AREA = dconsulta.ROTULO_AREA
DESTAQUE_RN16 = "Jurídico cancelado"
ESTADOS_FILA = ("aguardando_revisao", "aprovado", "ajustado", "descartado")
FILTROS_ACOES = ("abertas", "a_fazer", "em_andamento", "concluida", "cancelada")


# ---- revisão -------------------------------------------------------------------------------------------------


def _destaques(r: dict[str, Any]) -> list[dict[str, str]]:
    d = []
    if r.get("baixa_confianca"):
        d.append({"codigo": "baixa_confianca", "texto": "Baixa confiança"})
    if r.get("efeito") == "a_avaliar":
        d.append({"codigo": "a_avaliar", "texto": "A avaliar: há pendências"})
    if r.get("destaque_contrato"):
        d.append({"codigo": "contrato_licitacao", "texto": "Contorno com contrato ou licitação"})
    if r.get("requer_juridico"):
        d.append({"codigo": "requer_juridico", "texto": "Exige manifestação do jurídico"})
    if r.get("rn19_prazo_esgotado"):
        d.append({"codigo": "rn19", "texto": "Prazo já esgotado pela RN19"})
    if r.get("vigencia_pendente"):
        d.append({"codigo": "vigencia", "texto": "Vigência pendente"})
    return d


def razoes_fila(r: dict[str, Any], hoje: date, confianca: float | None = None) -> list[str]:
    """Até 3 frases, por código, do porquê de olhar este diagnóstico (a mais forte primeiro)."""
    saida = []
    if r.get("requer_juridico"):
        saida.append("Exige manifestação do jurídico")
    if r.get("rn19_prazo_esgotado"):
        saida.append("Prazo já esgotado pela RN19")
    if r.get("baixa_confianca"):
        saida.append(
            f"Confiança baixa ({confianca:.2f})".replace(".", ",") if confianca is not None else "Confiança baixa"
        )
    dref = r.get("data_referencia")
    if dref is not None:
        dias = (dref - hoje).days
        saida.append(rrazoes.frase_prazo_vencido(dref) if dias < 0 else rrazoes.frase_prazo(dias, dref, None))
    elif r.get("vigencia_pendente"):
        saida.append("Vigência ainda não identificada")
    if r.get("destaque_contrato"):
        saida.append("Cita contrato ou licitação")
    if r.get("efeito") == "a_avaliar":
        saida.append("Efeito a avaliar: há pendências")
    return saida[: rrazoes.MAX_RAZOES]


def _confiancas(con: psycopg.Connection, ids: list[str]) -> dict[str, float]:
    if not ids:
        return {}
    return {
        str(r["diagnostico_id"]): float(r["confianca"])
        for r in con.execute(
            "SELECT diagnostico_id, confianca FROM diagnostico.vigente WHERE diagnostico_id = ANY(%s::uuid[])", (ids,)
        ).fetchall()
    }


def fila(
    con: psycopg.Connection,
    *,
    estado: str | None = None,
    relevancia: str | None = None,
    hoje: date | None = None,
) -> list[dict[str, Any]]:
    """Diagnósticos vigentes para a fila; os aguardando revisão primeiro (depois a ordem da 005). `hoje` (São Paulo)
    só entra nas razões; sem ele, vale o relógio do sistema."""
    hoje = hoje or tempo.hoje_local(tempo.RelogioSistema())
    filtros: dict[str, Any] = {}
    if estado in ESTADOS_FILA:
        filtros["estado_revisao"] = estado
    if relevancia in ("alta", "media"):
        filtros["relevancia"] = relevancia
    linhas = dconsulta.listar(con, filtros)
    confiancas = _confiancas(con, [r["id"] for r in linhas if r.get("baixa_confianca")])
    saida = [
        {
            "id": r["id"],
            "item_id": r["item_id"],
            "titulo": r["item_titulo"],
            "relevancia": r["relevancia"],
            "efeito": r["efeito"],
            "nivel": r["nivel"],
            "estado": r["estado_revisao"] or "aguardando_revisao",
            "destaques": _destaques(r),
            "razoes": razoes_fila(r, hoje, confiancas.get(r["id"])),
            "criado_em": r["criado_em"],
        }
        for r in linhas
    ]
    return sorted(saida, key=lambda x: x["estado"] != "aguardando_revisao")  # estável: mantém a ordem da 005


def por_que_revisar(con: psycopg.Connection, diagnostico_id: str, hoje: date) -> dict[str, Any]:
    """As mesmas `razoes` e `destaques` da fila, para o detalhe (versão vigente). Sem versão vigente: listas vazias."""
    r = con.execute(
        """SELECT efeito, data_referencia, requer_juridico, baixa_confianca, destaque_contrato, vigencia_pendente,
                  rn19_prazo_esgotado, confianca
             FROM diagnostico.vigente WHERE diagnostico_id = %s""",
        (diagnostico_id,),
    ).fetchone()
    if r is None:
        return {"razoes": [], "destaques": []}
    return {"razoes": razoes_fila(r, hoje, float(r["confianca"])), "destaques": _destaques(r)}


def decisao(con: psycopg.Connection, diagnostico_id: str) -> dict[str, Any] | None:
    return con.execute(
        "SELECT decisao, justificativa, ator, decidido_em, versao_decidida_id FROM revisao.decisao "
        "WHERE diagnostico_id = %s",
        (diagnostico_id,),
    ).fetchone()


def versoes_diagnostico(d: dict[str, Any]) -> list[Versao]:
    hist = d.get("historico") or []
    return [
        Versao(
            numero=h["numero"],
            criado_em=h["criado_em"],
            autor=h["autor"],
            origem=h["origem"],
            justificativa=h["justificativa"],
            vigente=i == len(hist) - 1,
        )
        for i, h in enumerate(hist)
    ][::-1]


def juridico_pendente(con: psycopg.Connection, diagnostico_id: str, d: dict[str, Any]) -> dict[str, Any]:
    """CA006-14: os contornos ficam "aguardando jurídico" até a ação RN16 ser concluída."""
    concluida = (
        con.execute(
            "SELECT 1 FROM revisao.acao_vigente WHERE diagnostico_id = %s AND origem = 'regra_rn16' "
            "AND status = 'concluida'",
            (diagnostico_id,),
        ).fetchone()
        is not None
    )
    return {"requer": bool(d["juridico"]["requer"]) and not concluida, "contornos": d.get("contornos") or []}


def tem_acoes(con: psycopg.Connection, diagnostico_id: str) -> bool:
    return con.execute("SELECT 1 FROM revisao.acao WHERE diagnostico_id = %s", (diagnostico_id,)).fetchone() is not None


# ---- ações ---------------------------------------------------------------------------------------------------


def _executor(r: dict[str, Any]) -> str:
    area = ROTULO_AREA.get(r["executor_area"], r["executor_area"])
    return f"{r['executor_nome']} ({area})" if r.get("executor_nome") else area


def _situacao(r: dict[str, Any], hoje: date) -> str | None:
    p = config().prazos
    return prazos.situacao_prazo(
        r, hoje, lembrete_dias=p.lembrete_dias, escalar_apos_dias_uteis=p.escalar_apos_dias_uteis
    )


def linha_acao(r: dict[str, Any], hoje: date) -> dict[str, Any]:
    return {
        "id": str(r["id"]),
        "diagnostico_id": str(r["diagnostico_id"]),
        "item_id": str(r["item_id"]),
        "origem": r["origem"],
        "origem_rotulo": ROTULO_ORIGEM.get(r["origem"], r["origem"]),
        "descricao": r["descricao"],
        "executor": _executor(r),
        "acompanhante": r["acompanhante"],
        "prazo": r["prazo"],
        "esforco": r["esforco"],
        "status": r["status"],
        "situacao_prazo": _situacao(r, hoje),
        "destaque": DESTAQUE_RN16 if r["destaque"] else None,
        "exige_anexo": r["exige_anexo"],
        "qtd_evidencias": r["qtd_evidencias"],
        "numero_base": r["numero"],
        "criada_em": r["criada_em"],
        "posicao": None,
        "comece_por_aqui": False,
        "motivo": None,
    }


def _ordenar(linhas: list[dict[str, Any]], hoje: date) -> list[dict[str, Any]]:
    cfg = config().ordem
    posicoes = ordem.ordenar(
        [ordem.AcaoOrdenavel(x["id"], x["prazo"], x["esforco"], x["status"], x["criada_em"]) for x in linhas],
        hoje,
        vence_em_breve_dias=cfg.vence_em_breve_dias,
        faixas_dias=cfg.faixas_urgencia_dias,
        regra_versao=cfg.regra_versao,
    )
    por_id = {x["id"]: x for x in linhas}
    abertas = []
    for p in posicoes:
        x = por_id[p.acao_id]
        x.update(posicao=p.posicao, comece_por_aqui=p.comece_por_aqui, motivo=p.motivo)
        abertas.append(x)
    encerradas = sorted((x for x in linhas if x["status"] in TERMINAIS), key=lambda x: x["prazo"], reverse=True)
    return abertas + encerradas


def acoes(
    con: psycopg.Connection, hoje: date, *, estado: str | None = None, acompanhante: str | None = None
) -> list[dict[str, Any]]:
    """Todas as ações: as abertas na ordem da regra (com posição e motivo), depois as encerradas."""
    linhas = [linha_acao(r, hoje) for r in con.execute("SELECT * FROM revisao.acao_vigente").fetchall()]
    lista = _ordenar(linhas, hoje)
    if estado == "abertas":
        lista = [x for x in lista if x["status"] not in TERMINAIS]
    elif estado in FILTROS_ACOES:
        lista = [x for x in lista if x["status"] == estado]
    if acompanhante:
        lista = [x for x in lista if x["acompanhante"] == acompanhante]
    return lista


def acompanhantes_em_uso(con: psycopg.Connection) -> list[str]:
    return [r["acompanhante"] for r in con.execute("SELECT DISTINCT acompanhante FROM revisao.acao_vigente ORDER BY 1")]


def _lado(x: dict[str, Any]) -> dict[str, Any]:
    """Ação de um lado da comparação; `em_andamento` esconde o "Começar por esta" de quem já começou."""
    return {**x, "em_andamento": x["status"] == "em_andamento"}


def sugestao_tela(con: psycopg.Connection, abertas_na_ordem: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Sugestão da IA para o plano de ação, servida pela API (`/api/acoes`) (None sem sugestão ou sem ações abertas)."""
    s = sugestao.vigente(con)
    abertas = [x for x in abertas_na_ordem if x["posicao"] is not None]
    if s is None or not abertas:
        return None
    por_id = {x["id"]: x for x in abertas}
    c = sugestao.comparar([x["id"] for x in abertas], [str(i) for i in s["ordem"]])
    return {
        "justificativa": s["justificativa"],
        "gerada_em": s["gerada_em"],
        "demo": bool(s["demo"]),
        "diverge": c.diverge,
        "por_prazo": _lado(por_id[c.id_regra]) if c.diverge else None,
        "por_esforco": _lado(por_id[c.id_ia]) if c.diverge else None,
        "ordem_ia": [{"descricao": por_id[i]["descricao"]} for i in c.ordem_ia],
    }


def acao(con: psycopg.Connection, acao_id: str, hoje: date) -> dict[str, Any] | None:
    r = con.execute("SELECT * FROM revisao.acao_vigente WHERE id = %s", (acao_id,)).fetchone()
    return linha_acao(r, hoje) if r else None


def versoes_acao(con: psycopg.Connection, acao_id: str) -> list[Versao]:
    linhas = con.execute(
        "SELECT * FROM revisao.acao_versao WHERE acao_id = %s ORDER BY numero DESC", (acao_id,)
    ).fetchall()
    rotulos = {"a_fazer": "a fazer", "em_andamento": "em andamento", "concluida": "concluída", "cancelada": "cancelada"}
    return [
        Versao(
            numero=v["numero"],
            criado_em=v["criado_em"],
            autor=v["autor"],
            origem="humano",
            justificativa=(f"[{rotulos.get(v['status'], v['status'])}] " + (v["justificativa"] or "")).strip(),
            vigente=i == 0,
        )
        for i, v in enumerate(linhas)
    ]


def evidencias(con: psycopg.Connection, acao_id: str) -> list[dict[str, Any]]:
    return [
        {
            "id": str(e["id"]),
            "tipo": e["tipo"],
            "nome_original": e["nome_original"],
            "url": e["url"],
            "descricao": e["descricao"],
            "autor": e["autor"],
            "anexada_em": e["anexada_em"],
            "sha256_curto": e["arquivo_sha256"][:12] if e["arquivo_sha256"] else None,
            "sem_antivirus": e["antivirus"] == "sem_verificacao",
            "sem_copia": e["copia"] == "link_sem_copia",
        }
        for e in con.execute(
            "SELECT * FROM revisao.evidencia WHERE acao_id = %s ORDER BY anexada_em, id", (acao_id,)
        ).fetchall()
    ]


def acoes_para_alertas(con: psycopg.Connection, hoje: date) -> list[dict[str, Any]]:
    """Para a 009 (D006-03): ações abertas com situação `lembrete_d3`, `vence_hoje`, `atrasada` ou `escalar`.
    Só ids, datas e enums + descrição e acompanhante (quem recebe); a 009 decide e deduplica o envio."""
    saida = []
    for r in con.execute(
        "SELECT * FROM revisao.acao_vigente WHERE status IN ('a_fazer', 'em_andamento') ORDER BY prazo, id"
    ).fetchall():
        situacao = _situacao(r, hoje)
        if situacao in (None, "no_prazo"):
            continue
        saida.append(
            {
                "acao_id": str(r["id"]),
                "diagnostico_id": str(r["diagnostico_id"]),
                "item_id": str(r["item_id"]),
                "prazo": r["prazo"],
                "situacao": situacao,
                "status": r["status"],
                "origem": r["origem"],
                "acompanhante": r["acompanhante"],
                "descricao": r["descricao"],
                "dias_uteis_atraso": prazos.dias_uteis_entre(r["prazo"], hoje) if r["prazo"] < hoje else 0,
            }
        )
    return saida
