"""Decisão sobre o pré-diagnóstico (spec 006 §5.1; RN15, D006-02, D006-04, D006-07, D006-08; ADR-60 e ADR-61).

- Uma decisão por diagnóstico (UNIQUE no banco): a segunda, concorrente, recebe `Conflito` ("outra pessoa já
  decidiu"). A decisão é definitiva; corrigir = novo diagnóstico.
- PRESUMIDO(fis-d006-02): basta uma administradora aprovar.
- Ajuste: só `como_afeta` e `como_contornar`. Cria a versão `humano` N+1 (a da IA fica intacta) com os mesmos
  detectores da 005 (R$/"reais" e percentual fora do fundamento) e grava a decisão `ajustado` apontando para ela.
  O jurídico marcado nunca é desmarcado (D006-07); um contorno novo que leve ao jurídico o marca.
  A 005 não tem `nova_versao_humana`: a versão humana é gravada aqui, copiando o fundamento da versão base.

As funções públicas conferem a administradora **fora** de transação (`exigir_administradora` audita a recusa) e
abrem a própria transação. As `gravar_*` trabalham na transação de quem chamou (semente da demo).
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from painel.diagnostico import configuracao as dconfig
from painel.diagnostico.regras import juridico as njuridico
from painel.diagnostico.regras import monetario
from painel.nucleo import auditoria, eventos
from painel.nucleo.eventos import esquemas
from painel.referencia.acesso import TextoLivreRecusado, exigir_administradora, exigir_texto_livre_seguro
from painel.revisao import Autor, Conflito, ErroValidacao, NaoEncontrado, exigir_justificativa

log = logging.getLogger(__name__)

ORIGEM_EVENTO = "revisao"
LIMITE_TEXTO = 5000
MSG_JA_DECIDIDO = "Outra pessoa já decidiu este diagnóstico. Recarregue a página para ver a decisão."
MSG_MUDOU = "O diagnóstico mudou desde que a página foi aberta. Recarregue e confira antes de decidir."


def _versao_vigente(con: psycopg.Connection, diagnostico_id: str) -> dict[str, Any]:
    v = con.execute(
        """SELECT v.*, d.item_id FROM diagnostico.diagnostico_versao v
             JOIN diagnostico.diagnostico d ON d.id = v.diagnostico_id
            WHERE v.diagnostico_id = %s ORDER BY v.numero DESC LIMIT 1""",
        (diagnostico_id,),
    ).fetchone()
    if v is None:
        raise NaoEncontrado("Pré-diagnóstico não encontrado.")
    return v


def _ja_decidido(con: psycopg.Connection, diagnostico_id: str) -> bool:
    return (
        con.execute("SELECT 1 FROM revisao.decisao WHERE diagnostico_id = %s", (diagnostico_id,)).fetchone() is not None
    )


def _texto_seguro(autor: Autor, *textos: str | None) -> None:
    try:
        exigir_texto_livre_seguro(ator=autor.ator)
        for t in textos:
            if t:
                exigir_texto_livre_seguro(ator=None, justificativa=t[:1000])
    except TextoLivreRecusado as erro:
        raise ErroValidacao(str(erro)) from None


def gravar_decisao(
    con: psycopg.Connection,
    *,
    diagnostico_id: str,
    decisao: str,
    justificativa: str,
    autor: Autor,
    agora: datetime,
    numero_base: int | None = None,
    versao_id: str | None = None,
) -> str:
    """Grava a decisão (na transação de quem chamou), a auditoria e o evento. Devolve o id da decisão."""
    if decisao not in ("aprovado", "ajustado", "descartado"):
        raise ErroValidacao("Decisão desconhecida.")
    v = _versao_vigente(con, diagnostico_id)
    if numero_base is not None and v["numero"] != numero_base:
        raise Conflito(MSG_MUDOU)
    if _ja_decidido(con, diagnostico_id):
        raise Conflito(MSG_JA_DECIDIDO)
    versao = versao_id or str(v["id"])
    linha = con.execute(
        """INSERT INTO revisao.decisao (diagnostico_id, versao_decidida_id, item_id, decisao, justificativa, ator,
             ator_id, decidido_em) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
           ON CONFLICT (diagnostico_id) DO NOTHING RETURNING id""",
        (diagnostico_id, versao, v["item_id"], decisao, justificativa, autor.ator, autor.ator_id, agora),
    ).fetchone()
    if linha is None:
        raise Conflito(MSG_JA_DECIDIDO)
    decisao_id = str(linha["id"])
    auditoria.registrar(
        con,
        ator=autor.ator,
        tipo_ator=autor.tipo,
        entidade="revisao.decisao",
        entidade_id=decisao_id,
        operacao="criar",
        antes={"estado_revisao": "aguardando_revisao"},
        depois={"decisao": decisao, "diagnostico_id": diagnostico_id, "versao_id": versao},
        justificativa=justificativa,
        origem=autor.origem,
        ator_id=autor.ator_id,
        perfil=autor.perfil,
        ip=autor.ip,
        sessao_id=autor.sessao_id,
        item_id=v["item_id"],
    )
    eventos.publicar(
        con,
        esquemas.RevisaoDecidida(
            diagnostico_id=diagnostico_id, versao_id=versao, item_id=str(v["item_id"]), decisao=decisao
        ),
        origem=ORIGEM_EVENTO,
        chave_agrupamento=f"diagnostico:{v['item_id']}",
    )
    log.info("diagnóstico decidido", extra={"diagnostico_id": diagnostico_id, "decisao": decisao})
    return decisao_id


def decidir(
    con: psycopg.Connection,
    *,
    diagnostico_id: str,
    decisao: str,
    justificativa: str | None,
    autor: Autor,
    agora: datetime,
    administradoras: frozenset[str],
    numero_base: int | None = None,
) -> str:
    """Aprovar ou descartar (a web): valida, confere a administradora e grava numa transação."""
    if decisao not in ("aprovado", "descartado"):
        raise ErroValidacao("Decisão desconhecida.")
    texto = exigir_justificativa(justificativa)
    _texto_seguro(autor, texto)
    exigir_administradora(con, autor.ator, f"decidir o diagnóstico {diagnostico_id}", lista=administradoras)
    try:
        with con.transaction():
            return gravar_decisao(
                con,
                diagnostico_id=diagnostico_id,
                decisao=decisao,
                justificativa=texto,
                autor=autor,
                agora=agora,
                numero_base=numero_base,
            )
    except psycopg.errors.UniqueViolation:
        raise Conflito(MSG_JA_DECIDIDO) from None


# ---- ajuste ----------------------------------------------------------------------------------------------


def contornos_como_texto(conteudo: dict[str, Any]) -> str:
    """Pré-preenchimento do formulário: uma alternativa por linha."""
    return "\n".join(c["alternativa"] for c in conteudo.get("como_contornar", []))


def _novos_contornos(texto: str | None, atuais: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Uma alternativa por linha. Alternativa mantida (mesmo texto) conserva riscos e `envolve`."""
    por_texto = {c["alternativa"].strip(): c for c in atuais}
    saida = []
    for linha in (x.strip() for x in (texto or "").splitlines()):
        if not linha:
            continue
        if len(linha) > 1000:
            raise ErroValidacao("Cada alternativa de contorno tem no máximo 1000 caracteres.")
        base = por_texto.get(linha)
        saida.append(
            {"alternativa": linha, "riscos": base["riscos"], "envolve": list(base.get("envolve", []))}
            if base
            else {"alternativa": linha, "riscos": "", "envolve": []}
        )
    return saida


