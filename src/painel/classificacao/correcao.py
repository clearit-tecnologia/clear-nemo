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


def _atributos_atuais(con, classificacao_id: str, campo: str) -> list[Atributo]:
    """Atributos da versão vigente com a origem preservada (regra, llm ou humano), trecho e página."""
    saida = []
    for r in con.execute(
        "SELECT valor, origem, regra, trecho, pagina FROM classificacao.atributo WHERE classificacao_id = %s "
        "AND campo = %s ORDER BY id",
        (classificacao_id, campo),
    ):
        regra = r["regra"] if r["origem"] == "regra" else r["origem"]  # 'llm'/'humano' mantêm a origem
        saida.append(Atributo(campo, r["valor"], regra or "regra", trecho=r["trecho"], pagina=r["pagina"]))
    return saida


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
    perfil_codigos: frozenset[str] | None = None,
) -> tuple[str, int]:
    import getpass
    import socket

    if not justificativa or not justificativa.strip():
        raise CorrecaoInvalida("A correção exige justificativa")
    if not ator or not ator.strip():
        raise CorrecaoInvalida("A correção exige o autor")
    if tipo is not None and tipo not in TIPOS:
        raise CorrecaoInvalida(f"Tipo desconhecido: {tipo}")
    invalidos = sorted(set(tributos or []) - {"CBS", "IBS", "IS", "transicao"})
    if invalidos:
        raise CorrecaoInvalida(f"Tributo desconhecido: {', '.join(invalidos)}")
    if temas is not None and perfil_codigos is not None and set(temas) - perfil_codigos:
        raise CorrecaoInvalida(f"Tema fora do Perfil Fiscal: {', '.join(sorted(set(temas) - perfil_codigos))}")
    with con.transaction():
        # mesma trava da gravação: ninguém grava uma versão entre a leitura e a correção (revisões de 26/11)
        con.execute("SELECT pg_advisory_xact_lock(727030, hashtext(%s))", (item_id,))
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
        corrigidas = {d.tipo_data for d in novas_datas}
        mantidas = [
            DataRegra(
                r["tipo_data"],
                r["data"],
                r["trecho"],
                regra=r["origem"] if r["origem"] != "regra" else "regra_mantida",
                pagina=r["pagina"],
                expressao_relativa=r["expressao_relativa"],
            )
            for r in anteriores
            if r["tipo_data"] not in corrigidas
        ]
        todas = mantidas + novas_datas

        def atuais(campo: str) -> list[Atributo]:
            return _atributos_atuais(con, atual["id"], campo) if atual is not None else []

        attr_tipo = [Atributo("tipo", tipo, "humano")] if tipo is not None else atuais("tipo")
        attr_tributos = (
            [Atributo("tributo", x, "humano") for x in tributos] if tributos is not None else atuais("tributo")
        )
        attr_temas = [Atributo("tema", x, "humano") for x in temas] if temas is not None else atuais("tema")
        if atual is not None and atual["vigencia_estado"] == "nao_aplicavel" and not novas_datas:
            vig = "nao_aplicavel"
        else:
            vig = "identificada" if any(d.tipo_data == "vigencia" for d in todas) else "nao_identificada"
        nova = persistencia.NovaClassificacao(
            item_id=item_id,
            tipo=attr_tipo[0] if attr_tipo else None,
            tipo_detalhe=tipo_detalhe if tipo is not None else (atual["tipo_detalhe"] if atual else None),
            tributos=attr_tributos,
            temas=attr_temas,
            datas=todas,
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
                "tipo": nova.tipo.valor if nova.tipo else None,
                "tributos": sorted(a.valor for a in attr_tributos),
                "temas": sorted(a.valor for a in attr_temas),
                "vigencia_estado": vig,
                "datas": [{"tipo": d.tipo_data, "data": d.data.isoformat(), "trecho": d.trecho} for d in novas_datas],
                # até o SSO da 010, o autor é declarado: registra também quem rodou o comando e onde
                "operador_so": getpass.getuser(),
                "host": socket.gethostname(),
            },
            justificativa=justificativa,
            origem="cli",
        )
    return cid, numero
