"""Pipeline de uma avaliação (plano 004 §4): leitura do item, camada 1, camada 2 e consolidação.

As mesmas funções servem à fila (`consumidor`), à reavaliação diária, ao serviço humano e à semente da demo, para
que a regra seja uma só. Leitura e montagem não gravam nada; quem grava é `persistencia.gravar`, na transação de
quem chama.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import psycopg

from painel.relevancia import camada1, elevacao
from painel.relevancia.camada2 import EntradaCamada2, ResultadoCamada2
from painel.relevancia.config import ConfigRelevancia
from painel.relevancia.datas import DataReferencia, data_referencia
from painel.relevancia.persistencia import NovaAvaliacao
from painel.relevancia.tipos import MOTIVOS_DE_PRAZO, Motivo

CHAVES_RESUMO = ("ementa", "resumo", "descricao")


@dataclass(frozen=True)
class EntradaItem:
    item_id: str
    titulo: str
    papel: str
    natureza: str
    trilha: str
    fonte_codigo: str
    linha_de_base: bool
    classificacao_id: str
    tipo_item: str | None
    tributos: tuple[str, ...]
    temas: tuple[str, ...]
    datas: tuple[dict[str, Any], ...]
    resumo: str = ""
    paginas: tuple[str, ...] = ()
    extracao_id: int | None = None
    diff_nt_id: int | None = None
    diff_tabela_id: int | None = None
    leiaute_resolvido: bool = False
    metadados: dict[str, Any] = field(default_factory=dict)

    def para_camada1(self) -> camada1.EntradaCamada1:
        return camada1.EntradaCamada1(
            papel=self.papel,
            trilha=self.trilha,
            fonte_codigo=self.fonte_codigo,
            titulo=self.titulo,
            ementa=self.resumo,
            paginas=self.paginas,
            temas=self.temas,
            tributos=self.tributos,
        )

    def para_camada2(self, reforcos: tuple[Motivo, ...] = ()) -> EntradaCamada2:
        return EntradaCamada2(
            item_id=self.item_id,
            papel=self.papel,
            titulo=self.titulo,
            resumo=self.resumo,
            paginas=self.paginas if self.papel == "oficial" else (),
            tipo_item=self.tipo_item,
            tributos=self.tributos,
            temas=self.temas,
            leiaute_resolvido=self.leiaute_resolvido,
            sinais=tuple(f"{m.termo} sem termo territorial (só reforço, D004-03)" for m in reforcos),
        )

    def data_referencia(self, hoje: date) -> DataReferencia | None:
        return data_referencia(self.datas, self.tipo_item, hoje)


# ---- leitura ------------------------------------------------------------------------------------


def carregar_entrada(
    con: psycopg.Connection,
    armazenamento,
    item_id: str,
    *,
    diff_nt_id: int | None = None,
    diff_tabela_id: int | None = None,
) -> EntradaItem | None:
    """Item + classificação vigente + datas + texto extraído + último diff. None se o item não foi classificado.

    Sem `armazenamento` (reavaliação diária, só regras), o texto extraído não é lido."""
    i = con.execute(
        """SELECT i.id::text, i.titulo, i.papel, i.natureza, i.trilha, i.linha_de_base,
                  o.fonte_codigo, o.metadados
             FROM coleta.item i
             LEFT JOIN LATERAL (SELECT fonte_codigo, metadados FROM coleta.ocorrencia
                                 WHERE item_id = i.id ORDER BY id LIMIT 1) o ON true
            WHERE i.id = %s""",
        (item_id,),
    ).fetchone()
    if i is None:
        raise LookupError(f"item {item_id} não existe")
    c = con.execute("SELECT * FROM classificacao.vigente WHERE item_id = %s", (item_id,)).fetchone()
    if c is None:
        return None
    datas = tuple(
        dict(r)
        for r in con.execute(
            "SELECT tipo_data, data, trecho, pagina FROM classificacao.datas_vigentes WHERE item_id = %s ORDER BY data",
            (item_id,),
        ).fetchall()
    )
    paginas: tuple[str, ...] = ()
    if armazenamento is not None and c["extracao_id"] is not None and i["papel"] == "oficial":
        e = con.execute(
            "SELECT texto_sha256 FROM classificacao.extracao WHERE id = %s AND resultado = 'sucesso'",
            (c["extracao_id"],),
        ).fetchone()
        if e is not None:
            paginas = tuple(pg["texto"] for pg in json.loads(armazenamento.abrir(e["texto_sha256"]))["paginas"])
    nt = (
        con.execute("SELECT * FROM classificacao.diff_nt WHERE id = %s", (diff_nt_id,)).fetchone()
        if diff_nt_id
        else con.execute("SELECT * FROM classificacao.ultimo_diff_nt WHERE item_id = %s", (item_id,)).fetchone()
    )
    tab = (
        con.execute("SELECT * FROM classificacao.diff_tabela WHERE id = %s", (diff_tabela_id,)).fetchone()
        if diff_tabela_id
        else con.execute("SELECT * FROM classificacao.ultimo_diff_tabela WHERE item_id = %s", (item_id,)).fetchone()
    )
    leiaute = bool(nt and nt["qtd_campos"] + nt["qtd_regras"] > 0) or bool(
        tab and tab["qtd_incluidos"] + tab["qtd_removidos"] + tab["qtd_alterados"] > 0
    )
    metadados = dict(i["metadados"] or {})
    resumo = next((str(metadados[k]) for k in CHAVES_RESUMO if metadados.get(k)), "")
    return EntradaItem(
        item_id=i["id"],
        titulo=i["titulo"],
        papel=i["papel"],
        natureza=i["natureza"],
        trilha=i["trilha"],
        fonte_codigo=i["fonte_codigo"] or "",
        linha_de_base=i["linha_de_base"],
        classificacao_id=str(c["id"]),
        tipo_item=c["tipo"],
        tributos=tuple(c["tributos"]),
        temas=tuple(c["temas"]),
        datas=datas,
        resumo=resumo,
        paginas=paginas,
        extracao_id=c["extracao_id"],
        diff_nt_id=nt["id"] if nt else None,
        diff_tabela_id=tab["id"] if tab else None,
        leiaute_resolvido=leiaute,
        metadados=metadados,
    )


def datas_confirmadas(con: psycopg.Connection, item_id: str) -> set[date]:
    """Datas para as quais o descarte já foi confirmado (CA004-18) ou decidido por pessoa como `nao_se_aplica`."""
    return {
        r["data_referencia"]
        for r in con.execute(
            """SELECT data_referencia FROM relevancia.decisao_sinalizacao
                WHERE item_id = %(i)s AND decisao = 'confirmar_descarte'
               UNION
               SELECT data_referencia FROM relevancia.avaliacao
                WHERE item_id = %(i)s AND origem = 'humano' AND relevancia_final = 'nao_se_aplica'
                  AND data_referencia IS NOT NULL""",
            {"i": item_id},
        ).fetchall()
    }


# ---- montagem -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class Base:
    """Relevância de base (camada) e o que a sustenta, antes da consolidação."""

    camada: str
    origem: str
    relevancia: str
    motivos: tuple[Motivo, ...]  # motivo da camada (+ reforços); sem elevações
    estrutural: bool
    justificativa: str | None = None
    trechos_ia: tuple[tuple[str, str | None, str, int | None], ...] = ()
    descartes_ia: tuple = ()
    ia: ResultadoCamada2 | None = None
    camada2_origem_id: str | None = None
    ia_chamada_id: int | None = None
    prompt_versao: int | None = None
    schema_versao: int | None = None
    modelo: str | None = None
    adaptador: str | None = None


def base_camada1(e: EntradaItem, r1: camada1.ResultadoCamada1) -> Base:
    assert r1.relevancia is not None and r1.motivo is not None
    return Base("1", "regra", r1.relevancia, (r1.motivo, *r1.reforcos), e.leiaute_resolvido)


def base_camada2(e: EntradaItem, r2: ResultadoCamada2, reforcos: tuple[Motivo, ...], cfg: ConfigRelevancia) -> Base:
    primeiro, pagina = r2.trechos[0]
    motivo = Motivo(
        "camada2",
        cfg.regra(f"camada2/prompt-v{r2.prompt_versao}"),
        detalhe=r2.relevancia,
        trecho=primeiro,
        pagina=pagina,
    )
    trechos = (
        [("justificativa", None, t, p) for t, p in r2.trechos]
        + [("tema", c, t, p) for c, t, p in r2.temas]
        + [("alteracao", tipo, t, p) for tipo, t, p in r2.alteracoes]
    )
    return Base(
        "2",
        "ia",
        r2.relevancia,
        (motivo, *reforcos),
        r2.estrutural or e.leiaute_resolvido,
        justificativa=r2.justificativa,
        trechos_ia=tuple(trechos),
        descartes_ia=r2.descartes,
        ia=r2,
        ia_chamada_id=r2.ia_chamada_id,
        prompt_versao=r2.prompt_versao,
        schema_versao=r2.schema_versao,
        modelo=r2.modelo,
        adaptador=r2.adaptador,
    )


def base_da_vigente(
    v: dict[str, Any],
    motivos: list[Motivo],
    trechos: list[tuple[str, str | None, str, int | None]],
    leiaute: bool | None = None,
) -> Base:
    """Reaproveita a camada da avaliação vigente (reavaliação diária e camada 2 com texto e perfil iguais).

    `leiaute=None` mantém o `estrutural` gravado; com um diff novo, recalcula a partir das alterações validadas."""
    estrutural = v["estrutural"] if leiaute is None else (leiaute or any(t[0] == "alteracao" for t in trechos))
    return Base(
        v["camada"],
        v["origem"] if v["camada"] != "humano" else "humano",
        v["relevancia_camada"],
        tuple(m for m in motivos if m.codigo not in MOTIVOS_DE_PRAZO),
        estrutural,
        justificativa=v["justificativa"],
        trechos_ia=tuple(trechos),
        camada2_origem_id=(v["camada2_origem_id"] or v["id"]) if v["camada"] == "2" else None,
        ia_chamada_id=v["ia_chamada_id"],
        prompt_versao=v["prompt_versao"],
        schema_versao=v["schema_versao"],
        modelo=v["modelo"],
        adaptador=v["adaptador"],
    )


def montar(
    e: EntradaItem,
    base: Base,
    cfg: ConfigRelevancia,
    hoje: date,
    gatilho: str,
    *,
    perfil_versao: str | None,
    origem: str | None = None,
    confirmadas: set[date] | frozenset[date] = frozenset(),
    relevancia_anterior: str | None = None,
    ator: str = "sistema",
) -> tuple[NovaAvaliacao, elevacao.Consolidacao]:
    """Consolida (regras de prazo, por código) e devolve a avaliação pronta para gravar."""
    data = e.data_referencia(hoje)
    principal = base.motivos[0]
    cons = elevacao.consolidar(
        elevacao.EntradaConsolidacao(
            relevancia_camada=base.relevancia,
            data=data,
            estrutural=base.estrutural,
            hoje=hoje,
            motivo_descarte=principal.rotulo,
            data_descarte_confirmado=data.data if data is not None and data.data in confirmadas else None,
            relevancia_anterior=relevancia_anterior,
        ),
        cfg,
    )
    nova = NovaAvaliacao(
        item_id=e.item_id,
        titulo=e.titulo,
        papel=e.papel,
        natureza=e.natureza,
        linha_de_base=e.linha_de_base,
        origem=origem or base.origem,
        gatilho=gatilho,
        camada=base.camada,
        relevancia_camada=base.relevancia,
        relevancia_final=cons.relevancia_final,
        motivos=[*cons.motivos, *base.motivos],
        classificacao_id=e.classificacao_id,
        regras_versao=cfg.regras_versao,
        data_avaliacao=hoje,
        justificativa=base.justificativa,
        data=data,
        dias=cons.dias,
        estrutural=base.estrutural,
        extracao_id=e.extracao_id,
        diff_nt_id=e.diff_nt_id,
        diff_tabela_id=e.diff_tabela_id,
        camada2_origem_id=base.camada2_origem_id,
        ia_chamada_id=base.ia_chamada_id,
        prompt_versao=base.prompt_versao,
        schema_versao=base.schema_versao,
        modelo=base.modelo,
        adaptador=base.adaptador,
        perfil_versao=perfil_versao,
        trechos_ia=list(base.trechos_ia),
        descartes_ia=list(base.descartes_ia),
        sinalizacao=cons.sinalizacao,
        ator=ator,
    )
    return nova, cons
