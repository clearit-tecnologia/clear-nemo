"""Reaplicar o filtro do DOU a edições já arquivadas (D001-15).

Quando a lista de termos muda, as matérias de um período passado que passarem a casar entram como
**linha de base** (sem alerta em massa, D001-14). Usa os ZIPs guardados em `coleta.inlabs_edicao`;
nenhuma requisição ao INLABS.
"""

from __future__ import annotations

import logging
import time
from datetime import date
from typing import Any

from painel.coleta import executor, persistencia
from painel.coleta.coletores.inlabs import ColetorInlabs, FiltroDou, candidatos_da_edicao
from painel.coleta.contrato import Anexo, EdicaoInlabs, FonteVigente, ResultadoColeta
from painel.coleta.parametros import ParametrosInlabs
from painel.nucleo import auditoria
from painel.nucleo.banco import conectar

log = logging.getLogger(__name__)


def refiltrar(
    amb: executor.Ambiente, codigo: str, desde: date, ate: date, *, ator: str, justificativa: str
) -> dict[str, Any]:
    if not justificativa or not justificativa.strip():
        raise ValueError("Refiltrar exige justificativa")
    if desde > ate:
        raise ValueError("Período inválido: 'desde' depois de 'ate'")
    with conectar(amb.url_banco) as con:
        if not con.execute(
            "SELECT pg_try_advisory_lock(%s, hashtext(%s)) AS ok", (executor.TRAVA_FONTE, codigo)
        ).fetchone()["ok"]:
            raise RuntimeError(f"A fonte {codigo} está em execução; tente de novo em instantes")
        try:
            return _refiltrar(con, amb, codigo, desde, ate, ator, justificativa)
        finally:
            con.rollback()
            con.execute("SELECT pg_advisory_unlock(%s, hashtext(%s))", (executor.TRAVA_FONTE, codigo))
            con.commit()


def _refiltrar(con, amb, codigo, desde, ate, ator, justificativa) -> dict[str, Any]:
    linha = con.execute("SELECT * FROM coleta.fonte_vigente WHERE fonte_codigo = %s", (codigo,)).fetchone()
    if linha is None or linha["tipo_coletor"] != "inlabs":
        raise ValueError(f"{codigo} não é uma fonte do tipo inlabs")
    fonte = FonteVigente.de_linha(linha)
    p = ParametrosInlabs.model_validate(fonte.parametros)
    filtro = FiltroDou(p)
    anterior = persistencia.estado_anterior(con, fonte)
    edicoes = con.execute(
        """SELECT DISTINCT ON (data, secao, zip_sha256) data, secao, zip_sha256 FROM coleta.inlabs_edicao
           WHERE data BETWEEN %s AND %s ORDER BY data, secao, zip_sha256, id""",
        (desde, ate),
    ).fetchall()
    con.commit()
    t0 = time.monotonic()
    coletor = ColetorInlabs()
    candidatos, novas = [], []
    for e in edicoes:
        conteudo = amb.armazenamento.abrir(e["zip_sha256"])
        arquivos = coletor._ler_zip(conteudo, p, e["secao"])
        cands, etapa1, etapa2 = candidatos_da_edicao(e["data"], e["secao"], arquivos, filtro)
        candidatos.extend(c for c in cands if c.url not in anterior.urls_conhecidas)
        novas.append(
            EdicaoInlabs(
                data=e["data"],
                secao=e["secao"],
                total_materias=len(arquivos),
                etapa1=etapa1,
                etapa2=etapa2,
                filtro_versao=filtro.versao,
                zip=Anexo(
                    url="",
                    conteudo=conteudo,
                    tipo_mime="application/zip",
                    nome_original=f"{e['data']}-{e['secao']}.zip",
                ),
            )
        )
    res = ResultadoColeta(
        hash_normalizado=anterior.hash_normalizado or "0" * 64,
        versao_normalizacao=anterior.versao_normalizacao or "1/",
        url=fonte.url,
        candidatos=candidatos,
        edicoes_inlabs=novas,
        metadados=dict(anterior.metadados)
        | {"refiltragem": {"desde": desde.isoformat(), "ate": ate.isoformat(), "filtro_versao": filtro.versao}},
    )
    agora = amb.relogio.agora()
    exe = persistencia.Execucao(
        fonte=fonte,
        disparo="manual",
        iniciada_em=agora,
        capturada_em=agora,
        duracao_ms=int((time.monotonic() - t0) * 1000),
        tentativas=0,
    )
    captura_id, _, itens = persistencia.gravar_sucesso(
        con, amb.armazenamento, exe, res, anterior, forcar_linha_de_base=True, origem_edicao="refiltragem"
    )
    with con.transaction():
        auditoria.registrar(
            con,
            ator=ator,
            tipo_ator="pessoa",
            entidade="coleta.fonte",
            entidade_id=codigo,
            operacao="refiltrar_dou",
            antes=None,
            depois={
                "desde": desde.isoformat(),
                "ate": ate.isoformat(),
                "edicoes": len(edicoes),
                "itens_novos": itens,
                "filtro_versao": filtro.versao,
                "captura_id": captura_id,
            },
            justificativa=justificativa,
            origem="cli",
        )
    log.info("refiltragem do DOU concluída", extra={"fonte": codigo, "edicoes": len(edicoes), "itens_novos": itens})
    return {"edicoes": len(edicoes), "itens_novos": itens, "captura_id": captura_id}
