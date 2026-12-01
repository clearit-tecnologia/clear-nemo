"""Montagem da entrada do diagnóstico por código (plano 005 §7.1, ADR-50 e ADR-56).

Lê, numa conexão só de leitura: o pedido, o item e o texto extraído (`carregar_item` da 002), a classificação
vigente e as datas tipadas (`classificacao.datas_vigentes`), o último diff da NT, o Perfil Fiscal e o Mapa de
Benefícios (003) e, se o processo injetar, o resumo agregado das tabelas de referência (nunca listas, P4).

Itens citáveis: o próprio item e até `relacionados.max` itens **oficiais** relacionados por regra (NT anterior
do diff e vínculos da coleta). Complementares nunca entram (Princípio 1).
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import psycopg

from painel.classificacao.tarefas import carregar_item, janela_de_texto
from painel.diagnostico.briefing import CampoAfetado
from painel.diagnostico.configuracao import ConfigDiagnostico
from painel.diagnostico.regras import prazos
from painel.diagnostico.validacao import ItemCitavel
from painel.nucleo.ia.privacidade import GuardaPrivacidade

MAX_DIFF = 20  # entradas por seção (plano 005 §7.1)


class EntradaIndisponivel(RuntimeError):
    """Falta algo de outra feature (pedido inexistente, item sem classificação)."""


@dataclass(frozen=True)
class Entrada:
    pedido: dict[str, Any]
    item_id: str
    titulo: str
    tipo_item: str | None
    nt_numero: str | None
    nt_versao: str | None
    datas: dict[str, date]
    janela: str
    citaveis: dict[str, ItemCitavel]
    campos_diff: list[CampoAfetado] = field(default_factory=list)
    diff_texto: str = "Sem diff de nota técnica."
    perfil_versao: str | None = None
    perfil_texto: str = "Perfil Fiscal não carregado."
    mapa_versao: str | None = None
    mapa_texto: str = "Mapa de Benefícios vazio."
    mapa_codigos: frozenset[str] = frozenset()
    resumo_texto: str = "Resumo agregado não disponível."

    def variaveis(self) -> tuple[dict[str, str], dict[str, str]]:
        """(texto_norma, contexto) para o `ServicoIA`: texto de norma é mascarado; contexto é conferido (P4)."""
        citaveis = "\n".join(f"{c.item_id}: {c.titulo}" for c in self.citaveis.values())
        ref = prazos.data_referencia(self.tipo_item, self.datas)
        metadados = {
            "tipo": self.tipo_item,
            "nota_tecnica": {"numero": self.nt_numero, "versao": self.nt_versao} if self.nt_numero else None,
            "relevancia": self.pedido["relevancia"],
            "datas": {k: v.isoformat() for k, v in sorted(self.datas.items())},
            "data_referencia": {"tipo": ref.tipo, "data": ref.data.isoformat() if ref.data else None},
        }
        texto_norma = {
            "titulo": self.titulo,
            "texto": self.janela,
            "itens_citaveis": citaveis,
            "diff": self.diff_texto,
        }
        contexto = {
            "perfil": self.perfil_texto,
            "mapa": self.mapa_texto,
            "resumo": self.resumo_texto,
            "metadados": json.dumps(metadados, ensure_ascii=False),
            "diagnosticos_relacionados": "Nenhum (reservado; RF33 fora do MVP).",
        }
        return texto_norma, contexto


def _citavel(con, armazenamento, item_id: str, guarda: GuardaPrivacidade) -> tuple[ItemCitavel, Any]:
    item, extracao_id = carregar_item(con, armazenamento, item_id)
    dv = None
    if extracao_id is not None:
        dv = con.execute(
            "SELECT documento_versao_id FROM classificacao.extracao WHERE id = %s", (extracao_id,)
        ).fetchone()["documento_versao_id"]
    ementa = str(item.metadados.get("ementa") or "")
    completo = "\n".join(p for p in (item.titulo, ementa, item.texto) if p)
    return ItemCitavel(
        item_id=item.item_id,
        papel=item.papel,
        titulo=item.titulo,
        texto=guarda.mascarar_norma(completo).texto,
        fonte_codigo=item.fonte_codigo,
        documento_versao_id=dv,
        paginas=tuple(guarda.mascarar_norma(p).texto for p in item.paginas),
    ), item


def montar(
    con: psycopg.Connection,
    *,
    pedido_id: str,
    armazenamento: Any,
    guarda: GuardaPrivacidade,
    cfg: ConfigDiagnostico,
    max_caracteres: int,
    leitor_perfil: Any | None = None,
    resumo: Callable[[psycopg.Connection], str] | None = None,
) -> Entrada:
    from painel.referencia import mapa as nmapa
    from painel.referencia.perfil import LeitorPerfil

    pedido = con.execute(
        """SELECT p.*, i.titulo, d.id AS diagnostico_id FROM diagnostico.pedido p
           JOIN coleta.item i ON i.id = p.item_id LEFT JOIN diagnostico.diagnostico d ON d.pedido_id = p.id
           WHERE p.id = %s""",
        (pedido_id,),
    ).fetchone()
    if pedido is None:
        raise EntradaIndisponivel(f"pedido de diagnóstico {pedido_id} inexistente")
    item_id = str(pedido["item_id"])
    principal, item = _citavel(con, armazenamento, item_id, guarda)
    if principal.papel != "oficial":  # o gatilho do pedido já impede; defesa em profundidade (DIA-01)
        raise EntradaIndisponivel(f"item {item_id} não é oficial")
    cl = con.execute(
        "SELECT tipo, nt_numero, nt_versao FROM classificacao.vigente WHERE item_id = %s", (item_id,)
    ).fetchone()
    if cl is None:
        raise EntradaIndisponivel(f"item {item_id} sem classificação vigente (002)")
    datas = prazos.datas_por_tipo(
        (r["tipo_data"], r["data"])
        for r in con.execute(
            "SELECT tipo_data, data FROM classificacao.datas_vigentes WHERE item_id = %s", (item_id,)
        ).fetchall()
    )

    citaveis = {principal.item_id: principal}
    relacionados: list[str] = []
    diff = con.execute("SELECT * FROM classificacao.ultimo_diff_nt WHERE item_id = %s", (item_id,)).fetchone()
    campos_diff: list[CampoAfetado] = []
    diff_texto = "Sem diff de nota técnica."
    if diff is not None:
        relacionados.append(str(diff["item_anterior_id"]))
        entradas = con.execute(
            """SELECT secao, operacao, chave, valor_anterior, valor_novo, pagina_nova FROM classificacao.diff_nt_entrada
               WHERE diff_id = %s AND secao IN ('campo', 'regra') ORDER BY secao, id""",
            (diff["id"],),
        ).fetchall()
        campos_diff = [CampoAfetado(e["chave"], e["operacao"], e["valor_anterior"], e["valor_novo"]) for e in entradas]
        linhas = []
        for secao in ("campo", "regra"):
            da_secao = [e for e in entradas if e["secao"] == secao]
            for e in da_secao[:MAX_DIFF]:
                linhas.append(
                    f"- [{secao}] {e['chave']} ({e['operacao']}): antes={e['valor_anterior'] or '—'}; "
                    f"depois={e['valor_novo'] or '—'}" + (f"; página {e['pagina_nova']}" if e["pagina_nova"] else "")
                )
            if len(da_secao) > MAX_DIFF:
                linhas.append(f"- [{secao}] e mais {len(da_secao) - MAX_DIFF} entrada(s)")
        diff_texto = (
            f"NT {diff['nt_numero']}: versão {diff['versao_anterior'] or '?'} → {diff['versao_nova'] or '?'}\n"
            + ("\n".join(linhas) or "Sem alteração estrutural em campos ou regras.")
        )
    for r in con.execute(
        """SELECT CASE WHEN v.item_origem_id = %(i)s THEN v.item_destino_id ELSE v.item_origem_id END AS outro
           FROM coleta.vinculo v WHERE %(i)s IN (v.item_origem_id, v.item_destino_id) ORDER BY v.id""",
        {"i": item_id},
    ).fetchall():
        relacionados.append(str(r["outro"]))
    for rel in relacionados:
        if len(citaveis) >= 1 + cfg.relacionados.max or rel in citaveis:
            continue
        c, _ = _citavel(con, armazenamento, rel, guarda)
        if c.papel == "oficial":  # complementar nunca é citável (Princípio 1)
            citaveis[c.item_id] = c

    leitor = leitor_perfil or LeitorPerfil()
    perfil = leitor.vigente(con)  # PerfilAusente sobe: quem chama decide adiar
    mapa = nmapa.mapa_vigente(con)
    mapa_texto = "\n".join(f"{b.codigo}: {b.nome}; {b.status}" for b in mapa.beneficios) or "Mapa de Benefícios vazio."
    return Entrada(
        pedido=dict(pedido),
        item_id=item_id,
        titulo=item.titulo,
        tipo_item=cl["tipo"],
        nt_numero=cl["nt_numero"],
        nt_versao=cl["nt_versao"],
        datas=datas,
        janela=janela_de_texto(item, max_caracteres) if item.paginas else (principal.texto[:max_caracteres]),
        citaveis=citaveis,
        campos_diff=campos_diff,
        diff_texto=diff_texto,
        perfil_versao=perfil.versao,
        perfil_texto=perfil.texto_para_ia,
        mapa_versao=f"mapa-{mapa.revisao}/{mapa.sha256[:12]}",
        mapa_texto=mapa_texto,
        mapa_codigos=mapa.codigos,
        resumo_texto=resumo(con) if resumo is not None else "Resumo agregado não disponível.",
    )
