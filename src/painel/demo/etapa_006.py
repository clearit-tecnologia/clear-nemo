"""Etapa 006 da semente da demo: decisões, plano de ação, evidência e Sugestão da IA sobre a ordem (dados fictícios).

Resultado (com a 005): 2 diagnósticos aguardando revisão (baixa confiança; contorno com licitação), 2 aprovados com
ações, 1 ajustado com jurídico (ação RN16 em `a_fazer`) e 1 descartado. Ações: a RN19 vencida há 3 dias úteis
(`escalar`), uma concluída com um PDF fictício gerado na hora, uma cancelada e o par E × D do CA006-17 com a
sugestão do adaptador `fixo` divergente. Usa os serviços reais (`gravar_*`) na transação da semente; datas
relativas ao dia da semente. Idempotente: se a semente já decidiu algum diagnóstico, não grava nada de novo.
"""

from __future__ import annotations

import logging
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import psycopg
import yaml

from painel.demo import ContextoSemente, SementeDemoRecusada, etapa
from painel.demo import etapa_005 as e005

log = logging.getLogger(__name__)

DADOS = Path(__file__).resolve().parent / "dados"


def carregar_dados(caminho: Path = DADOS / "006.yaml") -> dict[str, Any]:
    dados = yaml.safe_load(caminho.read_text(encoding="utf-8"))
    if dados.get("versao") != 1 or not dados.get("decisoes") or not dados.get("acoes"):
        raise SementeDemoRecusada(f"{caminho.name}: formato inesperado (versao 1 com decisoes e acoes)")
    refs = [a["ref"] for a in dados["acoes"]]
    if len(refs) != len(set(refs)):
        raise SementeDemoRecusada(f"{caminho.name}: ref de ação repetida")
    return dados


def pdf_ficticio(titulo: str) -> bytes:
    """PDF mínimo (uma página com uma linha de texto), gerado na hora: nada de binário no repositório."""
    texto = titulo.encode("latin-1", "replace").replace(b"(", b"[").replace(b")", b"]")
    fluxo = b"BT /F1 14 Tf 72 760 Td (" + texto + b") Tj ET"
    objetos = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(fluxo)).encode() + b" >>\nstream\n" + fluxo + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    saida = bytearray(b"%PDF-1.4\n")
    posicoes = []
    for i, obj in enumerate(objetos, start=1):
        posicoes.append(len(saida))
        saida += f"{i} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(saida)
    saida += f"xref\n0 {len(objetos) + 1}\n0000000000 65535 f \n".encode()
    for p in posicoes:
        saida += f"{p:010d} 00000 n \n".encode()
    saida += f"trailer\n<< /Size {len(objetos) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(saida)


def _diagnostico(con: psycopg.Connection, titulo: str, ref: str) -> str:
    r = con.execute(
        """SELECT d.id FROM diagnostico.diagnostico d JOIN coleta.item i ON i.id = d.item_id
            WHERE i.titulo = %s ORDER BY d.criado_em DESC LIMIT 1""",
        (titulo,),
    ).fetchone()
    if r is None:
        raise SementeDemoRecusada(f"item {ref!r} sem diagnóstico: rode a etapa 005 antes")
    return str(r["id"])


def _prazo(a: dict[str, Any], hoje: date, sugerido: date | None) -> date:
    from painel.revisao import prazos

    if "prazo_dias_uteis" in a:
        return prazos.somar_dias_uteis(hoje, int(a["prazo_dias_uteis"]))
    if "prazo_dias" in a:
        return hoje + timedelta(days=int(a["prazo_dias"]))
    if sugerido is None:
        raise SementeDemoRecusada(f"ação {a['ref']!r} sem prazo sugerido nem prazo na semente")
    return sugerido


