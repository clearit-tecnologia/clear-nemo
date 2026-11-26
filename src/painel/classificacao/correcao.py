"""Correção humana da classificação (CA002-08, D002-15 respondida: trecho da norma obrigatório).

Cria a versão N+1 com origem `humano`, preserva a anterior e registra auditoria (antes, depois,
autor e justificativa). Cada data informada exige o trecho da norma, que precisa existir no texto
extraído do item ou, se o item não tem texto (manchete, proposição), no título ou na ementa.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Literal

import psycopg

from painel.classificacao import persistencia
from painel.classificacao.regras import Atributo, DataRegra
from painel.nucleo import auditoria
from painel.nucleo import texto as ntexto
from painel.nucleo.arquivos import Armazenamento

TIPOS = {
    "lei",
    "decreto",
    "resolucao",
    "ato_conjunto",
    "ato_tecnico",
    "nota_tecnica",
    "release",
    "noticia",
    "tabela",
    "proposicao",
    "outro",
}


class CorrecaoInvalida(ValueError):
    pass


@dataclass(frozen=True)
class DataInformada:
    tipo_data: Literal["vigencia", "homologacao", "producao", "prazo"]
    data: date
    trecho: str
    observacao: str | None = None


def texto_do_item(con: psycopg.Connection, armazenamento: Armazenamento, item_id: str) -> str:
    import json

    ext = con.execute(
        """SELECT texto_sha256 FROM classificacao.extracao WHERE item_id = %s AND resultado = 'sucesso'
           ORDER BY id DESC LIMIT 1""",
        (item_id,),
    ).fetchone()
    partes = []
    if ext:
        dados = json.loads(armazenamento.abrir(ext["texto_sha256"]))
        partes += [p["texto"] for p in dados["paginas"]]
    item = con.execute("SELECT titulo FROM coleta.item WHERE id = %s", (item_id,)).fetchone()
    if item is None:
        raise CorrecaoInvalida(f"Item desconhecido: {item_id}")
    partes.append(item["titulo"])
    for oc in con.execute("SELECT metadados FROM coleta.ocorrencia WHERE item_id = %s", (item_id,)):
        if oc["metadados"].get("ementa"):
            partes.append(str(oc["metadados"]["ementa"]))
    return "\n".join(partes)


def corrigir(
    con: psycopg.Connection,
    armazenamento: Armazenamento,
    item_id: str,
    *,
    ator: str,
    justificativa: str,
    datas: list[DataInformada] | None = None,
    tipo: str | None = None,
    tipo_detalhe: str | None = None,
    tributos: list[str] | None = None,
    temas: list[str] | None = None,
) -> tuple[str, int]:
    if not justificativa or not justificativa.strip():
        raise CorrecaoInvalida("A correção exige justificativa")
    if not ator or not ator.strip():
        raise CorrecaoInvalida("A correção exige o autor")
    if tipo is not None and tipo not in TIPOS:
        raise CorrecaoInvalida(f"Tipo desconhecido: {tipo}")
    with con.transaction():
        atual = con.execute("SELECT * FROM classificacao.vigente WHERE item_id = %s", (item_id,)).fetchone()
        texto = texto_do_item(con, armazenamento, item_id)
        novas_datas: list[DataRegra] = []
        for d in datas or []:
            if not d.trecho or not d.trecho.strip():
                raise CorrecaoInvalida("Toda data corrigida exige o trecho da norma (D002-15)")
            if not ntexto.contem_trecho(texto, d.trecho):
                raise CorrecaoInvalida("O trecho informado não está no texto do item; copie o trecho da norma")
            if not ntexto.data_no_trecho(d.data, d.trecho):
                raise CorrecaoInvalida(f"A data {d.data:%d/%m/%Y} não aparece no trecho informado")
            novas_datas.append(DataRegra(d.tipo_data, d.data, d.trecho.strip(), regra="humano"))
        anteriores = []
        if atual is not None:
            anteriores = con.execute(
                "SELECT tipo_data, data, trecho, pagina, expressao_relativa, origem FROM classificacao.data "
                "WHERE classificacao_id = %s",
                (atual["id"],),
            ).fetchall()
        tipos_corrigidos = {d.tipo_data for d in novas_datas}
        mantidas = [
            DataRegra(
                r["tipo_data"],
                r["data"],
                r["trecho"],
                regra=f"{r['origem']}_mantida",
                pagina=r["pagina"],
                expressao_relativa=r["expressao_relativa"],
            )
            for r in anteriores
            if r["tipo_data"] not in tipos_corrigidos
        ]
        todas = mantidas + novas_datas
        tipo_final = tipo if tipo is not None else (atual["tipo"] if atual else None)
        if atual is not None and atual["vigencia_estado"] == "nao_aplicavel" and not novas_datas:
            vig = "nao_aplicavel"
        else:
            vig = "identificada" if any(d.tipo_data == "vigencia" for d in todas) else "nao_identificada"
        nova = persistencia.NovaClassificacao(
            item_id=item_id,
            tipo=Atributo("tipo", tipo_final, "humano") if tipo_final else None,
            tipo_detalhe=tipo_detalhe if tipo is not None else (atual["tipo_detalhe"] if atual else None),
            tributos=[
                Atributo("tributo", t, "humano")
                for t in (tributos if tributos is not None else (atual["tributos"] if atual else []))
            ],
            temas=[
                Atributo("tema", t, "humano")
                for t in (temas if temas is not None else (atual["temas"] if atual else []))
            ],
            datas=[
                DataRegra(
                    d.tipo_data,
                    d.data,
                    d.trecho,
                    regra="humano" if d.regra == "humano" else (d.regra.split("_mantida")[0] + "_mantida"),
                    pagina=d.pagina,
                    expressao_relativa=d.expressao_relativa,
                )
                for d in todas
            ],
            vigencia_estado=vig,
            regras_versao=atual["regras_versao"] if atual else "humano",
            origem="humano",
            extracao_id=atual["extracao_id"] if atual else None,
            perfil_versao=atual["perfil_versao"] if atual else None,
            nt_portal=atual["nt_portal"] if atual else None,
            nt_numero=atual["nt_numero"] if atual else None,
            nt_versao=atual["nt_versao"] if atual else None,
            linha_de_base=bool(atual and atual["linha_de_base"]),
            ator=ator.strip(),
            justificativa=justificativa.strip(),
        )
        cid, numero = persistencia.gravar(con, nova)
        auditoria.registrar(
            con,
            ator=ator,
            tipo_ator="pessoa",
            entidade="classificacao.classificacao",
            entidade_id=item_id,
            operacao="corrigir",
            antes={
                "numero": atual["numero"],
                "tipo": atual["tipo"],
                "tributos": atual["tributos"],
                "temas": atual["temas"],
                "vigencia_estado": atual["vigencia_estado"],
                "datas": [{"tipo": r["tipo_data"], "data": r["data"].isoformat()} for r in anteriores],
            }
            if atual
            else None,
            depois={
                "numero": numero,
                "tipo": tipo_final,
                "vigencia_estado": vig,
                "datas": [{"tipo": d.tipo_data, "data": d.data.isoformat(), "trecho": d.trecho} for d in novas_datas],
            },
            justificativa=justificativa,
            origem="cli",
        )
    return cid, numero
