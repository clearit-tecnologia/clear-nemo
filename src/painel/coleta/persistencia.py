"""Persistência transacional de uma execução de coleta (plano 001 §4, passo 5).

Numa transação: itens, ocorrências, documentos e versões, capítulos, tramitações, vínculos,
**eventos** (outbox) e, por último, a captura (FKs e gatilhos de papel são adiados ao COMMIT,
assim a captura nasce já com o resultado e a contagem de itens novos).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from painel.coleta.chaves import chave_por_hash
from painel.coleta.contrato import (
    Anexo,
    Candidato,
    CapituloColetado,
    EstadoAnterior,
    FalhaColeta,
    FonteVigente,
    ResultadoColeta,
)
from painel.nucleo import eventos, logs
from painel.nucleo.arquivos import Armazenamento
from painel.nucleo.eventos import esquemas

log = logging.getLogger(__name__)
ORIGEM = "coletor"


@dataclass
class Execucao:
    fonte: FonteVigente
    disparo: str
    iniciada_em: datetime
    capturada_em: datetime
    duracao_ms: int
    tentativas: int


@dataclass
class _Contagem:
    linha_de_base: bool = False
    itens_novos: int = 0
    versoes_novas: int = 0
    ocorrencias_novas: int = 0
    tramitacoes_novas: int = 0
    eventos: list[int] = field(default_factory=list)


# ---- estado anterior ------------------------------------------------------------------------


def estado_anterior(con: psycopg.Connection, fonte: FonteVigente) -> EstadoAnterior:
    ult = con.execute(
        """SELECT hash_normalizado, versao_normalizacao, metadados, capturada_em FROM coleta.captura
           WHERE fonte_codigo = %s AND resultado IN ('sucesso', 'sem_mudanca') AND disparo <> 'refiltragem'
           ORDER BY id DESC LIMIT 1""",
        (fonte.codigo,),
    ).fetchone()
    historico = [
        int(r["n"])
        for r in con.execute(
            """SELECT coalesce((metadados->>'total_candidatos')::int, 0) AS n FROM coleta.captura
               WHERE fonte_codigo = %s AND resultado IN ('sucesso', 'sem_mudanca') AND disparo <> 'refiltragem'
               ORDER BY id DESC LIMIT 3""",
            (fonte.codigo,),
        )
    ]
    urls = frozenset(
        r["url"] for r in con.execute("SELECT url FROM coleta.ocorrencia WHERE fonte_codigo = %s", (fonte.codigo,))
    )
    anexos = {
        r["url"]: dict(r)
        for r in con.execute(
            """SELECT d.url, dv.sha256, v.etag, v.last_modified, v.verificado_em
               FROM coleta.documento d
               JOIN LATERAL (SELECT sha256 FROM coleta.documento_versao x WHERE x.documento_id = d.id
                             ORDER BY numero DESC LIMIT 1) dv ON true
               LEFT JOIN coleta.documento_verificacao v ON v.documento_id = d.id
               WHERE d.id IN (SELECT dd.id FROM coleta.documento dd JOIN coleta.documento_versao vv
                              ON vv.documento_id = dd.id JOIN coleta.captura c ON c.id = vv.captura_id
                              WHERE c.fonte_codigo = %s)""",
            (fonte.codigo,),
        )
    }
    capitulos = [
        dict(r)
        for r in con.execute(
            """SELECT cv.* FROM coleta.capitulo_versao cv
               WHERE cv.documento_versao_id = (
                 SELECT dv.id FROM coleta.documento_versao dv JOIN coleta.captura c ON c.id = dv.captura_id
                 JOIN coleta.capitulo_versao x ON x.documento_versao_id = dv.id
                 WHERE c.fonte_codigo = %s ORDER BY dv.id DESC LIMIT 1)
               ORDER BY cv.ordem""",
            (fonte.codigo,),
        )
    ]
    proposicoes: dict[str, dict[str, Any]] = {}
    for r in con.execute(
        """SELECT coalesce(o.metadados->>'chave', i.chave_canonica) AS chave, i.id::text AS item_id,
                  o.metadados->>'id_externo' AS id_externo,
                  array_agg(t.id_externo) FILTER (WHERE t.id IS NOT NULL) AS tramitacoes
           FROM coleta.ocorrencia o JOIN coleta.item i ON i.id = o.item_id
           LEFT JOIN coleta.evento_tramitacao t ON t.ocorrencia_id = o.id
           WHERE o.fonte_codigo = %s AND i.natureza = 'proposicao'
           GROUP BY 1, i.id, o.metadados->>'id_externo'""",
        (fonte.codigo,),
    ):
        proposicoes[r["chave"]] = {
            "item_id": r["item_id"],
            "id_externo": r["id_externo"],
            "tramitacoes": set(r["tramitacoes"] or []),
        }
    refazer = con.execute(
        "SELECT max(criado_em) AS em FROM coleta.refazer_linha_de_base WHERE fonte_codigo = %s", (fonte.codigo,)
    ).fetchone()["em"]
    refazer_agora = bool(refazer and ult and refazer > ult["capturada_em"])
    return EstadoAnterior(
        refazer_linha_de_base=refazer_agora,
        # refazer: o coletor reavalia a página inteira, como numa primeira coleta
        hash_normalizado=ult["hash_normalizado"] if ult and not refazer_agora else None,
        versao_normalizacao=ult["versao_normalizacao"] if ult else None,
        urls_conhecidas=urls,
        anexos_conhecidos=anexos,
        itens_historico=[] if refazer_agora else historico,  # refazer também reinicia a quebra silenciosa
        metadados=dict(ult["metadados"]) if ult else {},
        capitulos=capitulos,
        proposicoes=proposicoes,
    )


def _proximo_id_captura(con: psycopg.Connection) -> int:
    return con.execute("SELECT nextval('coleta.captura_id_seq') AS id").fetchone()["id"]


def _ultimo_sucesso(con: psycopg.Connection, codigo: str) -> datetime | None:
    r = con.execute(
        "SELECT max(capturada_em) AS m FROM coleta.captura WHERE fonte_codigo = %s AND resultado <> 'falha' "
        "AND disparo <> 'refiltragem'",
        (codigo,),
    ).fetchone()
    return r["m"]


def _publicar(con, cont: _Contagem, evento: esquemas.Evento, chave: str | None = None) -> None:
    cont.eventos.append(eventos.publicar(con, evento, origem=ORIGEM, chave_agrupamento=chave))


# ---- sucesso --------------------------------------------------------------------------------


def gravar_sucesso(
    con: psycopg.Connection,
    armazenamento: Armazenamento,
    exe: Execucao,
    res: ResultadoColeta,
    anterior: EstadoAnterior,
    *,
    forcar_linha_de_base: bool = False,
    origem_edicao: str = "coleta",
) -> tuple[int, str, int]:
    """Grava uma execução bem-sucedida. Devolve (captura_id, resultado, itens_novos)."""
    fonte = exe.fonte
    with con.transaction():
        captura_id = _proximo_id_captura(con)
        primeira = anterior.hash_normalizado is None or forcar_linha_de_base or anterior.refazer_linha_de_base
        for ed in res.edicoes_inlabs:  # D001-15: todo ZIP arquivado, com as contagens por etapa
            zip_sha = ed.zip_sha256 or armazenamento.salvar(
                con, ed.zip.conteudo, tipo_mime="application/zip", nome_original=ed.zip.nome_original
            )
            con.execute(
                """INSERT INTO coleta.inlabs_edicao (data, secao, zip_sha256, total_materias, etapa1, etapa2,
                     filtro_versao, origem, captura_id, criado_em) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                (
                    ed.data,
                    ed.secao,
                    zip_sha,
                    ed.total_materias,
                    ed.etapa1,
                    ed.etapa2,
                    ed.filtro_versao,
                    origem_edicao,
                    captura_id,
                    exe.capturada_em,
                ),
            )
        cont = _Contagem(linha_de_base=primeira)
        for cand in res.candidatos:
            if fonte.papel == "oficial":
                _candidato_oficial(con, armazenamento, exe, captura_id, cand, primeira, cont)
            elif cand.natureza == "proposicao":
                _proposicao(con, exe, captura_id, cand, primeira, cont)
            else:
                _manchete(con, exe, captura_id, cand, primeira, cont)
        for rev in res.revalidacoes:
            _revalidar(
                con,
                armazenamento,
                exe,
                captura_id,
                rev.documento_url,
                rev.anexo,
                rev.etag,
                rev.last_modified,
                cont,
            )
        if res.capitulos_documento is not None:
            _capitulos(
                con,
                armazenamento,
                exe,
                captura_id,
                *res.capitulos_documento,
                anterior,
                primeira,
                cont,
                chave_documento=res.metadados.get("chave_documento"),
            )

        mudou = (
            res.hash_normalizado != anterior.hash_normalizado or res.versao_normalizacao != anterior.versao_normalizacao
        )
        resultado = (
            "sucesso"
            if (mudou or cont.itens_novos or cont.versoes_novas or cont.ocorrencias_novas or cont.tramitacoes_novas)
            else "sem_mudanca"
        )
        conteudo_sha = None
        if res.conteudo is not None and fonte.papel == "oficial" and mudou:
            conteudo_sha = armazenamento.salvar(
                con,
                res.conteudo.conteudo,
                tipo_mime=res.conteudo.tipo_mime,
                nome_original=res.conteudo.nome_original,
            )
        metadados = dict(res.metadados)
        if res.total_candidatos is not None:
            metadados["total_candidatos"] = res.total_candidatos
        con.execute(
            """INSERT INTO coleta.captura (id, fonte_versao_id, fonte_codigo, url, disparo, iniciada_em, capturada_em,
                 resultado, tentativas, duracao_ms, hash_normalizado, versao_normalizacao, publicado_em,
                 itens_novos, conteudo_sha256, linha_de_base, metadados)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (
                captura_id,
                fonte.id,
                fonte.codigo,
                res.url,
                exe.disparo,
                exe.iniciada_em,
                exe.capturada_em,
                resultado,
                exe.tentativas,
                exe.duracao_ms,
                res.hash_normalizado,
                res.versao_normalizacao,
                res.publicado_em,
                cont.itens_novos,
                conteudo_sha,
                primeira,
                Jsonb(logs.higienizar(metadados)),
            ),
        )
        _talvez_normalizada(con, exe, captura_id, cont)
        if primeira and not forcar_linha_de_base:
            _publicar(
                con,
                cont,
                esquemas.LinhaDeBaseConcluida(
                    fonte_codigo=fonte.codigo,
                    captura_id=captura_id,
                    itens=cont.itens_novos,
                    refeita=anterior.refazer_linha_de_base,
                ),
            )
    return captura_id, resultado, cont.itens_novos


def _talvez_normalizada(con, exe: Execucao, captura_id: int, cont: _Contagem) -> None:
    if exe.disparo == "refiltragem":
        return  # refiltragem não acessa a fonte: não diz nada sobre a saúde da coleta
    r = con.execute(
        """SELECT min(capturada_em) AS desde, count(*) AS n FROM coleta.captura
           WHERE fonte_codigo = %(f)s AND resultado = 'falha'
             AND id > coalesce((SELECT max(id) FROM coleta.captura
                                WHERE fonte_codigo = %(f)s AND resultado <> 'falha' AND id <> %(c)s), 0)""",
        {"f": exe.fonte.codigo, "c": captura_id},
    ).fetchone()
    if r["n"]:
        _publicar(
            con,
            cont,
            esquemas.FonteNormalizada(
                fonte_codigo=exe.fonte.codigo,
                fonte_nome=exe.fonte.nome,
                voltou_em=exe.capturada_em,
                falhou_desde=r["desde"],
            ),
            chave=f"falha:{exe.fonte.codigo}",
        )


def _nova_ocorrencia(
    con,
    exe: Execucao,
    captura_id: int,
    item_id: str,
    cand: Candidato,
    cont: _Contagem,
    metadados: dict[str, Any] | None = None,
) -> int | None:
    linha = con.execute(
        """INSERT INTO coleta.ocorrencia (item_id, fonte_versao_id, fonte_codigo, captura_id, url, titulo_na_fonte,
             publicado_em, capturado_em, metadados)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
           ON CONFLICT (fonte_codigo, url) DO NOTHING RETURNING id""",
        (
            item_id,
            exe.fonte.id,
            exe.fonte.codigo,
            captura_id,
            cand.url,
            cand.titulo,
            cand.publicado_em,
            exe.capturada_em,
            Jsonb(logs.higienizar(metadados if metadados is not None else cand.metadados)),
        ),
    ).fetchone()
    if linha is None:
        return None
    cont.ocorrencias_novas += 1
    return linha["id"]


def _novo_item(
    con, exe: Execucao, captura_id: int, cand: Candidato, chave: str | None, primeira: bool, cont: _Contagem
) -> str:
    trilha = cand.trilha or exe.fonte.trilha
    item_id = con.execute(
        """INSERT INTO coleta.item (papel, natureza, trilha, chave_canonica, chave_referida, titulo, publicado_em,
             linha_de_base, captura_id)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id::text""",
        (
            exe.fonte.papel,
            cand.natureza,
            trilha,
            chave,
            cand.chave_referida,
            cand.titulo,
            cand.publicado_em,
            primeira,
            captura_id,
        ),
    ).fetchone()["id"]
    cont.itens_novos += 1
    _publicar(
        con,
        cont,
        esquemas.ItemCriado(
            item_id=item_id,
            papel=exe.fonte.papel,
            natureza=cand.natureza,
            trilha=trilha,
            fonte_codigo=exe.fonte.codigo,
            linha_de_base=primeira,
        ),
    )
    return item_id


def _versionar(
    con,
    armazenamento: Armazenamento,
    exe: Execucao,
    captura_id: int,
    item_id: str,
    url: str,
    anexo: Anexo,
    cont: _Contagem,
    *,
    tabela: bool = False,
) -> bool:
    """Garante documento para a URL e cria versão nova se o hash mudou. Devolve True se criou versão."""
    sha = armazenamento.salvar(con, anexo.conteudo, tipo_mime=anexo.tipo_mime, nome_original=anexo.nome_original)
    doc = con.execute("SELECT id, item_id::text FROM coleta.documento WHERE url = %s", (url,)).fetchone()
    if doc is None:
        doc = con.execute(
            "INSERT INTO coleta.documento (url, item_id) VALUES (%s, %s) RETURNING id, item_id::text",
            (url, item_id),
        ).fetchone()
    ultima = con.execute(
        "SELECT id, numero, sha256 FROM coleta.documento_versao WHERE documento_id = %s ORDER BY numero DESC LIMIT 1",
        (doc["id"],),
    ).fetchone()
    if ultima is not None and ultima["sha256"] == sha:
        return False
    numero = (ultima["numero"] + 1) if ultima else 1
    versao_id = con.execute(
        """INSERT INTO coleta.documento_versao (documento_id, numero, sha256, captura_id, capturado_em, metadados)
           VALUES (%s, %s, %s, %s, %s, %s) RETURNING id""",
        (doc["id"], numero, sha, captura_id, exe.capturada_em, Jsonb(logs.higienizar(anexo.metadados))),
    ).fetchone()["id"]
    cont.versoes_novas += 1
    comum = {
        "documento_id": doc["id"],
        "documento_versao_id": versao_id,
        "versao_anterior_id": ultima["id"] if ultima else None,
        "item_id": doc["item_id"],
        "sha256": sha,
        "sha256_anterior": ultima["sha256"] if ultima else None,
        "linha_de_base": cont.linha_de_base,
    }
    if tabela:
        _publicar(con, cont, esquemas.TabelaNovaVersao(**comum, fonte_codigo=exe.fonte.codigo))
    else:
        _publicar(con, cont, esquemas.DocumentoNovaVersao(**comum))
    _registrar_verificacao(
        con, doc["id"], exe.capturada_em, anexo.metadados.get("etag"), anexo.metadados.get("last_modified")
    )
    return True


def _registrar_verificacao(con, documento_id: int, momento: datetime, etag: str | None, lm: str | None) -> None:
    con.execute(
        """INSERT INTO coleta.documento_verificacao (documento_id, verificado_em, etag, last_modified)
           VALUES (%s, %s, %s, %s)
           ON CONFLICT (documento_id) DO UPDATE SET verificado_em = excluded.verificado_em,
             etag = coalesce(excluded.etag, coleta.documento_verificacao.etag),
             last_modified = coalesce(excluded.last_modified, coleta.documento_verificacao.last_modified)""",
        (documento_id, momento, etag, lm),
    )


def _revalidar(con, armazenamento, exe, captura_id, url, anexo, etag, lm, cont) -> None:
    doc = con.execute("SELECT id, item_id::text FROM coleta.documento WHERE url = %s", (url,)).fetchone()
    if doc is None:
        raise FalhaColeta("erro_interno", f"revalidação de anexo desconhecido: {url}")
    if anexo is not None:
        _versionar(con, armazenamento, exe, captura_id, doc["item_id"], url, anexo, cont)
    _registrar_verificacao(con, doc["id"], exe.capturada_em, etag, lm)


def _vincular_pendentes(con, exe, captura_id: int, item_oficial_id: str, chave: str, cont: _Contagem) -> None:
    """Liga complementares que citavam este ato (manchete → mesma_chave; proposição sancionada → sancao)."""
    for r in con.execute(
        """SELECT i.id::text AS id, i.natureza FROM coleta.item i
           WHERE i.papel = 'complementar'
             AND (i.chave_referida = %(c)s OR EXISTS (SELECT 1 FROM coleta.referencia_proposicao r
                                                      WHERE r.item_id = i.id AND r.chave_referida = %(c)s))
             AND NOT EXISTS (SELECT 1 FROM coleta.vinculo v WHERE v.item_origem_id = i.id
                             AND v.item_destino_id = %(d)s)""",
        {"c": chave, "d": item_oficial_id},
    ).fetchall():
        motivo = "sancao" if r["natureza"] == "proposicao" else "mesma_chave"
        _vincular(con, captura_id, r["id"], item_oficial_id, motivo, cont)


def _vincular(con, captura_id: int, origem: str, destino: str, motivo: str, cont: _Contagem) -> None:
    linha = con.execute(
        """INSERT INTO coleta.vinculo (item_origem_id, item_destino_id, motivo, captura_id) VALUES (%s, %s, %s, %s)
           ON CONFLICT (item_origem_id, item_destino_id) DO NOTHING RETURNING id""",
        (origem, destino, motivo, captura_id),
    ).fetchone()
    if linha:
        _publicar(con, cont, esquemas.VinculoCriado(item_origem_id=origem, item_destino_id=destino, motivo=motivo))


def _candidato_oficial(con, armazenamento, exe, captura_id, cand: Candidato, primeira: bool, cont) -> None:
    existente = con.execute(
        "SELECT item_id::text FROM coleta.ocorrencia WHERE fonte_codigo = %s AND url = %s",
        (exe.fonte.codigo, cand.url),
    ).fetchone()
    if existente is not None:
        if cand.anexo is not None:
            _versionar(
                con,
                armazenamento,
                exe,
                captura_id,
                existente["item_id"],
                cand.anexo.url,
                cand.anexo,
                cont,
                tabela=cand.tabela,
            )
        return
    chave = cand.chave_canonica
    if chave is None and cand.anexo is not None:
        chave = chave_por_hash(armazenamento_sha(cand.anexo))
    item = None
    if chave is not None:
        item = con.execute(
            "SELECT id::text FROM coleta.item WHERE papel = 'oficial' AND chave_canonica = %s", (chave,)
        ).fetchone()
    if item is not None:
        item_id = item["id"]
        oc = _nova_ocorrencia(con, exe, captura_id, item_id, cand, cont)
        if oc is not None:
            _publicar(
                con,
                cont,
                esquemas.OcorrenciaAdicionada(item_id=item_id, ocorrencia_id=oc, fonte_codigo=exe.fonte.codigo),
            )
    else:
        item_id = _novo_item(con, exe, captura_id, cand, chave, primeira, cont)
        _nova_ocorrencia(con, exe, captura_id, item_id, cand, cont)
        if chave is not None:
            _vincular_pendentes(con, exe, captura_id, item_id, chave, cont)
    if cand.anexo is not None:
        _versionar(con, armazenamento, exe, captura_id, item_id, cand.anexo.url, cand.anexo, cont, tabela=cand.tabela)
    if cand.capitulo is not None:
        pass  # capítulos são gravados por _capitulos


def armazenamento_sha(anexo: Anexo) -> str:
    from painel.nucleo.arquivos import sha256

    return sha256(anexo.conteudo)


def _manchete(con, exe, captura_id, cand: Candidato, primeira: bool, cont) -> None:
    if con.execute(
        "SELECT 1 FROM coleta.ocorrencia WHERE fonte_codigo = %s AND url = %s", (exe.fonte.codigo, cand.url)
    ).fetchone():
        return
    item_id = _novo_item(con, exe, captura_id, cand, None, primeira, cont)
    _nova_ocorrencia(con, exe, captura_id, item_id, cand, cont)
    if cand.chave_referida:
        oficial = con.execute(
            "SELECT id::text FROM coleta.item WHERE papel = 'oficial' AND chave_canonica = %s",
            (cand.chave_referida,),
        ).fetchone()
        if oficial:
            _vincular(con, captura_id, item_id, oficial["id"], "mesma_chave", cont)


def _proposicao(con, exe, captura_id, cand: Candidato, primeira: bool, cont) -> None:
    item = con.execute(
        "SELECT id::text FROM coleta.item WHERE natureza = 'proposicao' AND chave_canonica = %s",
        (cand.chave_canonica,),
    ).fetchone()
    if item is None and cand.chave_correspondente:
        item = con.execute(
            "SELECT id::text FROM coleta.item WHERE natureza = 'proposicao' AND chave_canonica = %s",
            (cand.chave_correspondente,),
        ).fetchone()
    if item is None:
        item_id = _novo_item(con, exe, captura_id, cand, cand.chave_canonica, primeira, cont)
    else:
        item_id = item["id"]
    oc = con.execute(
        "SELECT id FROM coleta.ocorrencia WHERE fonte_codigo = %s AND url = %s", (exe.fonte.codigo, cand.url)
    ).fetchone()
    if oc is None:
        oc_id = _nova_ocorrencia(con, exe, captura_id, item_id, cand, cont)
        if item is not None:
            _publicar(
                con,
                cont,
                esquemas.OcorrenciaAdicionada(item_id=item_id, ocorrencia_id=oc_id, fonte_codigo=exe.fonte.codigo),
            )
    else:
        oc_id = oc["id"]
    for t in cand.tramitacoes:
        linha = con.execute(
            """INSERT INTO coleta.evento_tramitacao (item_id, ocorrencia_id, id_externo, ocorrido_em, situacao,
                 descricao, relevante, regra_versao, captura_id)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
               ON CONFLICT (ocorrencia_id, id_externo) DO NOTHING RETURNING id""",
            (
                item_id,
                oc_id,
                t.id_externo,
                t.ocorrido_em,
                t.situacao,
                t.descricao,
                t.relevante,
                t.regra_versao,
                captura_id,
            ),
        ).fetchone()
        if linha:
            cont.tramitacoes_novas += 1
            _publicar(
                con,
                cont,
                esquemas.Tramitacao(item_id=item_id, evento_tramitacao_id=linha["id"], relevante=t.relevante),
            )
    if cand.chave_referida:
        _registrar_referida(con, exe, captura_id, item_id, cand.chave_referida, cont)


def _registrar_referida(con, exe, captura_id, item_id: str, chave_referida: str, cont) -> None:
    """Proposição sancionada aponta a norma gerada. O item é imutável: a referência vai na ocorrência
    nova da tramitação e, se o ato oficial já existir, o vínculo é criado na hora."""
    atual = con.execute("SELECT chave_referida FROM coleta.item WHERE id = %s", (item_id,)).fetchone()
    if atual is None or atual["chave_referida"] != chave_referida:
        con.execute(
            """INSERT INTO coleta.referencia_proposicao (item_id, chave_referida, captura_id)
               VALUES (%s, %s, %s) ON CONFLICT DO NOTHING""",
            (item_id, chave_referida, captura_id),
        )
    oficial = con.execute(
        "SELECT id::text FROM coleta.item WHERE papel = 'oficial' AND chave_canonica = %s", (chave_referida,)
    ).fetchone()
    if oficial:
        _vincular(con, captura_id, item_id, oficial["id"], "sancao", cont)


def _capitulos(
    con,
    armazenamento,
    exe,
    captura_id,
    documento: Anexo,
    capitulos: list[CapituloColetado],
    anterior: EstadoAnterior,
    primeira: bool,
    cont,
    *,
    chave_documento: str | None,
) -> None:
    """Texto compilado por capítulo (spec 001 §6.6). Capítulo alterado, incluído ou removido gera item
    `alteracao_capitulo` com os textos anterior e novo arquivados. A primeira captura só registra a base."""
    oc = con.execute(
        "SELECT item_id::text FROM coleta.ocorrencia WHERE fonte_codigo = %s AND url = %s",
        (exe.fonte.codigo, documento.url),
    ).fetchone()
    if oc is not None:
        item_doc = oc["item_id"]
    else:
        cand = Candidato(
            url=documento.url,
            titulo=f"Texto compilado — {chave_documento or documento.url}",
            natureza="documento",
            chave_canonica=chave_documento,
        )
        existente = None
        if chave_documento:
            existente = con.execute(
                "SELECT id::text FROM coleta.item WHERE papel = 'oficial' AND chave_canonica = %s", (chave_documento,)
            ).fetchone()
        item_doc = (
            existente["id"] if existente else _novo_item(con, exe, captura_id, cand, chave_documento, primeira, cont)
        )
        oc_id = _nova_ocorrencia(con, exe, captura_id, item_doc, cand, cont)
        if existente and oc_id:
            _publicar(
                con,
                cont,
                esquemas.OcorrenciaAdicionada(item_id=item_doc, ocorrencia_id=oc_id, fonte_codigo=exe.fonte.codigo),
            )
    if not _versionar(con, armazenamento, exe, captura_id, item_doc, documento.url, documento, cont):
        return
    versao_id = con.execute(
        """SELECT dv.id FROM coleta.documento_versao dv JOIN coleta.documento d ON d.id = dv.documento_id
           WHERE d.url = %s ORDER BY dv.numero DESC LIMIT 1""",
        (documento.url,),
    ).fetchone()["id"]
    novos: dict[str, dict[str, Any]] = {}
    for c in capitulos:
        sha_texto = armazenamento.salvar(
            con, c.texto.encode("utf-8"), tipo_mime="text/plain; charset=utf-8", nome_original=f"{c.rotulo}.txt"
        )
        cid = con.execute(
            """INSERT INTO coleta.capitulo_versao (documento_versao_id, ordem, rotulo, titulo, hash_normalizado,
                 texto_sha256, trilha) VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id""",
            (versao_id, c.ordem, c.rotulo, c.titulo, c.hash_normalizado, sha_texto, c.trilha),
        ).fetchone()["id"]
        novos[c.rotulo] = {"id": cid, "capitulo": c}
    if not anterior.capitulos or primeira:  # 1ª coleta ou linha de base refeita: só registra a base
        return  # primeira versão conhecida: linha de base, nada a comparar
    antigos = {a["rotulo"]: a for a in anterior.capitulos}
    for rotulo in list(novos) + [r for r in antigos if r not in novos]:
        novo, antigo = novos.get(rotulo), antigos.get(rotulo)
        if novo and antigo and novo["capitulo"].hash_normalizado == antigo["hash_normalizado"]:
            continue
        c = novo["capitulo"] if novo else None
        trilha = c.trilha if c else antigo["trilha"]
        titulo_cap = c.titulo if c else antigo["titulo"]
        situacao = "alterado" if (novo and antigo) else ("incluído" if novo else "removido")
        cand = Candidato(
            url=f"{documento.url}#capitulo={rotulo}&versao={versao_id}",
            titulo=f"Alteração no texto compilado — {rotulo} ({titulo_cap}) — capítulo {situacao}",
            natureza="alteracao_capitulo",
            trilha=trilha,
        )
        item_id = _novo_item(con, exe, captura_id, cand, None, False, cont)
        _nova_ocorrencia(con, exe, captura_id, item_id, cand, cont)
        con.execute(
            "INSERT INTO coleta.item_capitulo (item_id, capitulo_anterior_id, capitulo_novo_id) VALUES (%s, %s, %s)",
            (item_id, antigo["id"] if antigo else None, novo["id"] if novo else None),
        )
        _publicar(
            con,
            cont,
            esquemas.CapituloAlterado(
                item_id=item_id,
                capitulo_anterior_id=antigo["id"] if antigo else None,
                capitulo_novo_id=novo["id"] if novo else None,
                trilha=trilha,
            ),
        )


# ---- falha ----------------------------------------------------------------------------------

_CREDENCIAL = {
    "credencial_ausente": esquemas.CredencialAusente,
    "credencial_recusada": esquemas.CredencialRecusada,
}
LIMITE_TAXA_SEGUIDAS = 3  # 429 em 3 execuções seguidas vira bloqueio (D001-17)


def _limite_taxa_seguidas(con, codigo: str) -> int:
    """Quantas capturas seguidas (a partir da última) terminaram em `limite_taxa`."""
    n = 0
    for r in con.execute(
        """SELECT tipo_falha FROM coleta.captura c
           WHERE c.fonte_codigo = %(f)s AND c.disparo <> 'refiltragem'
             AND c.id > coalesce((SELECT max(s.captura_id) FROM coleta.suspensao s
                                  JOIN coleta.retomada r ON r.suspensao_id = s.id
                                  WHERE s.fonte_codigo = %(f)s), 0)
           ORDER BY c.id DESC LIMIT %(n)s""",
        {"f": codigo, "n": LIMITE_TAXA_SEGUIDAS},
    ):
        if r["tipo_falha"] != "limite_taxa":
            break
        n += 1
    return n


def gravar_falha(con: psycopg.Connection, exe: Execucao, falha: FalhaColeta, url: str) -> int:
    """Captura `falha` + evento `coleta.falha` (registro; o alarme de TI é o `sem_sucesso_24h`, D001-16).
    Bloqueio (D001-17): evento de segurança imediato e suspensão da fonte até a retomada manual."""
    from urllib.parse import urlsplit

    fonte = exe.fonte
    detalhe = logs.higienizar(falha.detalhe)
    tentativas = falha.tentativas if falha.tentativas is not None else exe.tentativas
    with con.transaction():
        bloqueio = falha.bloqueio
        if falha.tipo == "limite_taxa" and _limite_taxa_seguidas(con, fonte.codigo) >= LIMITE_TAXA_SEGUIDAS - 1:
            bloqueio = True
            detalhe = f"{detalhe} (HTTP 429 em {LIMITE_TAXA_SEGUIDAS} execuções seguidas)"
        captura_id = con.execute(
            """INSERT INTO coleta.captura (fonte_versao_id, fonte_codigo, url, disparo, iniciada_em, capturada_em,
                 resultado, tipo_falha, detalhe, tentativas, duracao_ms, bloqueio, status_http, metadados)
               VALUES (%s, %s, %s, %s, %s, %s, 'falha', %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
            (
                fonte.id,
                fonte.codigo,
                url,
                exe.disparo,
                exe.iniciada_em,
                exe.capturada_em,
                falha.tipo,
                detalhe,
                tentativas,
                exe.duracao_ms,
                bloqueio,
                falha.status,
                Jsonb({"retry_after_s": falha.retry_after_s} if falha.retry_after_s is not None else {}),
            ),
        ).fetchone()["id"]
        eventos.publicar(
            con,
            esquemas.ColetaFalha(
                fonte_codigo=fonte.codigo,
                fonte_nome=fonte.nome,
                url=url,
                tipo_falha=falha.tipo,
                tentativas=tentativas,
                ocorrido_em=exe.capturada_em,
                ultimo_sucesso_em=_ultimo_sucesso(con, fonte.codigo),
                captura_id=captura_id,
            ),
            origem=ORIGEM,
            chave_agrupamento=f"falha:{fonte.codigo}",
        )
        dominio = falha.dominio or (urlsplit(url).hostname or "")
        credencial = _CREDENCIAL.get(falha.tipo)
        if credencial is not None:
            eventos.publicar(
                con,
                credencial(fonte_codigo=fonte.codigo, dominio=dominio, ocorrido_em=exe.capturada_em, motivo=detalhe),
                origem=ORIGEM,
            )
        if bloqueio:
            con.execute(
                """INSERT INTO coleta.suspensao (fonte_codigo, tipo_falha, motivo, status_http, captura_id, criada_em)
                   VALUES (%s, %s, %s, %s, %s, %s)""",
                (fonte.codigo, falha.tipo, detalhe, falha.status, captura_id, exe.capturada_em),
            )
            eventos.publicar(
                con,
                esquemas.AcessoBloqueado(
                    fonte_codigo=fonte.codigo,
                    dominio=dominio,
                    ocorrido_em=exe.capturada_em,
                    motivo=detalhe,
                    url=falha.url or url,
                    status=falha.status,
                    trecho=logs.higienizar(falha.trecho),
                    tipo_falha=falha.tipo,
                    fonte_suspensa=True,
                ),
                origem=ORIGEM,
                chave_agrupamento=f"bloqueio:{fonte.codigo}",
            )
            log.error(
                "fonte bloqueada pelo site e suspensa; retomada manual",
                extra={"fonte": fonte.codigo, "tipo_falha": falha.tipo, "status": falha.status},
            )
    return captura_id


def suspensao_aberta(con: psycopg.Connection, codigo: str) -> dict[str, Any] | None:
    return con.execute(
        "SELECT * FROM coleta.suspensao_aberta WHERE fonte_codigo = %s ORDER BY id DESC LIMIT 1", (codigo,)
    ).fetchone()


def retomar(con: psycopg.Connection, codigo: str, *, ator: str, justificativa: str, agora: datetime) -> int:
    """Retomada manual de fonte suspensa por bloqueio (D001-17). A função no banco grava a retomada e a
    auditoria juntas; `painel_app` não insere direto em `coleta.retomada` (migração 0005)."""
    if not justificativa or not justificativa.strip():
        raise ValueError("Retomar uma fonte suspensa exige justificativa")
    with con.transaction():
        try:
            return con.execute(
                "SELECT coleta.retomar_fonte(%s, %s, %s, %s) AS id", (codigo, ator, justificativa, agora)
            ).fetchone()["id"]
        except psycopg.errors.RaiseException as erro:
            raise ValueError(str(erro.diag.message_primary)) from None


def refazer_linha_de_base(
    con: psycopg.Connection, codigo: str, *, ator: str, justificativa: str, agora: datetime
) -> None:
    """D001-14: a próxima coleta da fonte é tratada como primeira (itens novos entram como linha de base,
    sem alerta em massa). Itens já conhecidos não são recriados."""
    from painel.nucleo import auditoria

    if not justificativa or not justificativa.strip():
        raise ValueError("Refazer a linha de base exige justificativa")
    with con.transaction():
        if con.execute("SELECT 1 FROM coleta.fonte WHERE codigo = %s", (codigo,)).fetchone() is None:
            raise ValueError(f"Fonte desconhecida: {codigo}")
        con.execute(
            "INSERT INTO coleta.refazer_linha_de_base (fonte_codigo, ator, justificativa, criado_em) "
            "VALUES (%s, %s, %s, %s)",
            (codigo, ator, justificativa, agora),
        )
        auditoria.registrar(
            con,
            ator=ator,
            tipo_ator="pessoa",
            entidade="coleta.fonte",
            entidade_id=codigo,
            operacao="refazer_linha_de_base",
            antes=None,
            depois={"em": agora.isoformat()},
            justificativa=justificativa,
            origem="cli",
        )
