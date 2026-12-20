"""Leitura do diagnóstico para as telas (web 010/006) e a futura lista de revisão.

`detalhe(con, diagnostico_id)` devolve o dict `diag` que a API entrega ao React (`esquemas.Diagnostico`; contrato
combinado em 30/11/2026). Datas vêm como `date`/`datetime` (a tela formata dd/mm/aaaa em São Paulo), exceto os prazos do
briefing também vêm como `date` (None = "não informado na NT", D005-11).

Na tela, `juridico.origem` usa `categoria | termo | ia`: a origem `regra` gravada no banco (CA005-20, nome da
spec) é exibida como `categoria`.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import psycopg

from painel.diagnostico import configuracao
from painel.diagnostico.regras import juridico as njuridico
from painel.diagnostico.regras import prioridade as nprioridade
from painel.nucleo.config import ConfiguracaoInvalida

ROTULO_EFEITO = {
    "positivo": "Positivo",
    "negativo": "Negativo",
    "neutro": "Neutro",
    "misto": "Misto",
    "a_avaliar": "A avaliar",
}
ROTULO_AREA = {
    "fiscal": "Fiscal",
    "fornecedor_sistema": "Fornecedor do sistema fiscal",
    "juridico": "Jurídico",
    "contratos_e_precos": "Contratos e preços",
    "comercial": "Comercial",
    "ti": "TI",
    "outra": "Outra",
}
ORIGEM_JURIDICO_TELA = {"regra": "categoria", "termo": "termo", "ia": "ia"}


def _destino_juridico() -> str:
    """PRESUMIDO(dir-d005-06): destino configurável (texto exibido na ação); sem configuração, "a definir"."""
    try:
        d = configuracao.carregar(Path("config/diagnostico.yaml")).juridico_destino
    except ConfiguracaoInvalida:
        return "Jurídico (a definir pela ClearIT)"
    return f"{d.nome} ({d.contato})" if d.contato else d.nome


def _data(valor: str | None) -> date | None:
    return date.fromisoformat(valor) if valor else None


def _fundamentos(con: psycopg.Connection, versao_id: Any) -> list[dict[str, Any]]:
    linhas = con.execute(
        """SELECT f.ordem, f.trecho, f.pagina, i.titulo AS item_titulo, dv.numero AS versao_documento,
                  coalesce(dv.capturado_em, o.capturado_em) AS capturado_em, fv.nome AS fonte_nome,
                  coalesce(doc.url, o.url) AS url
           FROM diagnostico.fundamento f
           JOIN coleta.item i ON i.id = f.item_id
           LEFT JOIN coleta.documento_versao dv ON dv.id = f.documento_versao_id
           LEFT JOIN coleta.documento doc ON doc.id = dv.documento_id
           LEFT JOIN LATERAL (SELECT url, capturado_em, fonte_versao_id FROM coleta.ocorrencia
                               WHERE item_id = f.item_id AND fonte_codigo = f.fonte_codigo
                               ORDER BY id LIMIT 1) o ON true
           LEFT JOIN coleta.fonte_versao fv ON fv.id = o.fonte_versao_id
           WHERE f.versao_id = %s ORDER BY f.ordem""",
        (versao_id,),
    ).fetchall()
    return [
        {
            "ordem": r["ordem"],
            "trecho": r["trecho"],
            "fonte_nome": r["fonte_nome"],
            "item_titulo": r["item_titulo"],
            # sem documento anexo (texto vindo do próprio item, como na semente da demo): diz de onde veio
            "versao_documento": r["versao_documento"] if r["versao_documento"] is not None else "texto do item",
            "capturado_em": r["capturado_em"],
            "pagina": r["pagina"],
            "url": r["url"],
        }
        for r in linhas
    ]


def _briefing(b: dict[str, Any] | None) -> dict[str, Any] | None:
    if not b:
        return None
    prazo = b.get("prazo") or {}
    return {
        "o_que_mudou": b["o_que_mudou"],
        "campos_afetados": [
            {"chave": c["chave"], "operacao": c["operacao"], "antes": c.get("antes"), "depois": c.get("depois")}
            for c in b.get("campos_afetados", [])
        ],
        # `diff` = campos do diff da NT (código); `ia`/`rn19` = sugeridos pela IA ou sem campos
        "campos_origem": "diff" if b.get("campos_origem") == "diff_nt" else b.get("campos_origem"),
        "homologacao": _data(prazo.get("homologacao")),  # None → a tela mostra "não informado na NT"
        "producao": _data(prazo.get("producao")),
        "prazo_pendente": bool(b.get("prazo_pendente")),
        "texto_pronto": b["texto_pronto"],
    }


def detalhe(con: psycopg.Connection, diagnostico_id: str) -> dict[str, Any] | None:
    d = con.execute(
        """SELECT d.id, d.item_id, d.pedido_id, i.titulo AS item_titulo, p.relevancia,
                  (SELECT s.estado_revisao FROM diagnostico.situacao s
                    WHERE s.pedido_id = d.pedido_id) AS estado_revisao,
                  (SELECT c.tipo FROM classificacao.vigente c WHERE c.item_id = d.item_id) AS tipo_item
           FROM diagnostico.diagnostico d JOIN diagnostico.pedido p ON p.id = d.pedido_id
           JOIN coleta.item i ON i.id = d.item_id WHERE d.id = %s""",
        (diagnostico_id,),
    ).fetchone()
    if d is None:
        return None
    versoes = con.execute(
        "SELECT * FROM diagnostico.diagnostico_versao WHERE diagnostico_id = %s ORDER BY numero", (diagnostico_id,)
    ).fetchall()
    if not versoes:
        return None
    v = versoes[-1]
    c = v["conteudo"]
    prio = c["prioridade"]
    jur = c.get("juridico") or {}
    demo = any(x["adaptador"] == "fixo" for x in versoes)
    return {
        "id": str(d["id"]),
        "item_id": str(d["item_id"]),
        "item_titulo": d["item_titulo"],
        "relevancia": d["relevancia"],
        "estado_revisao": d["estado_revisao"] or "aguardando_revisao",
        "versao": {
            "numero": v["numero"],
            "origem": v["origem"],
            "criado_em": v["criado_em"],
            "adaptador": v["adaptador"],
            "modelo": v["modelo"],
            "prompt_versao": v["prompt_versao"],
            "schema_versao": v["schema_versao"],
            "perfil_versao": v["perfil_versao"],
            "regras_versao": v["regras_versao"],
            "tentativas": v["tentativas"],
            "demo": demo,
        },
        "efeito": c["efeito"],
        "efeito_rotulo": ROTULO_EFEITO.get(c["efeito"], c["efeito"]),
        "pendencias_avaliacao": list(c.get("pendencias_avaliacao", [])),
        "como_afeta": c["como_afeta"],
        "prioridade": {
            "nivel": prio["nivel"],
            "urgencia": prio["urgencia"],
            "esforco": prio["esforco"],
            "justificativa": prio["justificativa"],
            "data_referencia": _data(prio.get("data_referencia")),
            "data_referencia_tipo": prio.get("data_referencia_tipo"),
            "presumido_id": nprioridade.PRESUMIDO_ID,
        },
        "acoes": [
            {
                "indice": i,
                "acao": a["acao"],
                "area_sugerida": a["area_sugerida"],
                "area_rotulo": ROTULO_AREA.get(a["area_sugerida"], a["area_sugerida"]),
                "esforco": a["esforco"],
                "prazo_data": _data(a.get("prazo_sugerido_data")),
                "prazo_dias": a.get("prazo_sugerido_dias_da_vigencia"),
                "origem": a["origem"],
                "prazo_esgotado": bool(a.get("prazo_esgotado")),
            }
            for i, a in enumerate(c["o_que_fazer"])
        ],
        "contornos": [
            {"alternativa": x["alternativa"], "riscos": x["riscos"], "envolve": list(x.get("envolve", []))}
            for x in c.get("como_contornar", [])
        ],
        "juridico": {
            "requer": bool(v["requer_juridico"]),
            "origem": ORIGEM_JURIDICO_TELA.get(v["requer_juridico_origem"]) if v["requer_juridico_origem"] else None,
            "motivos": list(jur.get("motivos", [])),
            "termos": list(jur.get("termos", [])),
            "destino": _destino_juridico(),
            "presumido_id": njuridico.PRESUMIDO_ID,
            "destino_presumido_id": njuridico.DESTINO_PRESUMIDO_ID,
        },
        "confianca": float(v["confianca"]),
        "baixa_confianca": bool(v["baixa_confianca"]),
        "destaque_contrato": bool(v["destaque_contrato"]),
        "vigencia_pendente": bool(v["vigencia_pendente"]),
        "fundamentos": _fundamentos(con, v["id"]),
        "briefing": _briefing(c.get("briefing")),
        "historico": [
            {
                "numero": x["numero"],
                "origem": x["origem"],
                "autor": x["autor"] or ("IA (demo)" if x["adaptador"] == "fixo" else "IA"),
                "criado_em": x["criado_em"],
                "justificativa": x["justificativa"],
            }
            for x in versoes
        ],
    }


def listar(con: psycopg.Connection, filtros: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Diagnósticos vigentes (um por item) para a lista de revisão.

    Filtros aceitos: `nivel`, `efeito`, `relevancia`, `estado_revisao`, `requer_juridico`, `baixa_confianca`,
    `demo` e `limite` (padrão 200). Ordem: nível (alta primeiro), data de referência mais próxima, criação.
    """
    f = dict(filtros or {})
    desconhecidos = set(f) - {
        "nivel",
        "efeito",
        "relevancia",
        "estado_revisao",
        "requer_juridico",
        "baixa_confianca",
        "demo",
        "limite",
    }
    if desconhecidos:
        raise ValueError(f"filtro desconhecido: {sorted(desconhecidos)}")
    condicoes, params = [], []
    for campo in ("nivel", "efeito", "relevancia", "requer_juridico", "baixa_confianca", "demo"):
        if f.get(campo) is not None:
            condicoes.append(f"v.{campo} = %s")
            params.append(f[campo])
    if f.get("estado_revisao") is not None:
        condicoes.append("s.estado_revisao = %s")
        params.append(f["estado_revisao"])
    limite = int(f.get("limite") or 200)
    if not 1 <= limite <= 1000:
        raise ValueError("limite entre 1 e 1000")
    where = ("WHERE " + " AND ".join(condicoes)) if condicoes else ""
    linhas = con.execute(
        f"""SELECT v.diagnostico_id, v.item_id, i.titulo AS item_titulo, v.relevancia, v.efeito, v.nivel, v.urgencia,
                   v.esforco, v.data_referencia, v.requer_juridico, v.baixa_confianca, v.destaque_contrato,
                   v.vigencia_pendente, v.rn19_prazo_esgotado, v.tem_briefing, v.briefing_prazo_pendente, v.demo,
                   v.numero, v.criado_em, s.estado_revisao
            FROM diagnostico.vigente v JOIN coleta.item i ON i.id = v.item_id
            LEFT JOIN diagnostico.situacao s ON s.pedido_id = v.pedido_id
            {where}
            ORDER BY CASE v.nivel WHEN 'alta' THEN 0 WHEN 'media' THEN 1 ELSE 2 END,
                     v.data_referencia NULLS LAST, v.criado_em
            LIMIT %s""",
        (*params, limite),
    ).fetchall()
    return [
        {
            **{k: r[k] for k in r.keys() if k not in ("diagnostico_id", "item_id")},
            "id": str(r["diagnostico_id"]),
            "item_id": str(r["item_id"]),
            "efeito_rotulo": ROTULO_EFEITO.get(r["efeito"], r["efeito"]),
        }
        for r in linhas
    ]