def _validar_textos(como_afeta: str, contornos: list[dict[str, Any]], trechos: list[str]) -> None:
    """Mesmos detectores da 005 (D005-05): R$/"reais" recusado; percentual só em `como_afeta`, entre aspas, e
    presente no fundamento."""
    erros = []
    textos = [("Como afeta", como_afeta, True)] + [
        (f"Contorno {i}", c["alternativa"], False) for i, c in enumerate(contornos, start=1)
    ]
    for rotulo, texto, cita in textos:
        literal = monetario.valor_monetario(texto)
        if literal:
            erros.append(f"{rotulo}: valor monetário (“{literal}”) não é permitido; a análise não calcula valores.")
            continue
        pct = monetario.percentual_fora_do_fundamento(texto, trechos, permite_citacao=cita)
        if pct:
            erros.append(
                f"{rotulo}: percentual “{pct}” fora de citação literal do fundamento (use aspas com o trecho exato)."
            )
    if erros:
        raise ErroValidacao(erros)


def gravar_ajuste(
    con: psycopg.Connection,
    *,
    diagnostico_id: str,
    numero_base: int | None,
    como_afeta: str | None,
    como_contornar: str | None,
    justificativa: str,
    autor: Autor,
    agora: datetime,
) -> str:
    """Nova versão humana + decisão `ajustado` (na transação de quem chamou). Devolve o id da versão nova."""
    afeta = (como_afeta or "").strip()
    if not afeta:
        raise ErroValidacao("Informe como a mudança afeta a ClearIT.")
    if len(afeta) > LIMITE_TEXTO or len(como_contornar or "") > LIMITE_TEXTO:
        raise ErroValidacao(f"Cada campo do ajuste tem no máximo {LIMITE_TEXTO} caracteres.")
    base = _versao_vigente(con, diagnostico_id)
    if numero_base is not None and base["numero"] != numero_base:
        raise Conflito(MSG_MUDOU)
    if _ja_decidido(con, diagnostico_id):
        raise Conflito(MSG_JA_DECIDIDO)
    conteudo = dict(base["conteudo"])
    contornos = _novos_contornos(como_contornar, list(conteudo.get("como_contornar", [])))
    trechos = [
        r["trecho"]
        for r in con.execute("SELECT trecho FROM diagnostico.fundamento WHERE versao_id = %s", (base["id"],))
    ]
    _validar_textos(afeta, contornos, trechos)

    # D006-07: jurídico herdado nunca sai; a regra (categoria ou termo) sobre os contornos novos pode marcá-lo.
    cfg = dconfig.carregar()
    novo = njuridico.avaliar(
        [njuridico.Contorno(c["alternativa"], c["riscos"], tuple(c["envolve"])) for c in contornos],
        ia_requer=False,
        ia_justificativa=None,
        termos=cfg.juridico_termos.termos,
    )
    requer = bool(base["requer_juridico"]) or novo.requer
    origem_jur = base["requer_juridico_origem"] if base["requer_juridico"] else novo.origem
    jur = dict(conteudo.get("juridico") or {})
    if novo.requer:
        jur["motivos"] = list(dict.fromkeys([*jur.get("motivos", []), *novo.motivos]))
        jur["termos"] = list(dict.fromkeys([*jur.get("termos", []), *novo.termos]))
    conteudo.update(como_afeta=afeta, como_contornar=contornos, juridico=jur)
    destaque = any(x in njuridico.DESTAQUE for c in contornos for x in c["envolve"]) and not requer

    try:
        with con.transaction():  # savepoint: a corrida no número vira Conflito sem derrubar a transação de fora
            versao_id = str(
                con.execute(
                    """INSERT INTO diagnostico.diagnostico_versao (diagnostico_id, numero, versao_anterior_id, origem,
                         autor, justificativa, conteudo, efeito, nivel, urgencia, esforco, confianca, baixa_confianca,
                         requer_juridico, requer_juridico_origem, destaque_contrato, vigencia_pendente,
                         data_referencia, rn19_aplicada, rn19_prazo_esgotado, tem_briefing, briefing_prazo_pendente,
                         prompt_versao, schema_versao, modelo, adaptador, ia_chamada_id, perfil_versao, mapa_versao,
                         regras_versao, duracao_ms, tentativas, criado_em)
                       SELECT diagnostico_id, numero + 1, id, 'humano', %s, %s, %s, efeito, nivel, urgencia, esforco,
                              confianca, baixa_confianca, %s, %s, %s, vigencia_pendente, data_referencia,
                              rn19_aplicada, rn19_prazo_esgotado, tem_briefing, briefing_prazo_pendente,
                              prompt_versao, schema_versao, NULL, NULL, NULL, perfil_versao, mapa_versao,
                              regras_versao, NULL, NULL, %s
                         FROM diagnostico.diagnostico_versao WHERE id = %s
                       RETURNING id""",
                    (autor.ator, justificativa, Jsonb(conteudo), requer, origem_jur, destaque, agora, base["id"]),
                ).fetchone()["id"]
            )
            con.execute(
                """INSERT INTO diagnostico.fundamento (versao_id, ordem, item_id, documento_versao_id, fonte_codigo,
                     papel, trecho, pagina)
                   SELECT %s, ordem, item_id, documento_versao_id, fonte_codigo, papel, trecho, pagina
                     FROM diagnostico.fundamento WHERE versao_id = %s""",
                (versao_id, base["id"]),
            )
    except psycopg.errors.UniqueViolation:
        raise Conflito(MSG_MUDOU) from None
    auditoria.registrar(
        con,
        ator=autor.ator,
        tipo_ator=autor.tipo,
        entidade="diagnostico.diagnostico_versao",
        entidade_id=versao_id,
        operacao="nova_versao",
        antes={"versao_id": str(base["id"]), "numero": base["numero"]},
        depois={"versao_id": versao_id, "numero": base["numero"] + 1, "requer_juridico": requer},
        justificativa=justificativa,
        origem=autor.origem,
        ator_id=autor.ator_id,
        perfil=autor.perfil,
        ip=autor.ip,
        sessao_id=autor.sessao_id,
        item_id=base["item_id"],
    )
    gravar_decisao(
        con,
        diagnostico_id=diagnostico_id,
        decisao="ajustado",
        justificativa=justificativa,
        autor=autor,
        agora=agora,
        versao_id=versao_id,
    )
    return versao_id


def ajustar(
    con: psycopg.Connection,
    *,
    diagnostico_id: str,
    numero_base: int | None,
    como_afeta: str | None,
    como_contornar: str | None,
    justificativa: str | None,
    autor: Autor,
    agora: datetime,
    administradoras: frozenset[str],
) -> str:
    texto = exigir_justificativa(justificativa, rotulo="A justificativa do ajuste")
    _texto_seguro(autor, texto, como_afeta, como_contornar)
    exigir_administradora(con, autor.ator, f"ajustar o diagnóstico {diagnostico_id}", lista=administradoras)
    try:
        with con.transaction():
            return gravar_ajuste(
                con,
                diagnostico_id=diagnostico_id,
                numero_base=numero_base,
                como_afeta=como_afeta,
                como_contornar=como_contornar,
                justificativa=texto,
                autor=autor,
                agora=agora,
            )
    except psycopg.errors.UniqueViolation:
        raise Conflito(MSG_JA_DECIDIDO) from None