def semear_006(con: psycopg.Connection, hoje: date, *, armazenamento: Any, ator: str, ambiente: str = "demo"):
    from painel.diagnostico import consulta as dconsulta
    from painel.revisao import Autor, acoes, consultas, decisao, evidencias, geracao, ordem, sugestao

    dados = carregar_dados()
    resumo: dict[str, Any] = {"casos": e005.semear_005(
        con, hoje, armazenamento=armazenamento, ambiente=ambiente, dados={"versao": 1, "casos": dados["casos"]}
    )["gerados"]}  # fmt: skip
    ja = con.execute("SELECT count(*) AS n FROM revisao.decisao WHERE ator = %s", (ator,)).fetchone()["n"]
    if ja:
        resumo["ja_existente"] = True
        return resumo

    itens = e005.titulos_004()
    relogio = e005._relogio(hoje)
    base = relogio.agora()
    passo = iter(range(1, 1000))

    def agora():
        return base + timedelta(seconds=next(passo))

    autor = Autor(ator=ator, tipo="sistema", origem="demo")
    acomp = str(dados.get("acompanhante") or "fiscal-demo").casefold()
    diag_por_item: dict[str, str] = {}
    for dec in dados["decisoes"]:
        did = _diagnostico(con, itens[dec["item"]]["titulo"], dec["item"])
        diag_por_item[dec["item"]] = did
        if dec["decisao"] == "ajustado":
            d = dconsulta.detalhe(con, did)
            decisao.gravar_ajuste(
                con,
                diagnostico_id=did,
                numero_base=None,
                como_afeta=dec["como_afeta"],
                como_contornar="\n".join(c["alternativa"] for c in d["contornos"]),
                justificativa=dec["justificativa"],
                autor=autor,
                agora=agora(),
            )
        else:
            decisao.gravar_decisao(
                con,
                diagnostico_id=did,
                decisao=dec["decisao"],
                justificativa=dec["justificativa"],
                autor=autor,
                agora=agora(),
            )

    # ---- plano de ação por diagnóstico aprovado ----
    por_ref: dict[str, str] = {}
    for item_ref in dict.fromkeys(a["item"] for a in dados["acoes"]):
        did = diag_por_item[item_ref]
        planejadas = [a for a in dados["acoes"] if a["item"] == item_ref]
        enviadas, refs = [], []
        for linha in geracao.linhas_sugeridas(con, did, hoje, acompanhante=acomp):
            alvo = next(
                (
                    a
                    for a in planejadas
                    if (a.get("origem") and a["origem"] == linha.origem)
                    or (a.get("contem") and linha.origem not in ("regra_rn16", "regra_rn19")
                        and a["contem"].casefold() in linha.descricao.casefold())
                ),
                None,
            )  # fmt: skip
            if alvo is None and linha.obrigatoria:
                raise SementeDemoRecusada(f"item {item_ref!r}: ação obrigatória sem linha na semente")
            incluir = alvo is not None
            enviadas.append(
                geracao.LinhaEnviada(
                    origem=linha.origem,
                    indice=linha.indice,
                    incluir=incluir,
                    descricao=linha.descricao,
                    executor_area=linha.executor_area or "fiscal",
                    executor_nome=None,
                    acompanhante=acomp,
                    prazo=_prazo(alvo, hoje, linha.prazo).isoformat() if alvo else None,
                    esforco=(alvo or {}).get("esforco") or linha.esforco,
                )
            )
            if incluir:
                refs.append(alvo["ref"] if alvo else None)
        if len([r for r in refs if r]) != len(planejadas):
            raise SementeDemoRecusada(f"item {item_ref!r}: ações da semente não casaram com as sugeridas")
        ids = geracao.gravar_acoes(
            con,
            diagnostico_id=did,
            enviadas=enviadas,
            justificativa="Plano de ação da demonstração (dados fictícios).",
            autor=autor,
            agora=agora(),
            hoje=hoje,
            acompanhantes=frozenset({acomp}),
        )
        por_ref.update({r: i for r, i in zip(refs, ids, strict=True) if r})

    # ---- andamento ----
    for a in dados["acoes"]:
        aid = por_ref[a["ref"]]
        st = a.get("status")
        if st == "em_andamento":
            acoes.gravar_versao(con, acao_id=aid, status=st, justificativa=None, autor=autor, agora=agora(),
                                escolha="lista")  # fmt: skip
        elif st == "concluida":
            ev = a["evidencia"]
            evidencias.gravar_evidencia(
                con,
                acao_id=aid,
                tipo="arquivo",
                descricao=ev["descricao"],
                autor=autor,
                agora=agora(),
                armazenamento=armazenamento,
                arquivo=evidencias.ArquivoRecebido(ev["nome"], pdf_ficticio("Documento ficticio da demonstracao")),
            )
            acoes.gravar_versao(con, acao_id=aid, status=st, justificativa=a["justificativa"], autor=autor,
                                agora=agora())  # fmt: skip
        elif st == "cancelada":
            acoes.gravar_versao(con, acao_id=aid, status=st, justificativa=a["justificativa"], autor=autor,
                                agora=agora())  # fmt: skip

    # ---- Sugestão da IA (adaptador fixo) e conferência do CA006-17 ----
    s = dados["sugestao"]
    ordem_ia = [por_ref[r] for r in s["ordem"]]
    sugestao.registrar(
        con,
        ordem=ordem_ia,
        justificativa=s["justificativa"],
        adaptador="fixo",
        demo=True,
        regra_versao=ordem.REGRA_VERSAO,
        agora=agora(),
    )
    lista = consultas.acoes(con, hoje)
    abertas = [x["id"] for x in lista if x["posicao"] is not None]
    c = sugestao.comparar(abertas, ordem_ia)
    if not c.diverge or (c.id_regra, c.id_ia) != (por_ref["e_baixo"], por_ref["d_alto"]):
        raise SementeDemoRecusada("a sugestão da demo deveria divergir da regra no par E × D (CA006-17)")
    situacao = {x["id"]: x["situacao_prazo"] for x in lista}
    if situacao[por_ref["rn19_atrasada"]] != "escalar":
        raise SementeDemoRecusada("a ação RN19 da demo deveria estar em 'escalar'")
    resumo.update(decisoes=len(dados["decisoes"]), acoes=len(por_ref))
    log.info("semente da demo 006", extra={"acoes": len(por_ref)})
    return resumo


@etapa("006", depende=("005",))
def etapa_006(ctx: ContextoSemente) -> dict[str, Any]:
    return semear_006(ctx.con, ctx.hoje, armazenamento=ctx.armazenamento, ator=ctx.ator, ambiente=ctx.ambiente)
